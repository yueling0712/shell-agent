"""图形界面（tkinter）：一个单窗口的本地 agent 客户端。"""

from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, font as tkfont, messagebox

from .agent import ShellAgent
from .config import APP_NAME, VERSION, resource_path

BG = "#12141a"
PANEL = "#181b23"
INPUT_BG = "#1e222c"
FG = "#e6edf3"
MUTED = "#8b95a7"
ACCENT = "#4c8dff"
USER_BG = "#24303f"
SHELL_FG = "#dfe6ee"
OK = "#57d38c"
WARN = "#f0b429"


def _pick_font(root: tk.Tk) -> str:
    families = set(tkfont.families(root))
    for name in ("Microsoft YaHei UI", "Microsoft YaHei", "微软雅黑", "PingFang SC",
                 "Noto Sans CJK SC", "Source Han Sans SC", "SimHei"):
        if name in families:
            return name
    return "TkDefaultFont"


class ShellGUI:
    def __init__(self, workspace: str | None = None):
        self.root = tk.Tk()
        self.root.title(f"{APP_NAME} · 本地 agent")
        self.root.configure(bg=BG)
        self.root.geometry("920x700")
        self.root.minsize(720, 540)

        ico = resource_path("assets", "shell.ico")
        if ico.exists():
            try:
                self.root.iconbitmap(str(ico))
            except tk.TclError:
                pass

        self.family = _pick_font(self.root)
        self.queue: queue.Queue = queue.Queue()
        self.busy = False

        self.agent = ShellAgent(workspace=workspace, on_event=self._on_agent_event)
        self._build_ui()
        self._welcome()
        self.root.after(80, self._poll)
        self.root.protocol("WM_DELETE_WINDOW", self._close)

    # ------------------------------------------------------------------
    # 界面
    # ------------------------------------------------------------------
    def _build_ui(self):
        top = tk.Frame(self.root, bg=PANEL, height=60)
        top.pack(fill="x", side="top")
        top.pack_propagate(False)

        brand = tk.Label(top, text="shell", bg=PANEL, fg=FG,
                         font=(self.family, 17, "bold"))
        brand.pack(side="left", padx=(18, 6), pady=12)
        tk.Label(top, text=f"本地 agent · v{VERSION}", bg=PANEL, fg=MUTED,
                 font=(self.family, 9)).pack(side="left", pady=(20, 0))

        st = self.agent.stats()
        badge = "本地模型 · {:,.0f} 参数".format(st["params"]) if st["model_ok"] else "模型未加载"
        self.status = tk.Label(top, text=badge, bg=PANEL, fg=OK if st["model_ok"] else WARN,
                              font=(self.family, 9))
        self.status.pack(side="right", padx=18)

        body = tk.Frame(self.root, bg=BG)
        # 注意：body 必须在底部输入栏之后 pack，否则它会把输入栏挤到窗口外面

        self.chat = tk.Text(body, bg=BG, fg=FG, bd=0, highlightthickness=0,
                            wrap="word", padx=18, pady=14, spacing1=2, spacing3=6,
                            font=(self.family, 11), insertbackground=FG,
                            selectbackground="#2f4a72", cursor="arrow")
        scroll = tk.Scrollbar(body, command=self.chat.yview, width=10, bg=PANEL,
                              troughcolor=BG, bd=0, highlightthickness=0)
        self.chat.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.chat.pack(side="left", fill="both", expand=True)
        self.chat.tag_configure("user_name", foreground=ACCENT,
                                font=(self.family, 9, "bold"), justify="right")
        self.chat.tag_configure("user", background=USER_BG, foreground=FG,
                                lmargin1=90, lmargin2=90, justify="right",
                                font=(self.family, 11), spacing1=4, spacing3=10)
        self.chat.tag_configure("shell_name", foreground=OK,
                                font=(self.family, 9, "bold"))
        self.chat.tag_configure("shell", foreground=SHELL_FG, lmargin1=0, lmargin2=0,
                                font=(self.family, 11), spacing3=4)
        self.chat.tag_configure("meta", foreground=MUTED, font=(self.family, 8),
                                lmargin1=0, lmargin2=0, spacing3=8)
        self.chat.tag_configure("warn", foreground=WARN, font=(self.family, 9))
        self.chat.configure(state="disabled")

        bottom = tk.Frame(self.root, bg=PANEL)
        bottom.pack(fill="x", side="bottom")

        wrap = tk.Frame(bottom, bg=PANEL)
        wrap.pack(fill="x", padx=14, pady=(10, 4))

        self.input = tk.Text(wrap, height=3, bg=INPUT_BG, fg=FG, bd=0,
                             highlightthickness=1, highlightbackground="#252a35",
                             highlightcolor=ACCENT, wrap="word", padx=12, pady=10,
                             font=(self.family, 11), insertbackground=FG)
        self.input.pack(side="left", fill="both", expand=True)
        self.input.bind("<Return>", self._on_return)
        self.input.bind("<Shift-Return>", lambda e: None)
        self.input.focus_set()

        self.send_btn = tk.Button(wrap, text="发送", command=self._send, bg=ACCENT, fg="#ffffff",
                                  activebackground="#3b76e0", activeforeground="#ffffff",
                                  bd=0, relief="flat", font=(self.family, 10, "bold"),
                                  width=9, cursor="hand2", padx=6, pady=8)
        self.send_btn.pack(side="right", padx=(10, 0), fill="y")

        bar = tk.Frame(bottom, bg=PANEL)
        bar.pack(fill="x", padx=14, pady=(0, 10))

        self.hint = tk.Label(bar, text="Enter 发送 · Shift+Enter 换行", bg=PANEL, fg=MUTED,
                             font=(self.family, 8))
        self.hint.pack(side="left")

        for text, cmd in (("清空", self._clear), ("模型信息", self._model_info),
                          ("切换目录", self._change_dir), ("打开目录", self._open_dir)):
            tk.Button(bar, text=text, command=cmd, bg=PANEL, fg=MUTED,
                      activebackground=PANEL, activeforeground=FG, bd=0,
                      relief="flat", font=(self.family, 9), cursor="hand2",
                      padx=6).pack(side="right")

        body.pack(fill="both", expand=True)

    # ------------------------------------------------------------------
    # 消息
    # ------------------------------------------------------------------
    def _append(self, text: str, tag: str):
        self.chat.configure(state="normal")
        self.chat.insert("end", text, tag)
        self.chat.configure(state="disabled")
        self.chat.see("end")

    def _welcome(self):
        self._append(f"shell v{VERSION}\n", "shell_name")
        self._append(
            "我是跑在你这台电脑上的本地 agent：模型自己训练，推理不联网。\n"
            "可以陪你聊天、联网查资料、在工作目录里建和改文件。\n"
            f"工作目录：{self.agent.workspace}\n"
            "输入 /help 看全部用法。\n\n", "shell")

    def _on_return(self, event):
        if event.state & 0x0001:  # Shift
            return None
        self._send()
        return "break"

    def _on_agent_event(self, kind: str, msg: str):
        self.queue.put(("event", (kind, msg)))

    def _send(self):
        if self.busy:
            return
        text = self.input.get("1.0", "end").strip()
        if not text:
            return
        self.input.delete("1.0", "end")
        self._append("你\n", "user_name")
        self._append(text + "\n\n", "user")
        self.busy = True
        self.send_btn.configure(state="disabled", text="思考")
        self.hint.configure(text="正在处理…")

        def work():
            try:
                reply = self.agent.chat(text)
            except Exception as exc:  # 兜底，界面不能崩
                self.queue.put(("error", f"{exc.__class__.__name__}: {exc}"))
            else:
                self.queue.put(("reply", reply))

        threading.Thread(target=work, daemon=True).start()

    def _poll(self):
        try:
            while True:
                kind, payload = self.queue.get_nowait()
                if kind == "reply":
                    self._show_reply(payload)
                elif kind == "event":
                    level, msg = payload
                    self._append(f"· {msg}\n\n", "warn" if level == "warn" else "meta")
                elif kind == "error":
                    self._append(f"出错了：{payload}\n\n", "warn")
                    self._idle()
        except queue.Empty:
            pass
        self.root.after(80, self._poll)

    def _show_reply(self, reply):
        self._append("shell\n", "shell_name")
        self._append(reply.text.rstrip() + "\n", "shell")
        if reply.steps:
            for step in reply.steps:
                flag = "完成" if step.ok else "失败"
                self._append(f"   工具 {step.tool}({self._fmt_args(step.args)}) · {flag} · "
                             f"{step.detail} · {step.elapsed:.2f}s\n", "meta")
        self._append("\n", "meta")
        self._idle()

    @staticmethod
    def _fmt_args(args: dict) -> str:
        parts = []
        for k, v in args.items():
            s = str(v)
            if len(s) > 40:
                s = s[:40] + "…"
            parts.append(f"{k}={s}")
        return ", ".join(parts)

    def _idle(self):
        self.busy = False
        self.send_btn.configure(state="normal", text="发送")
        self.hint.configure(text="Enter 发送 · Shift+Enter 换行")
        self.input.focus_set()
        st = self.agent.stats()
        if st["model_ok"]:
            self.status.configure(text="本地模型 · {:,.0f} 参数".format(st["params"]), fg=OK)

    # ------------------------------------------------------------------
    # 按钮
    # ------------------------------------------------------------------
    def _clear(self):
        if self.busy:
            return
        self.agent.reset()
        self.chat.configure(state="normal")
        self.chat.delete("1.0", "end")
        self.chat.configure(state="disabled")
        self._welcome()

    def _model_info(self):
        reply = self.agent.chat("/model")
        self._show_reply(reply)

    def _change_dir(self):
        path = filedialog.askdirectory(title="选择工作目录", initialdir=str(self.agent.workspace))
        if path:
            self.agent.set_workspace(path)
            self._append(f"工作目录已切换到：{path}\n\n", "meta")

    def _open_dir(self):
        path = str(self.agent.workspace)
        try:
            if sys.platform.startswith("win"):
                os.startfile(path)  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", path])
            else:
                subprocess.Popen(["xdg-open", path])
        except Exception as exc:
            messagebox.showwarning("打开目录失败", str(exc))

    def _close(self):
        self.root.destroy()

    def run(self):
        self.root.mainloop()


def main(argv: list[str] | None = None):
    workspace = None
    args = argv if argv is not None else sys.argv[1:]
    if args and not args[0].startswith("-"):
        workspace = args[0]
    ShellGUI(workspace).run()
