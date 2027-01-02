"""启动动画：无边框小窗，贝壳 logo 展开 → 字母逐个亮起 → 进度条走完 → 淡出。

规矩跟界面其它地方一致：
- 不抢 grab（Windows 上无边框窗抢输入会把整个程序锁死）；
- 全部靠 after 推进，不阻塞、不 wait_window，动画期间主程序照常在后面装配；
- 出任何异常都直接收场并放行主窗口，绝不让启动卡在动画上。

想要静态版：启动加 --no-splash，或设 SHELL_NO_SPLASH=1。
"""

from __future__ import annotations

import math
import time
import tkinter as tk
from tkinter import font as tkfont

from .config import VERSION

CARD = "#131720"
EDGE = "#283043"
FG = "#e9eff6"
MUTED = "#79839a"
DIM = "#4d5666"
TRACK = "#232b39"
BLUE = (0x4c, 0x8d, 0xff)
CYAN = (0x6f, 0xd3, 0xff)
PURPLE = (0xb2, 0x66, 0xf0)

W, H = 460, 262
DURATION = 1500          # 整段动画（毫秒）
FRAME = 33               # ≈30fps
FADE = 220               # 首尾淡入淡出时长
RIBS = 11                # 贝壳的肋
SPREAD = 188.0           # 完全张开时的张角（度）

TITLE = "shell"
TRACKING = 3             # 字距
SUB = "本地模型 · 一个自己训练的 agent"


def _rgb(c):
    """颜色既可能是 (r,g,b) 元组，也可能是 "#rrggbb"，统一成元组。"""
    if isinstance(c, str):
        return (int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16))
    return c


def _mix(a, b, t: float) -> str:
    a, b = _rgb(a), _rgb(b)
    t = 0.0 if t < 0 else (1.0 if t > 1 else t)
    return "#%02x%02x%02x" % tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def _shade(color, k: float) -> str:
    """把颜色整体压暗（k<1）或提亮（k>1）。"""
    rgb = _rgb(color)
    return "#" + "".join("%02x" % max(0, min(255, int(v * k))) for v in rgb)


def _ease(t: float) -> float:
    """ease-out cubic：起步快、收尾稳，比线性耐看。"""
    t = 0.0 if t < 0 else (1.0 if t > 1 else t)
    return 1.0 - (1.0 - t) ** 3


