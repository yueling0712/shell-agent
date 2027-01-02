"""自绘小部件：圆角按钮、统一深色风格的对话框。

tkinter 自带的 Button 在 Windows 上是方角灰底，messagebox / simpledialog 也是系统灰窗口，
跟这套深色界面放一起很违和，所以这里用 Canvas 画按钮、用 Toplevel 画对话框。
"""

from __future__ import annotations

import math
import tkinter as tk
from tkinter import font as tkfont

# 调色板跟界面保持一致
LINE = "#232833"
PANEL = "#181b23"
INPUT_BG = "#1e222c"
FG = "#e6edf3"
MUTED = "#8b95a7"
DIM = "#6b7484"
ACCENT = "#4c8dff"
SEL_BG = "#202a36"

STYLES = {
    "primary": {
        "fill": "#4c8dff", "hover": "#5f9bff", "press": "#3b76e0",
        "fg": "#ffffff", "fg_hover": "#ffffff",
        "off_fill": "#2c3444", "off_fg": "#5d6675",
    },
    "ghost": {
        "fill": "#1e222c", "hover": "#272e3b", "press": "#191d26",
        "fg": "#8b95a7", "fg_hover": "#e6edf3",
        "off_fill": "#181b23", "off_fg": "#454c59",
    },
    "danger": {
        "fill": "#3a2328", "hover": "#4d2a30", "press": "#301b20",
        "fg": "#f0898c", "fg_hover": "#ff9ea1",
        "off_fill": "#241a1e", "off_fg": "#6b5459",
    },
}


def round_rect_points(x0: float, y0: float, x1: float, y1: float, r: float,
                      steps: int = 7) -> list[float]:
    """圆角矩形的顶点（用小段圆弧逼近四个角，交给 create_polygon 填充）。"""
    r = max(0.0, min(r, (x1 - x0) / 2, (y1 - y0) / 2))
    corners = (
        (x1 - r, y0 + r, -90, 0),
        (x1 - r, y1 - r, 0, 90),
        (x0 + r, y1 - r, 90, 180),
        (x0 + r, y0 + r, 180, 270),
    )
    pts: list[float] = []
    for cx, cy, a0, a1 in corners:
        for i in range(steps + 1):
            ang = math.radians(a0 + (a1 - a0) * i / steps)
            pts.append(cx + r * math.cos(ang))
            pts.append(cy + r * math.sin(ang))
    return pts


def bubble_canvas(master, text: str, avail: int, *, family: str = "TkDefaultFont",
                  size: int = 11, pad_x: int = 14, pad_y: int = 9, radius: int = 14,
                  fill: str = "#24303f", outline: str = "#33445c", fg: str = "#e6edf3",
                  background: str = "#12141a", max_ratio: float = 0.74) -> tk.Canvas:
    """右对齐的圆角气泡：画布占满一行宽度，气泡本身只包住文字。"""
    limit = max(120, int(avail * max_ratio) - pad_x * 2)
    cv = tk.Canvas(master, bg=background, bd=0, highlightthickness=0)
    item = cv.create_text(pad_x, pad_y, text=text, font=(family, size), fill=fg,
                          anchor="nw", width=limit, justify="left")
    x0, y0, x1, y1 = cv.bbox(item)
    bubble_w = (x1 - x0) + pad_x * 2
    bubble_h = (y1 - y0) + pad_y * 2
    width = max(avail, bubble_w)
    cv.configure(width=width, height=bubble_h + 3)
    left = width - bubble_w
    cv.coords(item, left + pad_x, pad_y)
    shape = cv.create_polygon(
        round_rect_points(left + 1.5, 1.5, width - 1.5, bubble_h + 1.5, radius),
        fill=fill, outline=outline, width=1)
    cv.tag_lower(shape)
    return cv


