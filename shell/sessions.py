"""会话存取：一个会话一个 JSON 文件，默认放在 ~/ShellAgent/sessions/。

设计上刻意保持"纯本地、纯文件"：不上数据库、不发网络请求，
用户随时可以打开 JSON 自己看，删掉一个文件就等于删掉一个会话。
"""

from __future__ import annotations

import json
import os
import re
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_TITLE = "新对话"
TITLE_MAX = 16
MAX_MESSAGES = 400          # 单个会话最多留这么多条，防止文件无限长大


def sessions_root() -> Path:
    """会话目录。测试或便携版可以用 SHELL_HOME 环境变量改。"""
    base = os.environ.get("SHELL_HOME")
    root = Path(base).expanduser() if base else Path.home() / "ShellAgent"
    return root / "sessions"


def auto_title(text: str) -> str:
    """拿第一句用户输入当会话名：去掉多余空白和标点，截到 16 个字。"""
    t = re.sub(r"\s+", " ", (text or "").strip())
    t = t.strip("「」『』“”\"'，,。.！!？?：:；;")
    if not t:
        return DEFAULT_TITLE
    if len(t) > TITLE_MAX:
        t = t[:TITLE_MAX] + "…"
    return t


@dataclass
class Message:
    role: str                 # "user" | "shell"
    text: str
    meta: str = ""            # 灰色小字：工具步骤 / 意图来源
    ts: float = 0.0           # 说话时间，老会话里可能是 0

    def to_dict(self) -> dict:
        d = {"role": self.role, "text": self.text, "ts": self.ts}
        if self.meta:
            d["meta"] = self.meta
        return d

    @classmethod
    def from_dict(cls, raw: dict) -> "Message":
        role = "user" if str(raw.get("role")) == "user" else "shell"
        try:
            ts = float(raw.get("ts") or 0.0)
        except (TypeError, ValueError):
            ts = 0.0
        return cls(role, str(raw.get("text", "")), str(raw.get("meta", "")), ts)


@dataclass
class Session:
    id: str
    title: str = DEFAULT_TITLE
    created: float = field(default_factory=time.time)
    updated: float = field(default_factory=time.time)
    messages: list[Message] = field(default_factory=list)

    # -- 序列化 ---------------------------------------------------------
    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "created": self.created,
            "updated": self.updated,
            "messages": [m.to_dict() for m in self.messages],
        }

    @classmethod
    def from_dict(cls, raw: dict) -> "Session":
        msgs = [Message.from_dict(m) for m in raw.get("messages", []) if isinstance(m, dict)]
        return cls(
            id=str(raw.get("id") or uuid.uuid4().hex[:12]),
            title=str(raw.get("title") or DEFAULT_TITLE),
            created=float(raw.get("created") or time.time()),
            updated=float(raw.get("updated") or time.time()),
            messages=msgs,
        )

    # -- 内容操作 -------------------------------------------------------
    def add(self, role: str, text: str, meta: str = "") -> Message:
        msg = Message(role, text, meta, time.time())
        self.messages.append(msg)
        if len(self.messages) > MAX_MESSAGES:
            self.messages = self.messages[-MAX_MESSAGES:]
        self.updated = time.time()
        if self.title == DEFAULT_TITLE and role == "user":
            self.title = auto_title(text)
        return msg

    def clear(self):
        self.messages.clear()
        self.title = DEFAULT_TITLE
        self.updated = time.time()

    def history_pairs(self) -> list[tuple[str, str]]:
        """给语言模型用的上下文：("用户", 文本) / ("Shell", 文本)。

        「· 」「！ 」开头的是界面提示（切目录、文件跳过之类），不当聊天内容。
        """
        pairs: list[tuple[str, str]] = []
        for m in self.messages:
            if not m.text.strip():
                continue
            if m.text.lstrip().startswith(("· ", "！ ")):
                continue
            pairs.append(("用户" if m.role == "user" else "Shell", m.text))
        return pairs

    def preview(self) -> str:
        """列表里显示的一行摘要。"""
        return f"{self.title}"


class SessionStore:
    def __init__(self, root: str | Path | None = None):
        self.root = Path(root) if root else sessions_root()

    def _path(self, sid: str) -> Path:
        safe = re.sub(r"[^0-9a-zA-Z_\-]", "", sid) or uuid.uuid4().hex[:12]
        return self.root / f"{safe}.json"

    def load_all(self) -> list[Session]:
        if not self.root.exists():
            return []
        out: list[Session] = []
        for path in self.root.glob("*.json"):
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if not isinstance(raw, dict):
                continue
            sess = Session.from_dict(raw)
            if not sess.id:
                sess.id = path.stem
            out.append(sess)
        out.sort(key=lambda s: s.updated, reverse=True)
        return out

    def new(self, title: str = DEFAULT_TITLE) -> Session:
        return Session(id=uuid.uuid4().hex[:12], title=title)

    def save(self, session: Session) -> Path:
        self.root.mkdir(parents=True, exist_ok=True)
        path = self._path(session.id)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(session.to_dict(), ensure_ascii=False, indent=1),
                       encoding="utf-8")
        os.replace(tmp, path)          # 原子替换，写一半断电也不会坏文件
        return path

    def delete(self, session: Session | str) -> bool:
        sid = session.id if isinstance(session, Session) else session
        path = self._path(sid)
        try:
            path.unlink()
            return True
        except OSError:
            return False