class Splash:
    """用法：Splash(root, on_done) —— 动画结束后回调 on_done，然后自己销毁。"""

    def __init__(self, parent: tk.Misc, on_done, family: str = "TkDefaultFont"):
        self._on_done = on_done
        self._t0 = None
        self._closed = False
        self._family = family

        top = self.top = tk.Toplevel(parent)
        top.overrideredirect(True)
        top.configure(bg=EDGE)
        try:
            top.attributes("-alpha", 0.0)
            top.attributes("-topmost", True)
        except tk.TclError:
            pass
        sw, sh = top.winfo_screenwidth(), top.winfo_screenheight()
        x, y = (sw - W) // 2, int(sh * 0.40) - H // 2
        top.geometry(f"{W}x{H}+{x}+{y}")

        cw, ch = W - 2, H - 2
        cv = self.cv = tk.Canvas(top, width=cw, height=ch, bg=CARD, bd=0,
                                 highlightthickness=0)
        cv.pack(padx=1, pady=1)

        # 背景：竖向极淡渐变 + 顶部一道高光，别像一块死掉的纯色板
        for i in range(0, ch, 3):
            cv.create_rectangle(0, i, cw, i + 3, width=0,
                                fill=_mix((0x18, 0x1e, 0x2b), (0x0d, 0x10, 0x16),
                                          i / float(ch)))
        cv.create_line(1, 1, cw - 1, 1, fill="#323b50")

        self._cx, self._cy, self._r = cw / 2.0, 102.0, 38.0
        self._glow: list[int] = []
        self._logo_items: list[int] = []

        # 标题逐字母排布：一次量好宽度，之后只改颜色和 y，不会左右跳
        self._font = tkfont.Font(family=family, size=25, weight="bold")
        total = sum(self._font.measure(c) for c in TITLE) + TRACKING * (len(TITLE) - 1)
        left = self._cx - total / 2.0
        self._letters: list[int] = []
        self._letter_y = 170.0
        for ch_ in TITLE:
            wid = self._font.measure(ch_)
            self._letters.append(cv.create_text(left + wid / 2.0, self._letter_y,
                                                text=ch_, font=self._font, fill=CARD))
            left += wid + TRACKING

        self._sub = cv.create_text(self._cx, 194, text=SUB, fill=CARD,
                                   font=(family, 9))
        # 进度条：24 段拼出渐变，走到哪亮到哪
        self._bar_y = 216
        self._bar_x0, self._bar_x1 = self._cx - 116, self._cx + 116
        self._slots = 24
        self._bar_items: list[int] = []
        cv.create_line(self._bar_x0 - 2, self._bar_y, self._bar_x1 + 2, self._bar_y,
                       fill=TRACK, width=3, capstyle="round")
        step = (self._bar_x1 - self._bar_x0) / float(self._slots)
        for i in range(self._slots):
            x0 = self._bar_x0 + i * step
            self._bar_items.append(cv.create_line(x0, self._bar_y, x0 + step + 0.6,
                                                  self._bar_y, fill=TRACK, width=3))
        cv.create_text(self._bar_x1 + 6, 232, text="v" + VERSION, anchor="e",
                       fill=DIM, font=(family, 8))
        cv.create_text(self._bar_x0 - 6, 232, text="正在准备本地模型", anchor="w",
                       fill=DIM, font=(family, 8))

        top.after(FRAME, self._tick)

    # ------------------------------------------------------------------
    def _draw(self, t: int) -> None:
        cv = self.cv
        p = _ease((t - 120) / 620.0)                 # 展开进度
        scale = 0.32 + 0.68 * p

        for item in self._glow + self._logo_items:
            cv.delete(item)
        self._glow = []
        self._logo_items = []

        # 贝壳下面垫一层极淡的暗影，让它像浮在卡片上（不画光晕，免得出现同心圆硬边）
        rr0 = self._r * scale
        if rr0 > 3:
            self._glow.append(cv.create_oval(
                self._cx - rr0 * 0.86, self._cy + rr0 * 0.04,
                self._cx + rr0 * 0.86, self._cy + rr0 * 0.34,
                fill=_mix((0x13, 0x17, 0x20), (0x0b, 0x0d, 0x12), 0.42), outline=""))

        # 贝壳：RIBS 根肋，每根从蓝过渡到紫，留一道细缝当骨线
        spread = SPREAD * min(1.0, scale / 0.86)
        steps = 8
        for i in range(RIBS):
            a0 = -spread / 2.0 + spread * i / RIBS
            a1 = a0 + spread / RIBS * 0.88
            pts: list[float] = []
            for k in range(steps + 1):                 # 外沿：正着走
                a = math.radians(a0 + (a1 - a0) * k / steps)
                pts += [self._cx + self._r * scale * math.sin(a),
                        self._cy - self._r * scale * math.cos(a)]
            for k in range(steps, -1, -1):             # 内沿：倒着回来，才围成一片
                a = math.radians(a0 + (a1 - a0) * k / steps)
                r2 = self._r * scale * 0.16
                pts += [self._cx + r2 * math.sin(a), self._cy - r2 * math.cos(a)]
            fill = _mix(BLUE, PURPLE, i / (RIBS - 1.0))
            if i % 2 == 0:
                fill = _mix(fill, CYAN, 0.16)
            self._logo_items.append(cv.create_polygon(pts, fill=fill, outline=""))
        # 外沿高光：细一圈亮边，贝壳才不是一块扁色块
        rr = self._r * scale
        if rr > 4 and spread > 30:
            self._logo_items.append(cv.create_arc(
                self._cx - rr, self._cy - rr, self._cx + rr, self._cy + rr,
                start=90 - spread / 2.0, extent=spread, style="arc",
                outline=_shade(_mix(BLUE, PURPLE, 0.45), 1.5), width=1.4))
        # 铰口：底部一块扁椭圆，压住所有肋的根
        rw, rh = self._r * scale * 0.27, self._r * scale * 0.115
        self._logo_items.append(cv.create_oval(
            self._cx - rw, self._cy - rh * 0.5, self._cx + rw, self._cy + rh * 1.5,
            fill=_shade(_mix(BLUE, PURPLE, 0.5), 0.55), outline=""))

        # 标题：逐个字母从下方 8px 升起并亮起
        for i, item in enumerate(self._letters):
            q = (t - 560 - i * 80) / 260.0
            q = 0.0 if q < 0 else (1.0 if q > 1 else q)
            cv.itemconfigure(item, fill=_mix((0x13, 0x17, 0x20), (0xe9, 0xef, 0xf6), q))
            cv.coords(item, cv.coords(item)[0], self._letter_y + 8 * (1 - q))
        # 副标题
        cv.itemconfigure(self._sub, fill=_mix((0x13, 0x17, 0x20), (0x79, 0x83, 0x9a),
                                              (t - 900) / 280.0))
        # 进度条：24 段按位置取渐变，走到的段亮、没走到的段是底槽
        q = (t - 420) / 860.0
        q = 0.0 if q < 0 else (1.0 if q > 1 else q)
        fill_n = q * self._slots
        for i, item in enumerate(self._bar_items):
            tint = _mix(BLUE, PURPLE, i / (self._slots - 1.0))
            if i + 1 <= fill_n:
                cv.itemconfigure(item, fill=tint)
            elif i < fill_n:
                cv.itemconfigure(item, fill=_mix(TRACK, tint, fill_n - i))
            else:
                cv.itemconfigure(item, fill=TRACK)

    def _tick(self) -> None:
        if self._closed:
            return
        if self._t0 is None:
            self._t0 = time.time()
        t = int((time.time() - self._t0) * 1000)
        try:
            self._draw(t)
            if t < FADE:
                a = t / float(FADE)
            elif t > DURATION - FADE:
                a = max(0.0, (DURATION - t) / float(FADE))
            else:
                a = 1.0
            self.top.attributes("-alpha", a)
        except tk.TclError:
            self._finish()
            return
        if t >= DURATION:
            self._finish()
        else:
            self.top.after(FRAME, self._tick)

    def _finish(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self.top.destroy()
        except tk.TclError:
            pass
        try:
            self._on_done()
        except Exception:
            pass
