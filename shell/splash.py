"""启动动画：一块无边框小窗，贝壳 logo 张开 → 字母逐个亮起 → 进度条走完 → 淡出。

规矩跟界面其它地方一致：
- 不抢 grab（Windows 上无边框窗抢输入会把整个程序锁死）；
- 全部靠 after 推进，不阻塞、不 wait_window，动画期间主程序照常在后面装配；
- 出任何异常都直接收场并放行主窗口，绝不让启动卡在动画上。
"""

from __future__ import annotations

import math
import time
import tkinter as tk
from tkinter import font as tkfont

CARD = "#141822"
EDGE = "#2a3140"
FG = "#e6edf3"
MUTED = "#79839a"
BLUE = (0x4c, 0x8d, 0xff)
PURPLE = (0xb2, 0x66, 0xf0)

W, H = 420, 236
DURATION = 1400          # 整段动画（毫秒）
FRAME = 33               # ≈30fps
FADE = 220               # 首尾淡入淡出时长

TITLE = "shell"
SUB = "本地模型 · 自己训练的 agent"


def _mix(a, b, t: float) -> str:
    t = 0.0 if t < 0 else (1.0 if t > 1 else t)
    return "#%02x%02x%02x" % tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def _shade(color: str, k: float) -> str:
    """把 #rrggbb 整体压暗/提亮一点。"""
    r = int(color[1:3], 16)
    g = int(color[3:5], 16)
    b = int(color[5:7], 16)
    clip = lambda v: max(0, min(255, int(v * k)))
    return "#%02x%02x%02x" % (clip(r), clip(g), clip(b))


class Splash:
    """用法：Splash(root, on_done) —— 动画结束后回调 on_done，然后自己销毁。"""

    def __init__(self, parent: tk.Misc, on_done, family: str = "TkDefaultFont"):
        self._on_done = on_done
        self._t0 = None
        self._closed = False

        top = self.top = tk.Toplevel(parent)
        top.overrideredirect(True)
        top.configure(bg=EDGE)
        try:
            top.attributes("-alpha", 0.0)
        except tk.TclError:
            pass
        sw, sh = top.winfo_screenwidth(), top.winfo_screenheight()
        x, y = (sw - W) // 2, int(sh * 0.38) - H // 2
        top.geometry(f"{W}x{H}+{x}+{y}")

        cv = self.cv = tk.Canvas(top, width=W - 2, height=H - 2, bg=CARD,
                                 bd=0, highlightthickness=0)
        cv.pack(padx=1, pady=1)
        self._family = family

        # 背景：极淡的竖向渐变，别让人看着像一块死板的纯色
        for i in range(0, H, 4):
            cv.create_rectangle(0, i, W, i + 4, width=0,
                                fill=_mix((0x17, 0x1c, 0x27), (0x10, 0x13, 0x1a),
                                          i / float(H)))

        self._cx, self._cy, self._r = W / 2.0, 126.0, 52.0
        self._logo_items: list[int] = []      # 每帧重画的扇形，记着好删

        # 标题逐字母：先量好整行宽度，再从左边一个个点亮，不会左右跳
        self._font = tkfont.Font(family=family, size=24, weight="bold")
        total = sum(self._font.measure(ch) for ch in TITLE)
        left = self._cx - total / 2.0
        self._letters: list[tuple[int, float]] = []
        for ch in TITLE:
            wid = self._font.measure(ch)
            item = cv.create_text(left + wid / 2.0, 178, text=ch, font=self._font,
                                  fill=CARD)
            self._letters.append((item, left + wid / 2.0))
            left += wid

        self._sub = cv.create_text(self._cx, 202, text=SUB, fill=CARD,
                                   font=(family, 9))
        self._bar_y = 218
        self._bar_x0, self._bar_x1 = self._cx - 110, self._cx + 110
        cv.create_line(self._bar_x0, self._bar_y, self._bar_x1, self._bar_y,
                       fill="#232936", width=2)
        self._bar = cv.create_line(self._bar_x0, self._bar_y, self._bar_x0,
                                   self._bar_y, fill=_mix(BLUE, PURPLE, 0.0), width=2)

        top.after(FRAME, self._tick)

    # ------------------------------------------------------------------
    def _draw(self, t: int) -> None:
        cv = self.cv
        # 贝壳：9 片扇形，从左蓝到右紫，一片片张开
        spread = 192.0 * min(1.0, (t / 520.0) ** 0.7)          # 张角（度）
        scale = 0.55 + 0.45 * min(1.0, t / 620.0)
        steps = 7
        for item in self._logo_items:
            cv.delete(item)
        self._logo_items = []
        n = 9
        top_arc = -spread / 2.0
        for i in range(n):
            a0 = top_arc + i * spread / n
            a1 = a0 + spread / n * 0.9
            pts: list[float] = []
            for k in range(steps + 1):
                a = math.radians(a0 + (a1 - a0) * k / steps)
                pts += [self._cx + self._r * scale * math.sin(a),
                        self._cy - self._r * scale * math.cos(a)]
            for k in range(steps + 1, -1, -1):
                a = math.radians(a0 + (a1 - a0) * k / steps)
                r2 = self._r * scale * 0.07
                pts += [self._cx + r2 * math.sin(a), self._cy - r2 * math.cos(a)]
            fill = _mix(BLUE, PURPLE, i / (n - 1.0))
            if i % 2:
                fill = _shade(fill, 0.8)
            self._logo_items.append(cv.create_polygon(pts, fill=fill, outline=""))
        # 铰口：底部一颗扁扁的椭圆，把扇根收住
        rw, rh = self._r * scale * 0.30, self._r * scale * 0.13
        self._logo_items.append(cv.create_oval(
            self._cx - rw, self._cy - rh * 0.2, self._cx + rw, self._cy + rh * 1.8,
            fill=_shade(_mix(BLUE, PURPLE, 0.45), 0.62), outline=""))

        # 标题：每个字母从 1/4 处开始，间隔 70ms 依次亮起
        for i, (item, _x) in enumerate(self._letters):
            start = 300 + i * 70
            p = (t - start) / 180.0
            cv.itemconfigure(item, fill=_mix((0x14, 0x18, 0x22), (0xe6, 0xed, 0xf3), p))
        cv.itemconfigure(self._sub, fill=_mix((0x14, 0x18, 0x22), (0x79, 0x83, 0x9a),
                                              (t - 620) / 260.0))
        # 进度条
        p = (t - 420) / 760.0
        p = 0.0 if p < 0 else (1.0 if p > 1 else p)
        cv.coords(self._bar, self._bar_x0, self._bar_y,
                  self._bar_x0 + (self._bar_x1 - self._bar_x0) * p, self._bar_y)
        cv.itemconfigure(self._bar, fill=_mix(BLUE, PURPLE, p))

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
