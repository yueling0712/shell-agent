"""图形界面（tkinter）：单窗口的本地 agent 客户端，左侧是会话列表。"""

from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
import traceback
from pathlib import Path
from tkinter import filedialog, font as tkfont

from .agent import ShellAgent
from .config import APP_NAME, MAX_CONTEXT_TURNS, VERSION, resource_path
from .dropfiles import classify, parse_drop
from .sessions import Session, SessionStore
from .widgets import (PillButton, ask_text, ask_yes_no, bubble_canvas, popup_menu,
                      show_message)

BG = "#12141a"
PANEL = "#181b23"
SIDE_BG = "#15181f"
INPUT_BG = "#1e222c"
LINE = "#232833"
FG = "#e6edf3"
MUTED = "#8b95a7"
DIM = "#6b7484"
ACCENT = "#4c8dff"
SEL_BG = "#202a36"
HOVER_BG = "#1b2029"
SHELL_FG = "#dfe6ee"
OK = "#57d38c"
WARN = "#f0b429"

PLACEHOLDER = "说点什么 · Enter 发送，Shift+Enter 换行"
HINT = "Enter 发送 · Shift+Enter 换行 · Ctrl+N 新会话 · Ctrl+O 选文件"
CHAT_PADX = 22              # 聊天区左右留白，气泡宽度按它算
BUBBLE_BG = "#25313f"
BUBBLE_LINE = "#354761"
SESSION_HELP = ("\n\n【会话】左侧列表每个会话各记各的上下文，点一下切过去；Ctrl+N 开新会话；"
                "在会话条目上右键可以改名或删除。\n"
                "会话存在 ~/ShellAgent/sessions/（一个会话一个 JSON），关掉软件再打开还在。")


def _pick_font(root: tk.Tk) -> str:
    families = set(tkfont.families(root))
    for name in ("Microsoft YaHei UI", "Microsoft YaHei", "微软雅黑", "PingFang SC",
                 "Noto Sans CJK SC", "Source Han Sans SC", "SimHei"):
        if name in families:
            return name
    return "TkDefaultFont"


def _clock(ts: float) -> str:
    if not ts:
        return ""
    return time.strftime("%H:%M", time.localtime(ts))


def _rel_time(ts: float) -> str:
    """会话列表第二行：今天 14:32 / 昨天 09:10 / 12-31 / 2026-12-31。"""
    if not ts:
        return ""
    now = time.localtime()
    when = time.localtime(ts)
    stamp = time.strftime("%H:%M", when)
    if (when.tm_year, when.tm_yday) == (now.tm_year, now.tm_yday):
        return f"今天 {stamp}"
    if when.tm_yday == now.tm_yday - 1 or (when.tm_yday == 365 and now.tm_yday == 1):
        return f"昨天 {stamp}"
    if when.tm_year == now.tm_year:
        return time.strftime("%m-%d", when)
    return time.strftime("%Y-%m-%d", when)