class PillButton(tk.Canvas):
    """圆角按钮。支持三种风格、悬停/按下反馈、禁用态、改文字。"""

    def __init__(self, master, text: str, command=None, *, family: str = "TkDefaultFont",
                 size: int = 10, bold: bool = True, kind: str = "primary",
                 height: int = 34, width: int | None = None, pad: int = 16,
                 background: str = PANEL, radius: float | None = None):
        self._style = STYLES.get(kind, STYLES["primary"])
        self._font = tkfont.Font(family=family, size=size, weight="bold" if bold else "normal")
        text_px = self._font.measure(text) + pad * 2
        super().__init__(master, bg=background, bd=0, highlightthickness=0,
                         height=height, width=width or text_px,
                         cursor="hand2", takefocus=0)
        self._text = text
        self._command = command
        self._radius = height / 2 if radius is None else radius
        self._enabled = True
        self._hover = False
        self._pressed = False
        self._bg = background
        self._shape = None
        self._label = None
        self.bind("<Configure>", lambda e: self._redraw())
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)

    # -- 对外接口 ------------------------------------------------------
    def set_text(self, text: str):
        self._text = text
        self._redraw()

    def set_enabled(self, enabled: bool):
        self._enabled = bool(enabled)
        self.configure(cursor="hand2" if self._enabled else "arrow")
        if not self._enabled:
            self._hover = False
            self._pressed = False
        self._redraw()

    @property
    def enabled(self) -> bool:
        return self._enabled

    # -- 绘制 ----------------------------------------------------------
    def _fill(self) -> tuple[str, str]:
        st = self._style
        if not self._enabled:
            return st["off_fill"], st["off_fg"]
        if self._pressed:
            return st["press"], st["fg_hover"]
        if self._hover:
            return st["hover"], st["fg_hover"]
        return st["fill"], st["fg"]

    def _redraw(self):
        w = self.winfo_width()
        h = self.winfo_height()
        if w <= 1 or h <= 1:
            return
        fill, fg = self._fill()
        inset = 1
        pts = round_rect_points(inset, inset, w - inset, h - inset, self._radius)
        if self._shape is None:
            self._shape = self.create_polygon(pts, fill=fill, outline="", width=0)
        else:
            self.coords(self._shape, *pts)
            self.itemconfigure(self._shape, fill=fill)
        if self._label is None:
            self._label = self.create_text(w / 2, h / 2 + 1, text=self._text, fill=fg,
                                           font=self._font)
        else:
            self.coords(self._label, w / 2, h / 2 + 1)
            self.itemconfigure(self._label, text=self._text, fill=fg)

    # -- 交互 ----------------------------------------------------------
    def _on_enter(self, _event=None):
        if self._enabled:
            self._hover = True
            self._redraw()

    def _on_leave(self, _event=None):
        self._hover = False
        self._pressed = False
        self._redraw()

    def _on_press(self, _event=None):
        if self._enabled:
            self._pressed = True
            self._redraw()

    def _on_release(self, event=None):
        was_pressed = self._pressed
        self._pressed = False
        self._redraw()
        if not was_pressed or not self._enabled:
            return
        if event is not None:
            inside = 0 <= event.x <= self.winfo_width() and 0 <= event.y <= self.winfo_height()
            if not inside:
                return
        if callable(self._command):
            self._command()


