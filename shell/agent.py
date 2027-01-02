"""ShellAgent —— 把自研模型、本地知识库和工具串起来的那一层。

一句话：意图由本地小模型判断，闲聊由本地知识库/规则/语言模型接，
查资料 / 读写文件由内置工具完成，全程不联网也不用任何第三方大模型。
"""

from __future__ import annotations

import re
from pathlib import Path

from .config import (GENERATE_MAX_TOKENS, INTENT_FILE, KNOWLEDGE_FILE,
                     MAX_CONTEXT_TURNS, MODEL_FILE, VERSION, VOCAB_FILE,
                     default_workspace, resource_path)
from . import chat_rules, summarize
from .intent import INTENT_CN, IntentModel
from .knowledge import KnowledgeBase, load_dialogues
from .model import ShellLM
from .tokenizer import CharTokenizer
from .tools import files, web

from .textutil import (FILE_RE, HELP_TEXT, IDENTITY_TEXT, PICK_RE, URL_RE, Reply, Step,
                       _corpus_bigrams, _extract_abs_path, _extract_filename,
                       _polarity_ok, _strip_query)
from .fileops import FileToolsMixin
from .webops import WebToolsMixin


class ShellAgent(FileToolsMixin, WebToolsMixin):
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
    # 加载
    # ------------------------------------------------------------------
    def _load(self):
        md = self.model_dir
        try:
            self.tok = CharTokenizer.load(str(md / VOCAB_FILE))
            self.lm = ShellLM.load(str(md / MODEL_FILE))
        except Exception as exc:  # 模型缺失时降级为知识库模式
            self.last_error = f"语言模型未加载（{exc.__class__.__name__}），已降级为检索模式"
            self.tok, self.lm = None, None
            if self.on_event:
                self.on_event("warn", self.last_error)
        try:
            self.intent = IntentModel.load(md / INTENT_FILE)
        except Exception as exc:
            self.intent = None
            if self.on_event:
                self.on_event("warn", f"意图模型未加载：{exc}")
        try:
            self.kb = KnowledgeBase(load_dialogues(resource_path("data", KNOWLEDGE_FILE)))
        except Exception as exc:
            self.kb = None
            if self.on_event:
                self.on_event("warn", f"知识库未加载：{exc}")

    # ------------------------------------------------------------------
    # 状态
    # ------------------------------------------------------------------
    def stats(self) -> dict:
        return {
            "workspace": str(self.workspace),
            "params": self.lm.num_params() if self.lm else 0,
            "vocab": len(self.tok) if self.tok else 0,
            "kb_items": len(self.kb.items) if self.kb else 0,
            "model_ok": self.lm is not None,
            "intent_ok": self.intent is not None,
            "version": VERSION,
        }

    def reset(self):
        self.history.clear()
        self.clear_permissions()

    def clear_permissions(self):
        """换会话、清空对话时，把上次授权读的目录外文件作废。"""
        self.allowed_files.clear()

    def set_workspace(self, path: str) -> Path:
        self.workspace = files.ensure_workspace(Path(path).expanduser())
        self.clear_permissions()
        return self.workspace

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
