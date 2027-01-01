"""用 Pillow 画 shell 的图标：深色圆角底 + 扇贝（上蓝下紫粉），输出 assets/shell.ico。

不放二进制进仓库，构建前跑这个脚本现场生成，任何平台画出来都一样：

    pip install pillow
    python build/make_icon.py
"""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

SIZE = 256
SS = 4                      # 超采样，先画 1024 再缩回 256
N = SIZE * SS

TILE_TOP = (15, 17, 23)
TILE_BOTTOM = (30, 34, 45)
TILE_RADIUS = 0.225
STOPS = [                   # 贝壳身体的竖直渐变：上蓝 → 紫 → 下粉
    (0.00, (46, 104, 255)),
    (0.20, (76, 141, 255)),
    (0.46, (108, 132, 255)),
    (0.70, (150, 118, 255)),
    (0.88, (214, 122, 226)),
    (1.00, (255, 123, 184)),
]
RIB = (18, 26, 44)
LOBE = 9                    # 扇贝外缘波数
HALF = math.radians(70)     # 扇形半角
CX = N * 0.5
AY = N * 0.720              # 铰合部（底部尖端）位置
RX = N * 0.318
RY = N * 0.382


def lerp(a, b, t):
    return a + (b - a) * t


def color_at(t: float):
    t = min(1.0, max(0.0, t))
    for i in range(len(STOPS) - 1):
        p0, c0 = STOPS[i]
        p1, c1 = STOPS[i + 1]
        if t <= p1:
            k = 0.0 if p1 == p0 else (t - p0) / (p1 - p0)
            return tuple(int(round(lerp(c0[j], c1[j], k))) for j in range(3))
    return STOPS[-1][1]


def outer(theta: float):
    """贝壳外缘上的点：9 个扇贝波浪，波峰朝外。"""
    r = 1.0 + 0.052 * math.cos(LOBE * theta)
    return (CX + RX * r * math.sin(theta), AY - RY * r * math.cos(theta))


def bezier(p0, p1, p2, p3, steps=60):
    out = []
    for i in range(steps + 1):
        t = i / steps
        u = 1 - t
        x = u**3 * p0[0] + 3 * u**2 * t * p1[0] + 3 * u * t**2 * p2[0] + t**3 * p3[0]
        y = u**3 * p0[1] + 3 * u**2 * t * p1[1] + 3 * u * t**2 * p2[1] + t**3 * p3[1]
        out.append((x, y))
    return out


def shell_points():
    """外缘弧 → 右侧收口曲线 → 铰合小尖 → 左侧收口曲线。"""
    pts = []
    steps = 300
    for i in range(steps + 1):
        pts.append(outer(-HALF + 2 * HALF * i / steps))
    right = outer(HALF)
    left = outer(-HALF)
    hinge_r = (CX + N * 0.020, AY + N * 0.004)
    hinge_l = (CX - N * 0.020, AY + N * 0.004)
    # 右侧：从外缘拐下来，先略向外鼓再收进铰合部
    pts += bezier(right, (right[0] + N * 0.012, right[1] + N * 0.075),
                  (CX + N * 0.075, AY - N * 0.030), hinge_r, 70)
    # 铰合部的小尖（左右两点之间向下的浅弧）
    pts += bezier(hinge_r, (CX + N * 0.011, AY + N * 0.030),
                  (CX - N * 0.011, AY + N * 0.030), hinge_l, 30)
    # 左侧：镜像收回
    pts += bezier(hinge_l, (CX - N * 0.075, AY - N * 0.030),
                  (left[0] - N * 0.012, left[1] + N * 0.075), left, 70)
    return pts


def pair(t: float, c0, c1):
    return tuple(int(round(lerp(c0[i], c1[i], t))) for i in range(3)) + (255,)


def make_icon(path: Path) -> None:
    canvas = Image.new("RGBA", (N, N), (0, 0, 0, 0))

    # 1. 深色圆角底
    tile = Image.new("RGBA", (N, N))
    td = ImageDraw.Draw(tile)
    for y in range(N):
        td.line([(0, y), (N, y)], fill=pair(y / (N - 1), TILE_TOP, TILE_BOTTOM))
    tile_mask = Image.new("L", (N, N), 0)
    ImageDraw.Draw(tile_mask).rounded_rectangle([0, 0, N - 1, N - 1],
                                               radius=int(N * TILE_RADIUS), fill=255)
    canvas.paste(tile, (0, 0), tile_mask)

    # 2. 贝壳：竖直渐变 + 形状遮罩
    poly = shell_points()
    ys = [p[1] for p in poly]
    top, bottom = min(ys), max(ys)
    body = Image.new("RGBA", (N, N))
    bd = ImageDraw.Draw(body)
    for y in range(int(top) - 1, int(bottom) + 2):
        bd.line([(0, y), (N, y)], fill=color_at((y - top) / max(1.0, bottom - top)) + (255,))
    mask = Image.new("L", (N, N), 0)
    ImageDraw.Draw(mask).polygon(poly, fill=255)
    canvas.paste(body, (0, 0), mask)

    # 3. 放射纹 + 边缘压深 + 顶部一圈淡淡高光（都只作用在贝壳形状内）
    detail = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    dd = ImageDraw.Draw(detail)
    apex_in = (CX, AY - N * 0.045)
    for i in range(1, LOBE + 1):
        th = -HALF + 2 * HALF * i / (LOBE + 1)
        ex, ey = outer(th)
        k = 0.985
        ex = CX + (ex - CX) * k
        ey = AY + (ey - AY) * k
        dd.line([apex_in, (ex, ey)], fill=RIB + (92,), width=int(N * 0.009))

    edge = Image.new("L", (N, N), 0)
    ImageDraw.Draw(edge).polygon(poly, outline=255, width=int(N * 0.012))
    detail.paste(Image.new("RGBA", (N, N), (10, 14, 24, 120)), (0, 0),
                 edge.point(lambda v: v // 2))

    inner = Image.new("L", (N, N), 0)
    ImageDraw.Draw(inner).polygon([(p[0], p[1] + N * 0.010) for p in poly], fill=255)
    inner = inner.filter(ImageFilter.GaussianBlur(N * 0.010))
    rim = Image.new("RGBA", (N, N), (255, 255, 255, 26))
    blank = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    detail.alpha_composite(Image.composite(rim, blank, inner.point(lambda v: max(0, 90 - v))))
    canvas.alpha_composite(Image.composite(detail, blank, mask))

    # 4. 缩回 256 并写 ico
    icon = canvas.resize((SIZE, SIZE), Image.LANCZOS)
    path.parent.mkdir(parents=True, exist_ok=True)
    icon.save(path, format="ICO", sizes=[(256, 256), (128, 128), (64, 64), (48, 48),
                                         (32, 32), (24, 24), (16, 16)])
    print(f"写好 {path}（{path.stat().st_size} 字节）")


if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent
    make_icon(root / "assets" / "shell.ico")
