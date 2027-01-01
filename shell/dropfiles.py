"""把「拖进窗口的文件」变成能处理的东西：解析拖放数据、判断落在工作目录内还是外。

放在单独模块里是为了不拖 window 依赖，测试里能直接跑。
"""

from __future__ import annotations

from pathlib import Path

from .tools.files import TEXT_EXTS


def parse_drop(data: str) -> list[str]:
    """解析 Tk 拖放事件里的 data。

    Windows 上多个路径用空格分开，带空格的路径会被 {} 包起来，
    例如：{C:\\Users\\me\\我的 文档.md} D:\\a.txt
    """
    out: list[str] = []
    buf: list[str] = []
    depth = 0
    for ch in str(data):
        if ch == "{":
            depth += 1
            if depth == 1:
                continue
        elif ch == "}":
            depth = max(0, depth - 1)
            if depth == 0:
                if buf:
                    out.append("".join(buf))
                    buf = []
                continue
        if ch == " " and depth == 0:
            if buf:
                out.append("".join(buf))
                buf = []
            continue
        buf.append(ch)
    if buf:
        out.append("".join(buf))
    return [p for p in (s.strip() for s in out) if p]


def classify(path: str, workspace: str | Path) -> dict:
    """看一眼这个路径：目录 / 文件、在不在工作目录里、是不是能读的文本。"""
    ws = Path(workspace).expanduser().resolve()
    target = Path(path).expanduser()
    try:
        target = target.resolve()
    except OSError:
        return {"path": str(target), "kind": "missing", "reason": "路径解析失败"}

    if not target.exists():
        return {"path": str(target), "kind": "missing", "reason": "这个路径不存在"}

    inside = ws == target or ws in target.parents
    if target.is_dir():
        return {"path": str(target), "kind": "dir", "inside": inside,
                "relative": str(target.relative_to(ws)) if inside else str(target)}

    suffix = target.suffix.lower()
    size = target.stat().st_size
    text_ok = suffix in TEXT_EXTS
    return {
        "path": str(target),
        "kind": "file",
        "inside": inside,
        "relative": str(target.relative_to(ws)) if inside else str(target),
        "suffix": suffix or "（无后缀）",
        "size": size,
        "text_ok": text_ok,
        "reason": "" if text_ok else f"{suffix or '无后缀文件'} 不是文本，我不解析",
    }
