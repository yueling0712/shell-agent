"""本地知识库：把对话语料做成 TF-IDF 检索索引，用来给闲聊兜底找最合适的回答。

完全是本机计算，不含任何外部模型。
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path

import numpy as np

_PUNCT_RE = re.compile(r"[\s，。！？、,.!?；;：:“”\"'（）()\[\]【】<>《》~…—\-]+")


def _grams(text: str) -> list[str]:
    clean = _PUNCT_RE.sub("", text).lower()
    grams = list(clean)
    grams += [clean[i:i + 2] for i in range(len(clean) - 1)]
    return grams


class KnowledgeBase:
    def __init__(self, items: list[dict]):
        self.items = [it for it in items if it.get("q") and it.get("a")]
        self.vocab: dict[str, int] = {}
        self.idf: np.ndarray | None = None
        self.matrix: np.ndarray | None = None
        self.bigrams: list[set[str]] = []
        if self.items:
            self._build()

    def _build(self):
        docs = [_grams(it["q"]) for it in self.items]
        self.bigrams = [{g for g in _grams(it["q"]) if len(g) == 2} for it in self.items]
        df: dict[str, int] = {}
        for doc in docs:
            for term in set(doc):
                df[term] = df.get(term, 0) + 1
        self.vocab = {term: i for i, term in enumerate(sorted(df))}
        n = len(docs)
        self.idf = np.array([math.log((n + 1) / (df[t] + 1)) + 1.0 for t in self.vocab])
        mat = np.zeros((n, len(self.vocab)), dtype=np.float32)
        for row, doc in enumerate(docs):
            for term in doc:
                mat[row, self.vocab[term]] += 1.0
        mat *= self.idf
        norms = np.linalg.norm(mat, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        self.matrix = mat / norms

    def _vectorize(self, text: str) -> np.ndarray:
        vec = np.zeros(len(self.vocab), dtype=np.float32)
        for term in _grams(text):
            idx = self.vocab.get(term)
            if idx is not None:
                vec[idx] += 1.0
        vec *= self.idf
        norm = np.linalg.norm(vec)
        return vec / norm if norm else vec

    def search(self, query: str, top_k: int = 3) -> list[tuple[float, dict]]:
        """混合打分：TF-IDF 余弦 0.7 + 查询二元组被覆盖比例 0.3。

        句尾三个字对不上的候选会被降权，避免「我最近很迷茫」被「我最近很怀旧」接走。
        """
        if self.matrix is None or not self.vocab:
            return []
        vec = self._vectorize(query)
        if not vec.any():
            return []
        cos = self.matrix @ vec
        q_grams = {g for g in _grams(query) if len(g) == 2}
        tail = re.sub(r"[？?。！!，,\s]+$", "", query.strip())[-3:]
        scores = []
        for i, item in enumerate(self.items):
            cover = 0.0
            if q_grams and self.bigrams:
                cover = len(q_grams & self.bigrams[i]) / len(q_grams)
            score = 0.7 * float(cos[i]) + 0.3 * cover
            if len(tail) >= 2 and tail not in item["q"] and item["q"] not in query:
                score *= 0.35
            scores.append(score)
        order = np.argsort(-np.array(scores))[:top_k]
        return [(float(scores[i]), self.items[i]) for i in order if scores[i] > 0]

    def best(self, query: str) -> tuple[float, dict] | tuple[float, None]:
        hits = self.search(query, top_k=1)
        if hits:
            return hits[0]
        return 0.0, None


def load_dialogues(path: str | Path) -> list[dict]:
    items = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                items.append(json.loads(line))
    return items
