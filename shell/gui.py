"""图形界面（tkinter）：单窗口的本地 agent 客户端，左侧是会话列表。"""

from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, font as tkfont, messagebox, simpledialog

from .agent import ShellAgent
from .config import APP_NAME, MAX_CONTEXT_TURNS, VERSION, resource_path
from .sessions import Session, SessionStore

BG = "#12141a"
PANEL = "#181b23"
SIDE_BG = "#15181f"
INPUT_BG = "#1e222c"
LINE = "#232833"
FG = "#e6edf3"
MUTED = "#8b95a7"
ACCENT = "#4c8dff"
USER_BG = "#24303f"
SHELL_FG = "#dfe6ee"
OK = "#57d38c"
WARN = "#f0b429"

SESSION_HELP = ("\n\n【会话】左侧列表每个会话各记各的上下文，点一下切过去；Ctrl+N 开新会话；"
                "列表左下角可以改名、删除。\n"
                "会话存在 ~/ShellAgent/sessions/（一个会话一个 JSON），关掉软件再打开还在。")


def _pick_font(root: tk.Tk) -> str:
    families = set(tkfont.families(root))
    for name in ("Microsoft YaHei UI", "Microsoft YaHei", "微软雅黑", "PingFang SC",
                 "Noto Sans CJK SC", "Source Han Sans SC", "SimHei"):
        if name in families:
            return name
    return "TkDefaultFont"


