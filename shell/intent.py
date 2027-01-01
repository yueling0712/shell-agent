"""ShellIntent —— 从零训练的小型意图分类器（特征哈希 + 两层感知机）。

用途：判断用户这句话想干什么（闲聊 / 查资料 / 读文件 / 写文件 …）。
同样不使用任何外部模型或服务。
"""

from __future__ import annotations

import json
import re
import zlib
from pathlib import Path

import numpy as np

FEATURE_DIM = 512
HIDDEN_DIM = 64

INTENTS = [
    "chat",
    "identity",
    "help",
    "web_search",
    "web_fetch",
    "file_write",
    "file_read",
    "file_edit",
    "file_list",
]
INTENT_CN = {
    "chat": "闲聊",
    "identity": "问我的来历",
    "help": "使用帮助",
    "web_search": "联网查资料",
    "web_fetch": "读取网页",
    "file_write": "新建/写入文件",
    "file_read": "读取文件",
    "file_edit": "修改文件",
    "file_list": "查看文件列表",
}

_PUNCT_RE = re.compile(r"[\s，。！？、,.!?；;：:“”\"'（）()\[\]【】<>《》~…—\-]+")


def normalize(text: str) -> str:
    return _PUNCT_RE.sub("", text).lower()


def featurize(text: str) -> np.ndarray:
    """字符 1-gram + 2-gram 的哈希特征，L2 归一化。"""
    feats = np.zeros(FEATURE_DIM, dtype=np.float32)
    clean = normalize(text)
    if not clean:
        return feats
    for ch in clean:
        feats[zlib.crc32(ch.encode("utf-8")) % FEATURE_DIM] += 1.0
    for i in range(len(clean) - 1):
        gram = clean[i:i + 2]
        feats[zlib.crc32(gram.encode("utf-8")) % FEATURE_DIM] += 1.4
    norm = np.linalg.norm(feats)
    if norm > 0:
        feats /= norm
    return feats


class IntentModel:
    def __init__(self, feat_dim: int = FEATURE_DIM, hidden: int = HIDDEN_DIM,
                 n_classes: int = len(INTENTS), seed: int = 7):
        rng = np.random.default_rng(seed)
        self.classes = list(INTENTS)
        self.params = {
            "w1": rng.normal(0, 1.0 / np.sqrt(feat_dim), (feat_dim, hidden)).astype(np.float32),
            "b1": np.zeros(hidden, dtype=np.float32),
            "w2": rng.normal(0, 1.0 / np.sqrt(hidden), (hidden, n_classes)).astype(np.float32),
            "b2": np.zeros(n_classes, dtype=np.float32),
        }

    # -------------------- 前向 / 反向 --------------------
    def _forward(self, x: np.ndarray):
        p = self.params
        h_pre = x @ p["w1"] + p["b1"]
        h = np.maximum(h_pre, 0)
        logits = h @ p["w2"] + p["b2"]
        return h_pre, h, logits

    def predict_proba(self, text: str) -> np.ndarray:
        _, _, logits = self._forward(featurize(text)[None, :])
        z = logits - logits.max(axis=1, keepdims=True)
        e = np.exp(z)
        return (e / e.sum(axis=1, keepdims=True))[0]

    def predict(self, text: str) -> tuple[str, float]:
        proba = self.predict_proba(text)
        i = int(proba.argmax())
        return self.classes[i], float(proba[i])

    # -------------------- 训练 --------------------
    def fit(self, texts: list[str], labels: list[str], epochs: int = 600,
            lr: float = 0.02, batch_size: int = 32, verbose: bool = False):
        x = np.stack([featurize(t) for t in texts])
        idx_of = {c: i for i, c in enumerate(self.classes)}
        y = np.array([idx_of[l] for l in labels])
        p = self.params
        m = {k: np.zeros_like(v) for k, v in p.items()}
        v = {k: np.zeros_like(vv) for k, vv in p.items()}
        b1, b2, eps = 0.9, 0.999, 1e-8
        rng = np.random.default_rng(0)
        step = 0

        for ep in range(epochs):
            order = rng.permutation(len(x))
            total = 0.0
            for start in range(0, len(x), batch_size):
                batch = order[start:start + batch_size]
                xb, yb = x[batch], y[batch]
                h_pre, h, logits = self._forward(xb)
                z = logits - logits.max(axis=1, keepdims=True)
                proba = np.exp(z) / np.exp(z).sum(axis=1, keepdims=True)
                n = len(batch)
                loss = -np.log(proba[np.arange(n), yb] + 1e-9).mean()
                total += loss * n

                dlogits = proba.copy()
                dlogits[np.arange(n), yb] -= 1
                dlogits /= n
                grads = {
                    "w2": h.T @ dlogits,
                    "b2": dlogits.sum(axis=0),
                }
                dh = dlogits @ p["w2"].T
                dh_pre = dh * (h_pre > 0)
                grads["w1"] = xb.T @ dh_pre
                grads["b1"] = dh_pre.sum(axis=0)

                step += 1
                for k in p:
                    m[k] = b1 * m[k] + (1 - b1) * grads[k]
                    v[k] = b2 * v[k] + (1 - b2) * grads[k] ** 2
                    mhat = m[k] / (1 - b1 ** step)
                    vhat = v[k] / (1 - b2 ** step)
                    p[k] -= lr * mhat / (np.sqrt(vhat) + eps)
            if verbose and (ep % 100 == 0 or ep == epochs - 1):
                print(f"  intent epoch {ep:4d}  loss={total / len(x):.4f}")
        return self

    def save(self, path: str | Path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(
            path,
            **{f"p::{k}": v for k, v in self.params.items()},
            classes=np.array(self.classes),
        )

    @classmethod
    def load(cls, path: str | Path) -> "IntentModel":
        data = np.load(path, allow_pickle=False)
        classes = [str(c) for c in data["classes"]]
        model = cls(n_classes=len(classes))
        model.classes = classes
        for key in data.files:
            if key.startswith("p::"):
                model.params[key[3:]] = data[key]
        return model


def load_training_data(path: str | Path) -> tuple[list[str], list[str]]:
    texts, labels = [], []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            obj = json.loads(line)
            if obj.get("text") and obj.get("intent"):
                texts.append(obj["text"])
                labels.append(obj["intent"])
    return texts, labels
