"""字符级分词器：把中文按字、英文/数字按词切分，词表由语料统计得到。"""

from __future__ import annotations

import json
import re
from collections import Counter

_UNK = "<unk>"
_TOKEN_RE = re.compile(r"[\u4e00-\u9fff]|[A-Za-z]+|[0-9]+|\s+|[^\s]")


def split_tokens(text: str) -> list[str]:
    return _TOKEN_RE.findall(text)


class CharTokenizer:
    def __init__(self, vocab: list[str]):
        self.vocab = vocab
        self.stoi = {t: i for i, t in enumerate(vocab)}
        self.itos = list(vocab)
        self.unk_id = self.stoi[_UNK]
        self.newline_id = self.stoi.get("\n", self.unk_id)

    # -------------------- 构建 --------------------
    @classmethod
    def build(cls, texts: list[str], max_vocab: int = 1400) -> "CharTokenizer":
        counter: Counter[str] = Counter()
        for t in texts:
            counter.update(split_tokens(t))
        keep = [tok for tok, _ in counter.most_common(max_vocab - 1) if tok.strip()]
        vocab = [_UNK] + keep
        return cls(vocab)

    # -------------------- 编解码 --------------------
    def encode(self, text: str) -> list[int]:
        return [self.stoi.get(t, self.unk_id) for t in split_tokens(text)]

    def decode(self, ids: list[int]) -> str:
        parts = []
        for i in ids:
            if 0 <= i < len(self.itos):
                parts.append(self.itos[i])
        return "".join(parts)

    def __len__(self) -> int:
        return len(self.vocab)

    # -------------------- 存取 --------------------
    def save(self, path: str):
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"vocab": self.vocab}, f, ensure_ascii=False)

    @classmethod
    def load(cls, path: str) -> "CharTokenizer":
        with open(path, encoding="utf-8") as f:
            return cls(json.load(f)["vocab"])

    @property
    def stop_ids(self) -> set[int]:
        """生成时的停止符号（换行、以及“用户：”前的分界）。"""
        stop = set()
        for tok in ("\n",):
            if tok in self.stoi:
                stop.add(self.stoi[tok])
        return stop