class ShellGUI:
    def __init__(self, workspace: str | None = None,
                 store: SessionStore | None = None,
                 session: Session | None = None):
        self.root = tk.Tk()
        self.root.title(f"{APP_NAME} · 本地 agent")
        self.root.configure(bg=BG)
        self.root.geometry("1080x720")
        self.root.minsize(880, 560)

        ico = resource_path("assets", "shell.ico")
        if ico.exists():
            try:
                self.root.iconbitmap(str(ico))
            except tk.TclError:
                pass

        self.family = _pick_font(self.root)
        self.queue: queue.Queue = queue.Queue()
        self.busy = False
        self._loading_list = False

        self.store = store or SessionStore()
        self.sessions: list[Session] = self.store.load_all()
        self.session: Session = session or (self.sessions[0] if self.sessions else self.store.new())
        if all(s.id != self.session.id for s in self.sessions):
            self.sessions.insert(0, self.session)

        self.agent = ShellAgent(workspace=workspace, on_event=self._on_agent_event)
        self._load_history()

        self._build_ui()
        self._render_messages()
        self.root.after(80, self._poll)
        self.root.protocol("WM_DELETE_WINDOW", self._close)
        self.root.bind("<Control-n>", lambda e: self._new_session())

    # ------------------------------------------------------------------
    # 界面
    # ------------------------------------------------------------------
    def _build_ui(self):
        top = tk.Frame(self.root, bg=PANEL, height=60)
        top.pack(fill="x", side="top")
        top.pack_propagate(False)

        tk.Label(top, text="shell", bg=PANEL, fg=FG,
                 font=(self.family, 17, "bold")).pack(side="left", padx=(18, 6), pady=12)
        tk.Label(top, text=f"本地 agent · v{VERSION}", bg=PANEL, fg=MUTED,
                 font=(self.family, 9)).pack(side="left", pady=(20, 0))

        st = self.agent.stats()
        badge = "本地模型 · {:,.0f} 参数".format(st["params"]) if st["model_ok"] else "模型未加载"
        self.status = tk.Label(top, text=badge, bg=PANEL, fg=OK if st["model_ok"] else WARN,
                              font=(self.family, 9))
        self.status.pack(side="right", padx=18)

        main = tk.Frame(self.root, bg=BG)
        main.pack(fill="both", expand=True)

        # ---------------- 左侧：会话列表 ----------------
        side = tk.Frame(main, bg=SIDE_BG, width=212)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)

        tk.Label(side, text="会话", bg=SIDE_BG, fg=MUTED,
                 font=(self.family, 9)).pack(anchor="w", padx=16, pady=(14, 6))

        tk.Button(side, text="＋ 新会话", command=self._new_session,
                  bg=ACCENT, fg="#ffffff", activebackground="#3b76e0",
                  activeforeground="#ffffff", bd=0, relief="flat",
                  font=(self.family, 10, "bold"), cursor="hand2",
                  pady=7).pack(fill="x", padx=12, pady=(0, 10))

        self.list = tk.Listbox(side, bg=SIDE_BG, fg=FG, bd=0, relief="flat",
                               highlightthickness=0, activestyle="none",
                               selectbackground=USER_BG, selectforeground=FG,
                               font=(self.family, 10), width=1,
                               exportselection=False)
        self.list.pack(fill="both", expand=True, padx=6, pady=(0, 6))
        self.list.bind("<<ListboxSelect>>", self._on_pick)

        ops = tk.Frame(side, bg=SIDE_BG)
        ops.pack(fill="x", padx=10, pady=(0, 12))
        for text, cmd in (("改名", self._rename_session), ("删除", self._delete_session)):
            tk.Button(ops, text=text, command=cmd, bg=SIDE_BG, fg=MUTED,
                      activebackground=SIDE_BG, activeforeground=FG, bd=0,
                      relief="flat", font=(self.family, 9), cursor="hand2",
                      padx=6).pack(side="left", padx=(0, 8))

        tk.Frame(main, bg=LINE, width=1).pack(side="left", fill="y")

        # ---------------- 右侧：对话区 ----------------
        right = tk.Frame(main, bg=BG)
        right.pack(side="left", fill="both", expand=True)

        # 先 pack 底部输入栏，再让聊天区占剩下的空间
        bottom = tk.Frame(right, bg=PANEL)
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

        self.hint = tk.Label(bar, text="Enter 发送 · Shift+Enter 换行 · Ctrl+N 新会话",
                             bg=PANEL, fg=MUTED, font=(self.family, 8))
        self.hint.pack(side="left")

        for text, cmd in (("清空", self._clear), ("模型信息", self._model_info),
                          ("切换目录", self._change_dir), ("打开目录", self._open_dir)):
            tk.Button(bar, text=text, command=cmd, bg=PANEL, fg=MUTED,
                      activebackground=PANEL, activeforeground=FG, bd=0,
                      relief="flat", font=(self.family, 9), cursor="hand2",
                      padx=6).pack(side="right")

        body = tk.Frame(right, bg=BG)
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
        body.pack(fill="both", expand=True)

        self._refresh_list()

    # ------------------------------------------------------------------
    # 消息渲染
    # ------------------------------------------------------------------
    def _append(self, text: str, tag: str, see: bool = True):
        self.chat.configure(state="normal")
        self.chat.insert("end", text, tag)
        self.chat.configure(state="disabled")
        if see:
            self.chat.see("end")

    def _render_messages(self):
        self.chat.configure(state="normal")
        self.chat.delete("1.0", "end")
        self.chat.configure(state="disabled")
        if not self.session.messages:
            self._welcome()
            return
        for msg in self.session.messages:
            self._insert_message(msg)
        self.chat.see("end")

    def _insert_message(self, msg):
        if msg.role == "user":
            self._append("你\n", "user_name", see=False)
            self._append(msg.text.rstrip() + "\n\n", "user", see=False)
        else:
            self._append("shell\n", "shell_name", see=False)
            self._append(msg.text.rstrip() + "\n", "shell", see=False)
            if msg.meta:
                self._append(msg.meta.rstrip() + "\n", "meta", see=False)
            self._append("\n", "meta", see=False)

    def _welcome(self):
        title = "新对话" if self.session.title == "新对话" else f"「{self.session.title}」"
        self._append(f"shell v{VERSION} · {title}\n", "shell_name")
        self._append(
            "我是跑在你这台电脑上的本地 agent：模型自己训练，推理不联网。\n"
            "可以陪你聊天、联网查资料、在工作目录里建和改文件。\n"
            f"工作目录：{self.agent.workspace}\n"
            "左侧每个会话单独记上下文，关掉软件再打开也还在。输入 /help 看全部用法。\n\n",
            "shell")

    # ------------------------------------------------------------------
    # 会话列表
    # ------------------------------------------------------------------
    def _load_history(self):
        """把当前会话的最近几轮交给模型（切会话时也要重来一遍）。"""
        pairs = self.session.history_pairs()
        self.agent.history = pairs[-MAX_CONTEXT_TURNS * 2:]

    def _refresh_list(self):
        self._loading_list = True
        if all(s.id != self.session.id for s in self.sessions):
            self.sessions.insert(0, self.session)
        self.sessions.sort(key=lambda s: s.updated, reverse=True)
        self.list.delete(0, "end")
        active = 0
        for i, s in enumerate(self.sessions):
            mark = "● " if s.id == self.session.id else "○ "
            self.list.insert("end", mark + s.preview())
            if s.id == self.session.id:
                active = i
        self.list.selection_clear(0, "end")
        self.list.selection_set(active)
        self.list.activate(active)
        self.list.see(active)
        self._loading_list = False

    def _on_pick(self, event=None):
        if self._loading_list or self.busy:
            self._refresh_list()
            return
        picked = self.list.curselection()
        if not picked:
            return
        target = self.sessions[picked[0]]
        if target.id == self.session.id:
            return
        self._switch_to(target)

    def _switch_to(self, session: Session):
        self._persist()
        self.session = session
        self._load_history()
        self._render_messages()
        self._refresh_list()

    def _new_session(self):
        if self.busy:
            return
        self._persist()
        fresh = self.store.new()
        self.sessions.insert(0, fresh)
        self._switch_to(fresh)

    def _rename_session(self):
        if self.busy:
            return
        name = simpledialog.askstring("会话改名", "名称：",
                                      initialvalue=self.session.title, parent=self.root)
        if name and name.strip():
            self.session.title = name.strip()[:24]
            self._persist()
            self._refresh_list()

    def _delete_session(self):
        if self.busy:
            return
        if not messagebox.askyesno("删除会话",
                                   f"删掉「{self.session.title}」？\n它的记录会从磁盘上删除，找不回来。",
                                   parent=self.root):
            return
        self.store.delete(self.session)
        self.sessions = [s for s in self.sessions if s.id != self.session.id]
        if not self.sessions:
            self.sessions = [self.store.new()]
        self.session = self.sessions[0]
        self._load_history()
        self._render_messages()
        self._refresh_list()

    def _persist(self):
        if self.session.messages:
            try:
                self.store.save(self.session)
            except OSError as exc:
                self._append(f"· 会话没存上：{exc}\n\n", "warn")

    # ------------------------------------------------------------------
    # 发送与回复
    # ------------------------------------------------------------------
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
        self.session.add("user", text)
        self._persist()
        self._refresh_list()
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
        text = reply.text.rstrip()
        if reply.intent == "help":
            text = text.replace("/clear  清空当前对话", "/clear  清空当前会话的记录")
            text += SESSION_HELP
        meta = self._meta_text(reply)
        self._append("shell\n", "shell_name")
        self._append(text + "\n", "shell")
        if meta:
            self._append(meta + "\n", "meta")
        self._append("\n", "meta")
        self.session.add("shell", text, meta)
        self._persist()
        self._refresh_list()
        self._idle()

    def _meta_text(self, reply) -> str:
        if reply.steps:
            lines = []
            for step in reply.steps:
                flag = "完成" if step.ok else "失败"
                lines.append(f"工具 {step.tool}({self._fmt_args(step.args)}) · {flag} · "
                             f"{step.detail} · {step.elapsed:.2f}s")
            return "\n".join(lines)
        if reply.intent in ("chat", "identity", "help", "model", "ws", "file_list"):
            return f"意图 {reply.intent} · 来源 {reply.source}"
        return ""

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
        self.hint.configure(text="Enter 发送 · Shift+Enter 换行 · Ctrl+N 新会话")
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
        self.session.clear()
        self._persist()
        self._render_messages()
        self._refresh_list()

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
        self._persist()
        self.root.destroy()

    def run(self):
        self.root.mainloop()


def main(argv: list[str] | None = None):
    workspace = None
    args = argv if argv is not None else sys.argv[1:]
    if args and not args[0].startswith("-"):
        workspace = args[0]
    ShellGUI(workspace).run()
