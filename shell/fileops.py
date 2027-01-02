"""文件类工具的实现（建/读/改/列），作为 ShellAgent 的一个 mixin。"""

from __future__ import annotations

import re
import time
from pathlib import Path

from .nlu import EDIT_RE, _extract_abs_path, _extract_content, _extract_filename
from .prompts import SCAFFOLDS
from .tools import files
from .types import Reply, Step


class FileToolsMixin:
    def _do_write(self, text: str, conf: float) -> Reply:
        name = _extract_abs_path(text) or _extract_filename(text) or "note.txt"
        content = _extract_content(text)
        if not content:
            ext = Path(name).suffix.lower().lstrip(".")
            content = SCAFFOLDS.get(ext, "")
            if not content:
                return Reply(f"文件可以建，但你还得告诉我写什么。比如：\n"
                             f"新建 {name}，内容是「…」", "file_write")
        append = bool(re.search(r"(追加|接着写|在后面加)", text))
        t0 = time.time()
        try:
            info = files.write_file(self.workspace, name, content, append=append)
        except files.WorkspaceError as exc:
            return Reply(f"{exc}\n写文件只能在当前工作目录里；跨目录只有「读」能借授权。",
                         "file_write")
        step = Step("file_write", {"path": info["relative"], "append": append}, True,
                    f"{info['bytes']} 字节", time.time() - t0)
        verb = "追加写入了" if append else ("覆盖写入了" if not info["created"] else "建好了")
        return Reply(f"文件{verb}：{info['relative']}\n"
                     f"路径：{info['path']}\n"
                     f"现在 {info['lines']} 行 / {info['bytes']} 字节。", "file_write",
                     "tool", steps=[step])

    def _do_read(self, text: str, conf: float) -> Reply:
        name = _extract_abs_path(text) or _extract_filename(text)
        if not name:
            listing = files.list_files(self.workspace)
            if not listing:
                return Reply("工作目录是空的。要我先写一个文件吗？", "file_read")
            names = "、".join(i["relative"] for i in listing[:8])
            return Reply(f"你想读哪个文件？工作目录里有：{names}", "file_read")
        t0 = time.time()
        try:
            info = self._read_path(name)
        except files.WorkspaceError as exc:
            return Reply(str(exc), "file_read")
        step = Step("file_read", {"path": info["relative"]}, True,
                    f"{info['chars']} 字", time.time() - t0)
        where = "（工作目录外 · 本次对话已授权）\n" if info.get("outside") else ""
        return Reply(f"{where}「{info['relative']}」共 {info['lines']} 行 / {info['chars']} 字：\n\n"
                     f"{info['text']}", "file_read", "tool", steps=[step])

    def _do_edit(self, text: str, conf: float) -> Reply:
        name = _extract_abs_path(text) or _extract_filename(text)
        m = EDIT_RE.search(text)
        if not name:
            return Reply("改哪个文件？把文件名带上，比如：把 笔记.md 里的 明天 改成 今天。", "file_edit")
        if not m:
            return Reply("要替换的两段内容我没听清。可以这样说：把 笔记.md 里的「明天」改成「今天」。",
                         "file_edit")
        old, new = m.group(1).strip(" 「」『』“”\"'"), m.group(2).strip(" 「」『』“”\"'")
        if name in old:
            old = old.replace(name, "").strip(" ，,里中的")
        t0 = time.time()
        try:
            info = files.edit_file(self.workspace, name, old, new,
                                  replace_all=bool(re.search(r"(全部|所有|都)", text)))
        except files.WorkspaceError as exc:
            return Reply(f"{exc}\n改文件也只能在当前工作目录里。", "file_edit")
        step = Step("file_edit", {"path": name, "old": old, "new": new}, True,
                    f"替换 {info['replaced']} 处", time.time() - t0)
        return Reply(f"改好了：{info['relative']} 里替换了 {info['replaced']} 处。\n"
                     f"「{old}」→「{new}」", "file_edit", "tool", steps=[step])

    def _do_list(self, text: str, conf: float) -> Reply:
        t0 = time.time()
        items = files.list_files(self.workspace)
        step = Step("file_list", {"path": "."}, True, f"{len(items)} 项", time.time() - t0)
        if not items:
            return Reply(f"工作目录 {self.workspace} 还是空的。", "file_list", "tool", steps=[step])
        lines = [f"工作目录：{self.workspace}", ""]
        for it in items[:40]:
            icon = "DIR " if it["type"] == "dir" else "    "
            size = "" if it["type"] == "dir" else f"  {files.human_size(it['size'])}"
            lines.append(f"{icon}{it['relative']}{size}  ({it['modified']})")
        lines.append("")
        lines.append("想看哪个文件，跟我说「读一下 xxx」就行。")
        return Reply("\n".join(lines), "file_list", "tool", steps=[step])