class ShellDialog(tk.Toplevel):
    """跟界面同色的模态小窗，代替 tkinter 的 messagebox / simpledialog。"""

    def __init__(self, parent: tk.Misc, title: str, message: str = "", *,
                 family: str = "TkDefaultFont", mode: str = "text",
                 initial: str = "", ok_text: str = "确定", cancel_text: str = "取消",
                 danger: bool = False, width: int = 420):
        super().__init__(parent)
        self.result = None
        self._parent = parent
        self._family = family

        # 已经有一个模态窗在等答案的时候，再来一个就会抓两次 grab，
        # 结果是整个窗口点不动、只能去任务管理器杀进程——所以直接让位。
        top = parent.winfo_toplevel()
        if getattr(top, "_shell_dialog_active", False):
            self.result = None if mode == "text" else False
            self.withdraw()
            self.destroy()
            return
        top._shell_dialog_active = True
        self._owner = top
        self.bind("<Destroy>", self._on_destroy)

        self.overrideredirect(True)
        self.configure(bg=LINE)
        self.transient(parent.winfo_toplevel())

        body = tk.Frame(self, bg=PANEL)
        body.pack(fill="both", expand=True, padx=1, pady=1)

        head = tk.Frame(body, bg=PANEL)
        head.pack(fill="x", padx=18, pady=(14, 6))
        title_lbl = tk.Label(head, text=title, bg=PANEL, fg=FG,
                             font=(family, 11, "bold"), anchor="w")
        title_lbl.pack(side="left")
        close = tk.Label(head, text="✕", bg=PANEL, fg=DIM, font=(family, 10),
                         cursor="hand2", padx=6)
        close.pack(side="right")
        close.bind("<Button-1>", lambda e: self._cancel())
        close.bind("<Enter>", lambda e: close.configure(fg=FG))
        close.bind("<Leave>", lambda e: close.configure(fg=DIM))
        for w in (head, title_lbl):
            w.bind("<ButtonPress-1>", self._start_drag)
            w.bind("<B1-Motion>", self._do_drag)

        self._entry = None
        if mode == "text":
            self._entry_wrap = tk.Frame(body, bg=INPUT_BG, highlightthickness=1,
                                        highlightbackground="#2a3040",
                                        highlightcolor=ACCENT)
            self._entry_wrap.pack(fill="x", padx=18, pady=(2, 4))
            entry = self._entry = tk.Entry(self._entry_wrap, bg=INPUT_BG, fg=FG, bd=0,
                                           insertbackground=FG, font=(family, 11),
                                           highlightthickness=0)
            entry.pack(fill="x", padx=10, pady=8)
            if message:
                tk.Label(body, text=message, bg=PANEL, fg=DIM, font=(family, 9),
                         anchor="w", justify="left").pack(fill="x", padx=18, pady=(0, 2))
            entry.insert(0, initial)
            entry.select_range(0, "end")
            entry.bind("<Return>", lambda e: self._ok())
            entry.bind("<Escape>", lambda e: self._cancel())
            entry.focus_set()
        else:
            tk.Label(body, text=message, bg=PANEL, fg="#c7d0dc", font=(family, 10),
                     anchor="w", justify="left", wraplength=width - 40).pack(
                fill="x", padx=18, pady=(2, 10))

        row = tk.Frame(body, bg=PANEL)
        row.pack(fill="x", padx=18, pady=(8, 16))
        ok = PillButton(row, ok_text, self._ok, family=family, size=10,
                        kind="danger" if danger else "primary", height=32, pad=22,
                        background=PANEL)
        ok.pack(side="right")
        cancel = PillButton(row, cancel_text, self._cancel, family=family, size=10,
                            kind="ghost", height=32, pad=20, background=PANEL)
        cancel.pack(side="right", padx=(0, 8))

        self.bind("<Escape>", lambda e: self._cancel())
        self.bind("<Return>", lambda e: self._ok())

        self.update_idletasks()
        w = width
        h = max(self.winfo_reqheight(), 150)
        px, py = parent.winfo_rootx(), parent.winfo_rooty()
        pw, ph = parent.winfo_width(), parent.winfo_height()
        x = px + max(0, (pw - w) // 2)
        y = py + max(0, (ph - h) // 3)
        self.geometry(f"{w}x{h}+{x}+{y}")

        self._drag = None
        # 这里刻意不调 grab_set：Windows 上给 overrideredirect 的无边框 Toplevel 设 grab，
        # 只要窗口没能真正成为“可见 + 有焦点”的窗口，输入就会被一个看不见的窗抢走，
        # 表现就是整个程序点不动、只能去任务管理器杀进程。
        # 取代做法：顶到最前 + 抢焦点 + wait_window 等结果，代码流和之前一模一样。
        try:
            self.lift()
            self.attributes("-topmost", True)
        except tk.TclError:
            pass
        if self._entry is None:
            self.focus_force()
        else:
            self._entry.focus_force()
        self.wait_window(self)

    # -- 拖动 ----------------------------------------------------------
    def _start_drag(self, event):
        self._drag = (event.x_root - self.winfo_rootx(), event.y_root - self.winfo_rooty())

    def _do_drag(self, event):
        if not self._drag:
            return
        dx, dy = self._drag
        self.geometry(f"+{event.x_root - dx}+{event.y_root - dy}")

    # -- 结果 ----------------------------------------------------------
    def _release(self):
        try:
            if getattr(self, "_owner", None) is not None:
                self._owner._shell_dialog_active = False
        except Exception:
            pass

    def _on_destroy(self, event=None):
        if event is not None and event.widget is not self:
            return
        self._release()

    def _ok(self):
        if self._entry is not None:
            self.result = self._entry.get().strip() or None
        else:
            self.result = True
        self._release()
        self.destroy()

    def _cancel(self):
        self.result = None if self._entry is not None else False
        self._release()
        self.destroy()


class ContextMenu(tk.Toplevel):
    """右键菜单：跟界面同色的小面板，点外面或按 Esc 关掉。"""

    def __init__(self, parent: tk.Misc, items, *, family: str = "TkDefaultFont",
                 width: int = 150):
        super().__init__(parent)
        self.overrideredirect(True)
        self.configure(bg=LINE)
        self._family = family
        self._parent = parent
        self._outside_id = None
        body = tk.Frame(self, bg=PANEL)
        body.pack(fill="both", expand=True, padx=1, pady=1)
        for entry in items:
            label, callback = entry[0], entry[1]
            kind = entry[2] if len(entry) > 2 else "normal"
            if label is None:
                tk.Frame(body, bg=LINE, height=1).pack(fill="x", padx=10, pady=4)
                continue
            fg = "#f0898c" if kind == "danger" else "#cfd8e3"
            row = tk.Frame(body, bg=PANEL, cursor="hand2")
            row.pack(fill="x")
            lbl = tk.Label(row, text=label, bg=PANEL, fg=fg, anchor="w",
                           font=(family, 10))
            lbl.pack(fill="x", padx=14, pady=6)
            for w in (row, lbl):
                w.bind("<Enter>", lambda e, r=row, l=lbl: (r.configure(bg=SEL_BG),
                                                          l.configure(bg=SEL_BG, fg=FG)))
                w.bind("<Leave>", lambda e, r=row, l=lbl, c=fg: (r.configure(bg=PANEL),
                                                                 l.configure(bg=PANEL, fg=c)))
                w.bind("<Button-1>", lambda e, cb=callback: self._choose(cb))
        self.update_idletasks()
        self._menu_w = width
        self._menu_h = self.winfo_reqheight() + 2
        self.bind("<Escape>", lambda e: self.close())
        self.bind("<Button-1>", self._outside)
        # 同样不抢 grab：菜单抢了 grab，再由菜单项弹出对话框，两次抓取在 Windows 上
        # 就是“点删除直接卡死”的经典死法。改成“点别处就收起”。

    def show(self, x: int, y: int):
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        if x + self._menu_w > sw:
            x = sw - self._menu_w - 8
        if y + self._menu_h > sh:
            y = sh - self._menu_h - 8
        self.geometry(f"{self._menu_w}x{self._menu_h}+{x}+{y}")
        try:
            self.lift()
        except tk.TclError:
            pass
        self.focus_force()
        try:
            top = self._parent.winfo_toplevel()
            self._outside_id = top.bind("<Button-1>", self._maybe_outside, add="+")
        except (tk.TclError, AttributeError):
            self._outside_id = None

    def _choose(self, callback):
        self.close()
        # 延到下一个事件循环再执行：不要在“正在销毁的菜单”的按键回调里直接开模态窗
        if callable(callback):
            try:
                self._parent.after(10, callback)
            except tk.TclError:
                callback()

    def _maybe_outside(self, event=None):
        if not self.winfo_exists():
            return
        try:
            under = self._parent.winfo_containing(event.x_root, event.y_root)
        except (tk.TclError, KeyError, AttributeError):
            under = None
        if under is not None and str(under).startswith(str(self)):
            return
        self.close()

    def _outside(self, event):
        if event.x < 0 or event.y < 0 or event.x > self._menu_w or event.y > self._menu_h:
            self.close()

    def close(self):
        if not self.winfo_exists():
            return
        if self._outside_id:
            try:
                self._parent.winfo_toplevel().unbind("<Button-1>", self._outside_id)
            except tk.TclError:
                pass
            self._outside_id = None
        try:
            self.destroy()
        except tk.TclError:
            pass


# ---- 便捷函数 --------------------------------------------------------
def popup_menu(parent: tk.Misc, event, items, *, family: str = "TkDefaultFont") -> ContextMenu:
    menu = ContextMenu(parent, items, family=family)
    menu.show(event.x_root, event.y_root)
    return menu


def ask_text(parent, title: str, message: str = "", *, initial: str = "",
             ok_text: str = "保存", family: str = "TkDefaultFont") -> str | None:
    dlg = ShellDialog(parent, title, message, family=family, mode="text",
                      initial=initial, ok_text=ok_text)
    value = dlg.result
    return value or None


def ask_yes_no(parent, title: str, message: str, *, ok_text: str = "确定",
               cancel_text: str = "取消", danger: bool = False,
               family: str = "TkDefaultFont") -> bool:
    dlg = ShellDialog(parent, title, message, family=family, mode="confirm",
                      ok_text=ok_text, cancel_text=cancel_text, danger=danger)
    return bool(dlg.result)


def show_message(parent, title: str, message: str, *, family: str = "TkDefaultFont"):
    dlg = ShellDialog(parent, title, message, family=family, mode="confirm",
                      ok_text="知道了", cancel_text="关闭")
    return dlg.result
