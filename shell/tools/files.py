"""文件能力：工作目录内的创建、读取、修改、列举、删除。

所有路径都被限制在用户指定的工作目录内，越界的请求会直接拒绝。
"""

from __future__ import annotations

import os
import shutil
from datetime import datetime
from pathlib import Path

MAX_READ_CHARS = 20000
TEXT_EXTS = {".txt", ".md", ".py", ".json", ".jsonl", ".csv", ".log", ".ini",
             ".cfg", ".html", ".css", ".js", ".yml", ".yaml", ".bat", ".ps1",
             ".c", ".cpp", ".h", ".java", ".go", ".rs", ".sh", ".toml", ""}


class WorkspaceError(RuntimeError):
    pass


def ensure_workspace(workspace: str | Path) -> Path:
    path = Path(workspace).expanduser().resolve()
    path.mkdir(parents=True, exist_ok=True)
    return path


def resolve(workspace: str | Path, rel: str, allowed: set[str] | None = None) -> Path:
    """把相对路径解析到工作目录内，禁止跳出目录。

    allowed 是「本次对话临时授权的目录外路径」，只有读操作会用到它；
    写、改、删一律只能落在工作目录里。
    """
    ws = Path(workspace).expanduser().resolve()
    raw = str(rel).strip().strip('"').strip("'")
    target = Path(raw).resolve() if os.path.isabs(raw) else (ws / Path(raw)).resolve()
    if ws == target or ws in target.parents:
        return target
    if allowed:
        for extra in allowed:
            try:
                if Path(extra).expanduser().resolve() == target:
                    return target
            except OSError:
                continue
    raise WorkspaceError(f"路径超出工作目录范围，已拒绝：{rel}")


def outside_of(workspace: str | Path, rel: str) -> Path | None:
    """这个路径是不是在工作目录外面？是就返回解析后的绝对路径，否则 None。"""
    ws = Path(workspace).expanduser().resolve()
    raw = str(rel).strip().strip('"').strip("'")
    try:
        target = Path(raw).resolve() if os.path.isabs(raw) else (ws / Path(raw)).resolve()
    except OSError:
        return None
    if ws == target or ws in target.parents:
        return None
    return target


def _decode(raw: bytes) -> str:
    for enc in ("utf-8", "utf-8-sig", "gbk", "utf-16"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def write_file(workspace: str | Path, rel: str, content: str,
               append: bool = False) -> dict:
    target = resolve(workspace, rel)
    target.parent.mkdir(parents=True, exist_ok=True)
    existed = target.exists()
    with open(target, "a" if append else "w", encoding="utf-8", newline="\n") as f:
        f.write(content)
    return {
        "path": str(target),
        "relative": str(target.relative_to(Path(workspace).expanduser().resolve())),
        "bytes": target.stat().st_size,
        "lines": target.read_text(encoding="utf-8", errors="replace").count("\n") + 1,
        "created": not existed,
        "append": append,
    }


def read_file(workspace: str | Path, rel: str, max_chars: int = MAX_READ_CHARS,
              allowed: set[str] | None = None) -> dict:
    target = resolve(workspace, rel, allowed=allowed)
    if not target.exists():
        raise WorkspaceError(f"文件不存在：{rel}")
    if target.is_dir():
        return {"path": str(target), "directory": list_files(workspace, rel)}
    if target.suffix.lower() not in TEXT_EXTS:
        raise WorkspaceError(f"{target.suffix} 是二进制文件，我不解析它（大小 {target.stat().st_size} 字节）")
    text = _decode(target.read_bytes())
    truncated = len(text) > max_chars
    ws = Path(workspace).expanduser().resolve()
    shown = str(target.relative_to(ws)) if ws == target or ws in target.parents else str(target)
    return {
        "path": str(target),
        "relative": shown,
        "outside": ws != target and ws not in target.parents,
        "chars": len(text),
        "lines": text.count("\n") + 1,
        "text": text[:max_chars] + ("\n…（内容过长已截断）" if truncated else ""),
        "truncated": truncated,
    }


def edit_file(workspace: str | Path, rel: str, old: str, new: str,
              replace_all: bool = False) -> dict:
    target = resolve(workspace, rel)
    if not target.exists():
        raise WorkspaceError(f"文件不存在：{rel}")
    text = _decode(target.read_bytes())
    hits = text.count(old)
    if hits == 0:
        raise WorkspaceError(f"文件里没找到要替换的内容：{old[:30]}")
    if hits > 1 and not replace_all:
        raise WorkspaceError(f"要替换的内容出现了 {hits} 次，请指定更精确的片段，或允许全部替换")
    updated = text.replace(old, new) if replace_all else text.replace(old, new, 1)
    target.write_text(updated, encoding="utf-8", newline="\n")
    return {"path": str(target),
            "relative": str(target.relative_to(Path(workspace).expanduser().resolve())),
            "replaced": hits if replace_all else 1,
            "chars": len(updated)}


def list_files(workspace: str | Path, rel: str = ".", max_items: int = 200) -> list[dict]:
    base = resolve(workspace, rel) if rel not in (".", "") else Path(workspace).expanduser().resolve()
    if not base.exists():
        raise WorkspaceError(f"目录不存在：{rel}")
    ws = Path(workspace).expanduser().resolve()
    items: list[dict] = []
    for entry in sorted(base.iterdir(), key=lambda p: (p.is_file(), p.name.lower())):
        try:
            stat = entry.stat()
        except OSError:
            continue
        items.append({
            "name": entry.name,
            "relative": str(entry.relative_to(ws)),
            "type": "dir" if entry.is_dir() else "file",
            "size": 0 if entry.is_dir() else stat.st_size,
            "modified": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M"),
        })
        if len(items) >= max_items:
            break
    return items


def delete_file(workspace: str | Path, rel: str) -> dict:
    target = resolve(workspace, rel)
    if not target.exists():
        raise WorkspaceError(f"不存在：{rel}")
    if target.is_dir():
        shutil.rmtree(target)
    else:
        target.unlink()
    return {"path": str(target), "deleted": True}


def human_size(num: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if num < 1024 or unit == "GB":
            return f"{num:.0f}{unit}" if unit == "B" else f"{num:.1f}{unit}"
        num /= 1024.0
    return f"{num:.1f}GB"