class ShellGUI:
    def __init__(self, workspace: str | None = None,
                 store: SessionStore | None = None,
                 session: Session | None = None):
        self.root = self._make_root()
        self.root.title(f"{APP_NAME} · 本地 agent")
        self.root.configure(bg=BG)
        self.root.geometry("1080x720")
        self.root.minsize(900, 560)
        # 先把主窗口藏起来，等启动动画放完再露脸（动画本身不阻塞，装配照常进行）
        self.root.withdraw()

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
        self._placeholder_on = False
        self._rows: list[tuple] = []
        self._chat_w = 0
        self._resize_job = None

        self.store = store or SessionStore()
        self.sessions: list[Session] = self.store.load_all()
        self.session: Session = session or (self.sessions[0] if self.sessions else self.store.new())
        if all(s.id != self.session.id for s in self.sessions):
            self.sessions.insert(0, self.session)

        self.agent = ShellAgent(workspace=workspace, on_event=self._on_agent_event)
        self.agent.on_outside_access = self._ask_outside
        self._load_history()

        self._build_ui()
        self.drop_ok = self._enable_drop()
        self._render_messages()
        self.root.after(80, self._poll)
        self.root.report_callback_exception = self._report_error
        self._beat = time.time()
        self._hang_dumped = False
        self._start_watchdog()
        self.root.protocol("WM_DELETE_WINDOW", self._close)
        self.root.bind("<Control-n>", lambda e: self._new_session())
        self.root.bind("<Control-o>", lambda e: self._pick_file())
        self._start_splash()

    def _start_splash(self):
        """启动动画：放完（或出岔子）就把主窗口放出来，绝不让动画拖住启动。"""
        self._splash = None
        if os.environ.get("SHELL_NO_SPLASH"):
            self._reveal()
            return
        try:
            from .splash import Splash
            self._splash = Splash(self.root, self._reveal, self.family)
        except Exception:
            self._splash = None
            self._reveal()

    def _reveal(self):
        self._splash = None
        try:
            self.root.deiconify()
            self.root.lift()
            self.root.focus_force()
            self.root.update_idletasks()
        except tk.TclError:
            pass

    # ------------------------------------------------------------------
    # 拖放
    # ------------------------------------------------------------------
    @staticmethod
    def _make_root():
        """装了 tkinterdnd2 就用它的根窗口（能接住拖进来的文件），否则退回普通 Tk。

        拖放要是不想要/出问题，加 --no-dnd 或用 SHELL_NO_DND=1 启动，
        界面完全正常，只是拖不进来（选文件按钮和 Ctrl+O 还能用）。
        """
        if os.environ.get("SHELL_NO_DND"):
            return tk.Tk()
        try:
            from tkinterdnd2 import TkinterDnD
            return TkinterDnD.Tk()
        except Exception:
            return tk.Tk()

    def _enable_drop(self) -> bool:
        try:
            from tkinterdnd2 import DND_FILES
            self.root.drop_target_register(DND_FILES)
            self.root.dnd_bind("<<Drop>>", self._on_drop)
            return True
        except Exception:
            return False

    def _on_drop(self, event):
        """把文件拖进窗口。

        注意：处理放到 after 里做。拖放回调是 Windows 拖放循环里的一层，
        在这里弹模态窗或者做重活，会把整个界面锁死（只能去任务管理器杀进程）。
        """
        if self.busy:
            return "break"
        paths = parse_drop(getattr(event, "data", ""))
        if not paths:
            return "break"
        self.root.after(10, lambda: self._handle_dropped(paths))
        return "break"

    def _handle_dropped(self, paths):
        try:
            self._handle_dropped_inner(paths)
        except Exception as exc:      # 界面不能因为一次拖偏了就崩
            self._notice(f"处理拖进来的文件时出错：{exc.__class__.__name__}: {exc}", warn=True)

    def _handle_dropped_inner(self, paths):
        for path in paths:
            info = classify(path, self.agent.workspace)
            if info["kind"] == "missing":
                self._notice(f"拖进来的「{path}」找不到：{info['reason']}", warn=True)
            elif info["kind"] == "dir":
                self.agent.set_workspace(info["path"])
                self._notice(f"工作目录切到：{info['path']}")
            elif not info["text_ok"]:
                self._notice(f"跳过 {Path(info['path']).name}：{info['reason']}", warn=True)
            else:
                self._open_dropped(info["path"], info["inside"])
        return "break"

    def _confirm_outside(self, target: Path) -> bool:
        """在工作目录外的文件上弹一次授权，同意了就记进本次对话的白名单。"""
        ok = ask_yes_no(self.root, "读工作目录外的文件",
                        f"{target}\n\n只对本次对话有效；换会话或清空对话后就失效。",
                        ok_text="允许读取", cancel_text="不用了", family=self.family)
        if ok:
            self.agent.allowed_files.add(str(target))
        return ok

    def _open_dropped(self, path: str, inside: bool):
        """拖进来的文件当成一次「读它」：用户消息 + shell 的回答都落进会话。"""
        target = Path(path).resolve()
        if not inside and str(target) not in self.agent.allowed_files \
                and not self._confirm_outside(target):
            self._notice(f"没读「{Path(path).name}」：它在工作目录外，你点了不用。"
                         f"想读的话再拖一次并点「允许读取」，或把工作目录切到它所在的位置。",
                         warn=True)
            return
        # 会话里只显示文件名（路径太长，当了标题会很难看）；真正的路径直接交给 agent
        msg = self.session.add("user", f"读一下这个文件：{Path(path).name}")
        self._draw_user(msg)
        reply = self.agent.open_file(path)
        out = self.session.add("shell", reply.text.rstrip(), self._meta_text(reply))
        self._draw_shell(out)
        self._persist()
        self._refresh_list()

    def _pick_file(self):
        """Ctrl+O 选一个文件来读：跟拖进来完全一样的规则（目录外同样先问一次）。"""
        if self.busy:
            return
        path = filedialog.askopenfilename(title="选择要读的文件",
                                          initialdir=str(self.agent.workspace))
        if not path:
            return
        info = classify(path, self.agent.workspace)
        if info["kind"] == "file" and info["text_ok"]:
            self._open_dropped(info["path"], info["inside"])
        else:
            self._notice(f"跳过 {Path(path).name}：{info.get('reason') or '不是文本文件'}",
                         warn=True)

    def _ask_outside(self, path) -> bool:
        """问一句：这个目录外的文件能不能读。

        聊天是在后台线程里跑的，弹窗必须回主线程做，所以用队列 + 事件等结果；
        如果本来就在主线程（拖放），直接弹，不然会自己等自己。
        """
        target = Path(path)
        if threading.current_thread() is threading.main_thread():
            return self._confirm_outside(target)
        box = {"path": target, "result": False, "done": threading.Event()}
        self.queue.put(("ask_outside", box))
        box["done"].wait(180)
        return bool(box["result"])

    # ------------------------------------------------------------------
    # 界面
    # ------------------------------------------------------------------
    def _build_ui(self):
        top = tk.Frame(self.root, bg=PANEL, height=62)
        top.pack(fill="x", side="top")
        top.pack_propagate(False)

        tk.Label(top, text="shell", bg=PANEL, fg=FG,
                 font=(self.family, 17, "bold")).pack(side="left", padx=(18, 6), pady=13)
        tk.Label(top, text=f"v{VERSION}", bg=PANEL, fg=DIM,
                 font=(self.family, 9)).pack(side="left", pady=(22, 0))
        self.session_label = tk.Label(top, text="", bg=PANEL, fg=MUTED,
                                      font=(self.family, 9))
        self.session_label.pack(side="left", padx=(14, 0), pady=(22, 0))

        st = self.agent.stats()
        tk.Label(top, text="●", bg=PANEL, fg=OK if st["model_ok"] else WARN,
                 font=(self.family, 9)).pack(side="right", padx=(0, 4))
        self.status = tk.Label(top, text=self._status_text(st), bg=PANEL,
                               fg=OK if st["model_ok"] else WARN, font=(self.family, 9))
        self.status.pack(side="right", padx=(0, 18))

        main = tk.Frame(self.root, bg=BG)
        main.pack(fill="both", expand=True)

        # ---------------- 左侧：会话列表 ----------------
        side = tk.Frame(main, bg=SIDE_BG, width=220)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)

        head = tk.Frame(side, bg=SIDE_BG)
        head.pack(fill="x", padx=(14, 10), pady=(14, 6))
        tk.Label(head, text="会话", bg=SIDE_BG, fg=MUTED,
                 font=(self.family, 9)).pack(side="left")
        self.count_label = tk.Label(head, text="", bg=SIDE_BG, fg=DIM,
                                    font=(self.family, 8))
        self.count_label.pack(side="right")

        new_btn = PillButton(side, "＋ 新会话", self._new_session, family=self.family,
                             size=10, kind="primary", height=36, radius=10,
                             background=SIDE_BG)
        new_btn.pack(fill="x", padx=12, pady=(0, 10))

        self.list_canvas = tk.Canvas(side, bg=SIDE_BG, bd=0, highlightthickness=0,
                                     yscrollincrement=18)
        self.list_canvas.pack(fill="both", expand=True)
        self.list_inner = tk.Frame(self.list_canvas, bg=SIDE_BG)
        self._list_window = self.list_canvas.create_window((0, 0), window=self.list_inner,
                                                           anchor="nw")
        self.list_inner.bind("<Configure>", self._on_inner_configure)
        self.list_canvas.bind("<Configure>", self._on_canvas_configure)
        self.list_canvas.bind("<MouseWheel>", self._on_wheel)
        self.list_canvas.bind("<Button-4>", lambda e: self.list_canvas.yview_scroll(-1, "units"))
        self.list_canvas.bind("<Button-5>", lambda e: self.list_canvas.yview_scroll(1, "units"))

        tip = tk.Label(side, text="右键会话可改名 / 删除", bg=SIDE_BG, fg="#4d5563",
                       font=(self.family, 8))
        tip.pack(side="bottom", pady=(0, 10))

        tk.Frame(main, bg=LINE, width=1).pack(side="left", fill="y")

        # ---------------- 右侧：对话区 ----------------
        right = tk.Frame(main, bg=BG)
        right.pack(side="left", fill="both", expand=True)

        # 先 pack 底部输入栏，再让聊天区占剩下的空间
        bottom = tk.Frame(right, bg=PANEL)
        bottom.pack(fill="x", side="bottom")
        tk.Frame(right, bg=LINE, height=1).pack(fill="x", side="bottom")

        wrap = tk.Frame(bottom, bg=PANEL)
        wrap.pack(fill="x", padx=16, pady=(12, 6))

        self.input = tk.Text(wrap, height=3, width=1, bg=INPUT_BG, fg=FG, bd=0,
                             highlightthickness=1, highlightbackground="#252a35",
                             highlightcolor=ACCENT, wrap="word", padx=13, pady=10,
                             font=(self.family, 11), insertbackground=FG)
        self.input.pack(side="left", fill="both", expand=True)
        self.input.bind("<Return>", self._on_return)
        self.input.bind("<Shift-Return>", lambda e: None)
        self.input.bind("<Key>", self._on_key)
        self.input.bind("<FocusIn>", self._on_focus_in)
        self.input.bind("<FocusOut>", self._on_focus_out)

        self.send_btn = PillButton(wrap, "发送", self._send, family=self.family, size=10,
                                   kind="primary", height=42, radius=10, pad=20,
                                   background=PANEL)
        self.send_btn.pack(side="right", padx=(12, 0))

        bar = tk.Frame(bottom, bg=PANEL)
        bar.pack(fill="x", padx=16, pady=(0, 12))

        self.hint = tk.Label(bar, text=HINT, bg=PANEL, fg=DIM, font=(self.family, 8))
        self.hint.pack(side="left")

        for text, cmd in (("选文件", self._pick_file), ("清空", self._clear),
                          ("模型信息", self._model_info),
                          ("切换目录", self._change_dir), ("打开目录", self._open_dir)):
            b = PillButton(bar, text, cmd, family=self.family, size=9, kind="ghost",
                           height=26, radius=13, background=PANEL)
            b.pack(side="right", padx=(6, 0))

        body = tk.Frame(right, bg=BG)
        self.chat = tk.Text(body, bg=BG, fg=FG, bd=0, highlightthickness=0,
                            wrap="word", padx=CHAT_PADX, pady=16, spacing1=2, spacing3=6,
                            font=(self.family, 11), insertbackground=FG,
                            selectbackground="#2f4a72", cursor="arrow")
        scroll = tk.Scrollbar(body, command=self.chat.yview, width=11, bg="#1c212b",
                              troughcolor=BG, activebackground="#2f3644",
                              bd=0, highlightthickness=0)
        self.chat.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.chat.pack(side="left", fill="both", expand=True)
        self.chat.bind("<Configure>", self._on_chat_resize)
        self.chat.tag_configure("user_name", foreground=ACCENT,
                                font=(self.family, 9, "bold"), justify="right")
        self.chat.tag_configure("bubble_gap", font=(self.family, 6), spacing3=14)
        self.chat.tag_configure("shell_name", foreground=OK,
                                font=(self.family, 9, "bold"))
        self.chat.tag_configure("shell", foreground=SHELL_FG, lmargin1=0, lmargin2=0,
                                font=(self.family, 11), spacing1=3, spacing3=5)
        self.chat.tag_configure("meta", foreground=DIM, font=(self.family, 8),
                                lmargin1=0, lmargin2=0, spacing3=9)
        self.chat.tag_configure("warn", foreground=WARN, font=(self.family, 9))
        self.chat.tag_configure("placeholder", foreground=DIM, font=(self.family, 10))
        self.chat.configure(state="disabled")
        body.pack(fill="both", expand=True)

        self._refresh_list()
        self._show_placeholder()

    # ------------------------------------------------------------------
    # 输入框提示
    # ------------------------------------------------------------------
    def _on_key(self, event=None):
        if self._placeholder_on:
            self.input.delete("1.0", "end")
            self.input.configure(fg=FG)
            self._placeholder_on = False

    def _on_focus_in(self, event=None):
        if self._placeholder_on:
            self.input.delete("1.0", "end")
            self.input.configure(fg=FG)
            self._placeholder_on = False

    def _on_focus_out(self, event=None):
        if not self.input.get("1.0", "end").strip():
            self._show_placeholder()

    def _show_placeholder(self):
        if self._placeholder_on or self.input.get("1.0", "end").strip():
            return
        self.input.delete("1.0", "end")
        self.input.insert("1.0", PLACEHOLDER, "placeholder")
        self.input.configure(fg=DIM)
        self._placeholder_on = True

    # ------------------------------------------------------------------
    # 会话列表（Canvas 滚动 + 双行条目）
    # ------------------------------------------------------------------
    def _load_history(self):
        """把当前会话的最近几轮交给模型（切会话时也要重来一遍）。"""
        pairs = self.session.history_pairs()
        self.agent.history = pairs[-MAX_CONTEXT_TURNS * 2:]

    def _on_inner_configure(self, event=None):
        self.list_canvas.configure(scrollregion=self.list_canvas.bbox("all"))

    def _on_canvas_configure(self, event):
        self.list_canvas.itemconfigure(self._list_window, width=event.width)

    def _on_wheel(self, event):
        self.list_canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")

    def _refresh_list(self):
        if all(s.id != self.session.id for s in self.sessions):
            self.sessions.insert(0, self.session)
        self.sessions.sort(key=lambda s: s.updated, reverse=True)
        for child in self.list_inner.winfo_children():
            child.destroy()
        self._rows = []
        for s in self.sessions:
            self._rows.append(self._make_row(s))
        self._on_inner_configure()
        self.count_label.configure(text=f"{len(self.sessions)} 个")
        title = self.session.title
        if len(title) > 20:
            title = title[:20] + "…"
        self.session_label.configure(text=f"· {title}")
        # 滚动到当前会话那一行
        index = next((i for i, r in enumerate(self._rows) if r[2]), 0)
        self.list_canvas.update_idletasks()
        height = max(1, self.list_inner.winfo_height())
        self.list_canvas.yview_moveto(min(1.0, max(0.0, (index * 52 - 40) / height)))

    def _make_row(self, s: Session):
        active = s.id == self.session.id
        base = SEL_BG if active else SIDE_BG
        row = tk.Frame(self.list_inner, bg=base, cursor="hand2")
        row.pack(fill="x")

        tk.Frame(row, bg=ACCENT if active else base, width=3).pack(side="left", fill="y")

        box = tk.Frame(row, bg=base)
        box.pack(side="left", fill="x", expand=True, padx=(11, 8), pady=7)

        title = tk.Label(box, text=s.preview(), bg=base, fg=FG, anchor="w", justify="left",
                         font=(self.family, 10, "bold" if active else "normal"))
        title.pack(fill="x")
        when = tk.Label(box, text=_rel_time(s.updated), bg=base, fg=DIM, anchor="w",
                        font=(self.family, 8))
        when.pack(fill="x", pady=(3, 0))

        group = [row, box, title, when]
        for w in group:
            w.bind("<Button-1>", lambda e, sess=s: self._pick_session(sess))
            w.bind("<Button-3>", lambda e, sess=s: self._row_menu(e, sess))
        if not active:
            for w in group:
                w.bind("<Enter>", lambda e, g=group: self._paint(g, HOVER_BG))
                w.bind("<Leave>", lambda e, g=group, r=row: self._unhover(g, r))
        return (row, group, active)

    def _paint(self, widgets, color):
        for w in widgets:
            w.configure(bg=color)

    def _unhover(self, group, row):
        self.root.after(30, lambda: self._unhover_now(group, row))

    def _unhover_now(self, group, row):
        try:
            x, y = self.root.winfo_pointerxy()
            under = self.root.winfo_containing(x, y)
        except (tk.TclError, KeyError):
            under = None
        if under is not None and str(under).startswith(str(row)):
            return
        self._paint(group, SIDE_BG)

    def _pick_session(self, session: Session):
        if self.busy or session.id == self.session.id:
            return
        self._switch_to(session)

    def _row_menu(self, event, session: Session):
        """右键会话：改名 / 删除。"""
        if self.busy:
            return
        self._close_menu()
        self._menu = popup_menu(self.root, event, [
            ("改名", lambda: self._rename_session(session)),
            (None, None),
            ("删除", lambda: self._delete_session(session), "danger"),
        ], family=self.family)

    def _close_menu(self):
        menu = getattr(self, "_menu", None)
        if menu is not None:
            try:
                menu.close()
            except Exception:
                pass
            self._menu = None

    def _switch_to(self, session: Session):
        self._persist()
        self.agent.clear_permissions()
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

    def _rename_session(self, session: Session | None = None):
        if self.busy:
            return
        session = session or self.session
        name = ask_text(self.root, "会话改名", "", initial=session.title,
                        ok_text="保存", family=self.family)
        if name and name.strip():
            session.title = name.strip()[:24]
            self._persist_session(session)
            self._refresh_list()

    def _delete_session(self, session: Session | None = None):
        if self.busy:
            return
        session = session or self.session
        if not ask_yes_no(self.root, "删除会话",
                          f"删掉「{session.title}」？\n它的记录会从磁盘上删除，找不回来。",
                          ok_text="删除", cancel_text="留着", danger=True,
                          family=self.family):
            return
        if all(s.id != session.id for s in self.sessions):
            return
        current = session.id == self.session.id
        try:
            self.store.delete(session)
        except OSError as exc:
            show_message(self.root, "删不掉", str(exc), family=self.family)
        self.sessions = [s for s in self.sessions if s.id != session.id]
        if not self.sessions:
            self.sessions = [self.store.new()]
        if current:
            self.session = self.sessions[0]
            self._load_history()
            self._render_messages()
        self._refresh_list()

    def _persist_session(self, session: Session):
        if session.messages:
            try:
                self.store.save(session)
            except OSError as exc:
                self._append(f"· 会话没存上：{exc}\n\n", "warn")

    def _persist(self):
        self._persist_session(self.session)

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
            self._draw_user(msg)
        elif msg.text.lstrip().startswith(("· ", "！ ")):
            self._draw_notice(msg)
        else:
            self._draw_shell(msg)

    def _draw_notice(self, msg):
        """系统提示：没有头像行，只有一行灰字（警告用黄字）。"""
        tag = "warn" if msg.text.lstrip().startswith("！ ") else "meta"
        self._append(msg.text.rstrip() + "\n\n", tag)

    def _notice(self, text: str, warn: bool = False):
        """界面上的一句提示，写进会话里（重排、切会话都还在）。"""
        msg = self.session.add("shell", ("！ " if warn else "· ") + text.strip())
        self._insert_message(msg)
        self._persist()
        self._refresh_list()

    def _chat_width(self) -> int:
        w = self.chat.winfo_width()
        if w <= 120:
            w = 1080 - 221 - 13 - 2 * CHAT_PADX
        return max(240, w - 2 * CHAT_PADX)

    def _draw_user(self, msg):
        stamp = _clock(msg.ts)
        head = f"你 · {stamp}" if stamp else "你"
        self._append(head + "\n", "user_name", see=False)
        bubble = bubble_canvas(self.chat, msg.text.rstrip(), self._chat_width(),
                               family=self.family, size=11, fill=BUBBLE_BG,
                               outline=BUBBLE_LINE, background=BG)
        self.chat.configure(state="normal")
        self.chat.window_create("end", window=bubble, align="baseline", padx=0, pady=0)
        self.chat.insert("end", "\n", "bubble_gap")
        self.chat.configure(state="disabled")
        self.chat.see("end")

    def _draw_shell(self, msg):
        stamp = _clock(msg.ts)
        head = f"shell · {stamp}" if stamp else "shell"
        self._append(head + "\n", "shell_name", see=False)
        self._append(msg.text.rstrip() + "\n", "shell", see=False)
        if msg.meta:
            self._append(msg.meta.rstrip() + "\n", "meta", see=False)
        self._append("\n", "meta")

    def _on_chat_resize(self, event):
        """窗口宽度变了就重排气泡（宽度差太小就不动，免得一直重画）。"""
        if abs(event.width - self._chat_w) < 14:
            return
        self._chat_w = event.width
        if self._resize_job is not None:
            self.root.after_cancel(self._resize_job)
        self._resize_job = self.root.after(200, self._reflow)

    def _reflow(self):
        self._resize_job = None
        self._render_messages()

    def _welcome(self):
        title = "新对话" if self.session.title == "新对话" else f"「{self.session.title}」"
        self._append(f"shell v{VERSION} · {title}\n", "shell_name")
        self._append(
            "我是跑在你这台电脑上的本地 agent：模型自己训练，推理不联网。\n"
            "可以陪你聊天、联网查资料、在工作目录里建和改文件。\n"
            f"工作目录：{self.agent.workspace}\n"
            + ("把文件拖进窗口就能让我读它；目录外的会先问你一句。"
               if self.drop_ok else
               "拖放这次没加载上（tkinterdnd2 没生效），用 Ctrl+O 选文件也一样。")
            + "\n"
            "左侧每个会话各记各的上下文，关掉软件再打开也还在。输入 /help 看全部用法。\n\n",
            "shell")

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

    def _input_text(self) -> str:
        if self._placeholder_on:
            return ""
        return self.input.get("1.0", "end").strip()

    def _send(self):
        if self.busy:
            return
        text = self._input_text()
        if not text:
            return
        self.input.delete("1.0", "end")
        self._placeholder_on = False
        self.input.configure(fg=FG)
        msg = self.session.add("user", text)
        self._draw_user(msg)
        self._persist()
        self._refresh_list()
        self.busy = True
        self.send_btn.set_text("思考")
        self.send_btn.set_enabled(False)
        self.hint.configure(text="正在处理…", fg=MUTED)

        def work():
            try:
                reply = self.agent.chat(text)
            except Exception as exc:  # 兜底，界面不能崩
                self.queue.put(("error", f"{exc.__class__.__name__}: {exc}"))
            else:
                self.queue.put(("reply", reply))

        threading.Thread(target=work, daemon=True).start()

    def _poll(self):
        self._beat = time.time()
        try:
            while True:
                kind, payload = self.queue.get_nowait()
                if kind == "reply":
                    self._show_reply(payload)
                elif kind == "event":
                    level, msg = payload
                    self._append(f"· {msg}\n\n", "warn" if level == "warn" else "meta")
                elif kind == "ask_outside":
                    box = payload
                    box["result"] = self._confirm_outside(Path(box["path"]))
                    box["done"].set()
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
        msg = self.session.add("shell", text, meta)
        self._draw_shell(msg)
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

    @staticmethod
    def _status_text(st: dict) -> str:
        if st["model_ok"]:
            return "本地模型 · {:,.0f} 参数".format(st["params"])
        return "模型未加载"

    def _idle(self):
        self.busy = False
        self.send_btn.set_text("发送")
        self.send_btn.set_enabled(True)
        self.hint.configure(text=HINT, fg=DIM)
        self.input.focus_set()
        st = self.agent.stats()
        self.status.configure(text=self._status_text(st), fg=OK if st["model_ok"] else WARN)

    # ------------------------------------------------------------------
    # 按钮
    # ------------------------------------------------------------------
    def _clear(self):
        if self.busy:
            return
        self.agent.reset()   # 顺带收回目录外的读取授权
        self.session.clear()
        self._persist()
        self._render_messages()
        self._refresh_list()

    def _model_info(self):
        if self.busy:
            return
        reply = self.agent.chat("/model")
        self._show_reply(reply)

    def _change_dir(self):
        path = filedialog.askdirectory(title="选择工作目录", initialdir=str(self.agent.workspace))
        if path:
            self.agent.set_workspace(path)
            self._notice(f"工作目录已切换到：{path}")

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
            show_message(self.root, "打开目录失败", str(exc), family=self.family)

    def _state_dir(self) -> Path:
        base = os.environ.get("SHELL_HOME")
        return Path(base).expanduser() if base else Path.home() / "ShellAgent"

    def _report_error(self, exc, val, tb):
        """界面上任何回调抛异常都在这里落地：写日志 + 弹窗说明，不再静默消失。"""
        text = "".join(traceback.format_exception(exc, val, tb))
        try:
            self._state_dir().mkdir(parents=True, exist_ok=True)
            with open(self._state_dir() / "error.log", "a", encoding="utf-8") as f:
                f.write(time.strftime("[%Y-%m-%d %H:%M:%S]\n") + text + "\n")
        except OSError:
            pass
        try:
            show_message(self.root, "这里出错了",
                         f"{val.__class__.__name__}: {val}\n\n"
                         f"细节写进了 {self._state_dir() / 'error.log'}",
                         family=self.family)
        except Exception:
            pass

    def _start_watchdog(self):
        """主线程卡住超过 12 秒，就把所有线程的调用栈写到 ~/ShellAgent/hang_*.txt。

        卡死的时候人是点不动的，所以只能由后台线程动手留证据。
        """
        def loop():
            while True:
                time.sleep(2.0)
                if time.time() - self._beat < 12:
                    self._hang_dumped = False
                    continue
                if self._hang_dumped:
                    continue
                self._hang_dumped = True
                try:
                    self._state_dir().mkdir(parents=True, exist_ok=True)
                    path = self._state_dir() / time.strftime("hang_%Y%m%d_%H%M%S.txt")
                    chunks = []
                    for tid, frame in sys._current_frames().items():
                        chunks.append(f"--- thread {tid} ---\n"
                                      + "".join(traceback.format_stack(frame)))
                    path.write_text("\n".join(chunks), encoding="utf-8")
                except Exception:
                    pass

        threading.Thread(target=loop, daemon=True).start()

    def _close(self):
        self._persist()
        self.root.destroy()

    def run(self):
        self.root.mainloop()


def main(argv: list[str] | None = None):
    workspace = None
    args = argv if argv is not None else sys.argv[1:]
    if "--no-dnd" in args:
        os.environ["SHELL_NO_DND"] = "1"
        args = [a for a in args if a != "--no-dnd"]
    if "--no-splash" in args:
        os.environ["SHELL_NO_SPLASH"] = "1"
        args = [a for a in args if a != "--no-splash"]
    if args and not args[0].startswith("-"):
        workspace = args[0]
    ShellGUI(workspace).run()
