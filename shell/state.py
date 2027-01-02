"""加载模型、维护工作目录和会话状态。"""

from __future__ import annotations

from pathlib import Path

from .config import (INTENT_FILE, KNOWLEDGE_FILE, MODEL_FILE, VERSION, VOCAB_FILE,
                     default_workspace, resource_path)
from .intent import IntentModel
from .knowledge import KnowledgeBase, load_dialogues
from .model import ShellLM
from .tokenizer import CharTokenizer
from .tools import files


class StateMixin:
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
