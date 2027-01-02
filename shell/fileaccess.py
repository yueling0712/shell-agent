"""目录外文件的「读」授权，以及界面把文件拖进来时的入口。"""

from __future__ import annotations

import time
from pathlib import Path

from .tools import files
from .types import Reply, Step


class FileAccessMixin:
    def _outside_allowed(self, rel: str) -> Path | None:
        """路径在工作目录外：问一句，同意就记进本次对话的白名单。"""
        target = files.outside_of(self.workspace, rel)
        if target is None:
            return None
        if str(target) in self.allowed_files:
            return target
        allowed = False
        if callable(self.on_outside_access):
            try:
                allowed = bool(self.on_outside_access(target))
            except Exception:      # 界面侧出问题就当没允许
                allowed = False
        if not allowed:
            return None
        self.allowed_files.add(str(target))
        return target

    def _read_path(self, rel: str) -> dict:
        """读文件。目录外的先问一次，同意后本次对话内不再重复问。"""
        target = files.outside_of(self.workspace, rel)
        if target is not None and str(target) not in self.allowed_files:
            if self._outside_allowed(rel) is None:
                raise files.WorkspaceError(
                    f"「{target}」在工作目录外面，需要你允许一次才能读；"
                    f"不同意的话可以把工作目录切到它所在的位置。")
        return files.read_file(self.workspace, rel, allowed=self.allowed_files)

    def open_file(self, path: str) -> Reply:
        """给界面用：拖进来的文件直接读（目录外会先弹一次允许）。"""
        t0 = time.time()
        try:
            info = self._read_path(path)
        except files.WorkspaceError as exc:
            return Reply(str(exc), "file_read")
        except OSError as exc:
            return Reply(f"读不了这个文件：{exc}", "file_read")
        step = Step("file_read", {"path": info["relative"]}, True,
                    f"{info['chars']} 字", time.time() - t0)
        where = "（工作目录外 · 本次对话已授权）\n" if info.get("outside") else ""
        return Reply(f"{where}「{info['relative']}」共 {info['lines']} 行 / {info['chars']} 字：\n\n"
                     f"{info['text']}", "file_read", "tool", steps=[step])
