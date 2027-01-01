"""全局配置。"""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "Shell"
APP_CN_NAME = "shell agent"
VERSION = "0.1.1"


def app_root() -> Path:
    """程序所在目录（兼容 PyInstaller 打包后的路径）。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def resource_path(*parts: str) -> Path:
    """读取随程序分发的只读资源（模型、语料）。"""
    base = Path(getattr(sys, "_MEIPASS", app_root()))
    return base.joinpath(*parts)


def default_workspace() -> Path:
    """默认工作目录：用户目录下的 ShellAgent。"""
    home = Path(os.path.expanduser("~"))
    return home / "ShellAgent"


# 模型配置（与 models/ 里的权重保持一致）
MODEL_FILE = "shelllm.npz"
VOCAB_FILE = "vocab.json"
INTENT_FILE = "intent.npz"
KNOWLEDGE_FILE = "dialogues.jsonl"

MAX_CONTEXT_TURNS = 6          # 送进模型的历史轮数
GENERATE_MAX_TOKENS = 60        # 单次生成上限
