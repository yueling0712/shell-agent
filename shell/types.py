"""Step / Reply 两个小结构，工具层和界面层都用它。"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Step:
    tool: str
    args: dict
    ok: bool
    detail: str
    elapsed: float = 0.0


@dataclass
class Reply:
    text: str
    intent: str = "chat"
    source: str = "rule"          # kb / lm / tool / rule
    steps: list[Step] = field(default_factory=list)
    confidence: float = 0.0
