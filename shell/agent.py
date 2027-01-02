"""ShellAgent —— 把自研模型、本地知识库和工具串起来的那一层。

一句话：意图由本地小模型判断，闲聊由知识库/规则/语言模型接，
查资料和读写文件由内置工具完成，全程不调用任何第三方大模型。
"""

from __future__ import annotations

from pathlib import Path

from .config import MAX_CONTEXT_TURNS, default_workspace, resource_path
from .nlu import URL_RE
from .tools import files

from .state import StateMixin
from .routing import RoutingMixin
from .chatops import ChatToolsMixin
from .helpops import HelpToolsMixin
from .fileops import FileToolsMixin
from .fileaccess import FileAccessMixin
from .webops import WebToolsMixin

# 老代码/测试里习惯从 shell.agent 拿这些名字，保留一层转发，别在外层跟着改
from .nlu import (FILE_RE, PICK_RE, _extract_abs_path, _extract_content,  # noqa: F401
                  _extract_filename, _strip_query)
from .prompts import HELP_TEXT, IDENTITY_TEXT, SCAFFOLDS  # noqa: F401
from .intent import IntentModel  # noqa: F401
from .knowledge import KnowledgeBase  # noqa: F401
from .model import ShellLM  # noqa: F401
from .tokenizer import CharTokenizer  # noqa: F401
from .types import Reply, Step  # noqa: F401


class ShellAgent(StateMixin, RoutingMixin, ChatToolsMixin, HelpToolsMixin,
                 FileToolsMixin, FileAccessMixin, WebToolsMixin):

    def __init__(self, workspace: str | Path | None = None,
                 model_dir: str | Path | None = None,
                 search_engine: str = "bing", searx_base: str = "",
                 on_event=None):
        self.workspace = files.ensure_workspace(workspace or default_workspace())
        self.model_dir = Path(model_dir) if model_dir else resource_path("models")
        self.search_engine = search_engine
        self.searx_base = searx_base
        self.on_event = on_event
        self.history: list[tuple[str, str]] = []
        self.last_error = ""
        # 工作目录外、本次对话被用户点头允许读的路径（写改删一律不放开）
        self.allowed_files: set[str] = set()
        self.on_outside_access = None   # Callable[[Path], bool]，由界面/命令行提供
        self.web_auto = True            # 知识库接不住的知识性问题，自动上网查并摘结论
        self._last_results: list[dict] = []   # 「读第 N 条」用

        self.tok: CharTokenizer | None = None
        self.lm: ShellLM | None = None
        self.intent: IntentModel | None = None
        self.kb: KnowledgeBase | None = None
        self._load()

    # ------------------------------------------------------------------
    # 主入口
    # ------------------------------------------------------------------
    def chat(self, text: str) -> Reply:
        text = (text or "").strip()
        if not text:
            return Reply("说点什么吧，我听着。", "empty")

        if text.startswith("/"):
            return self._command(text)

        picked = self._pick_result(text)      # 「读第 1 条」
        if picked is not None:
            return picked

        intent, conf = self._predict(text)
        reply = self._dispatch(intent, text, conf)
        self.history.append(("用户", text))
        self.history.append(("Shell", reply.text))
        self.history = self.history[-MAX_CONTEXT_TURNS * 2:]
        return reply
