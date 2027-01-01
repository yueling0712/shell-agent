"""ShellLM —— 从零实现的小型 Transformer 语言模型（纯 NumPy，手写前向/反向）。

本文件不依赖任何第三方大模型、不调用任何在线推理接口。
所有权重都在本机训练得到，推理也在本机 CPU 上完成。
"""

from __future__ import annotations

import json
import math
import os

import numpy as np

SQRT_2_OVER_PI = math.sqrt(2.0 / math.pi)


# --------------------------------------------------------------------------
# 基础算子
# --------------------------------------------------------------------------
def softmax(x: np.ndarray) -> np.ndarray:
    x = x - x.max(axis=-1, keepdims=True)
    e = np.exp(x)
    return e / e.sum(axis=-1, keepdims=True)


def gelu(x: np.ndarray):
    """tanh 近似的 GELU，返回 (输出, 反向所需缓存)。"""
    inner = SQRT_2_OVER_PI * (x + 0.044715 * x ** 3)
    t = np.tanh(inner)
    out = 0.5 * x * (1.0 + t)
    return out, (x, t)


def gelu_backward(dout: np.ndarray, cache) -> np.ndarray:
    x, t = cache
    dinner = 1.0 - t * t
    dinner *= SQRT_2_OVER_PI * (1.0 + 3 * 0.044715 * x ** 2)
    return dout * (0.5 * (1.0 + t) + 0.5 * x * dinner)


def layernorm(x: np.ndarray, g: np.ndarray, b: np.ndarray, eps: float = 1e-5):
    mu = x.mean(axis=-1, keepdims=True)
    var = x.var(axis=-1, keepdims=True)
    inv = 1.0 / np.sqrt(var + eps)
    xhat = (x - mu) * inv
    out = xhat * g + b
    return out, (xhat, inv, g)


def layernorm_backward(dout: np.ndarray, cache):
    xhat, inv, g = cache
    reduce_axes = tuple(range(dout.ndim - 1))
    dg = (dout * xhat).sum(axis=reduce_axes)
    db = dout.sum(axis=reduce_axes)
    dxhat = dout * g
    dx = inv * (
        dxhat
        - dxhat.mean(axis=-1, keepdims=True)
        - xhat * (dxhat * xhat).mean(axis=-1, keepdims=True)
    )
    return dx, dg, db


def cross_entropy(logits: np.ndarray, targets: np.ndarray, ignore_index: int = -1):
    """logits: (N, V)，targets: (N,)。返回 (loss, dlogits)。"""
    n, v = logits.shape
    shifted = logits - logits.max(axis=-1, keepdims=True)
    log_z = np.log(np.exp(shifted).sum(axis=-1, keepdims=True))
    logp = shifted - log_z

    valid = targets != ignore_index
    safe_targets = np.where(valid, targets, 0)
    picked = logp[np.arange(n), safe_targets]
    denom = max(int(valid.sum()), 1)
    loss = -(picked * valid).sum() / denom

    dlogits = np.exp(logp)
    dlogits[np.arange(n), safe_targets] -= 1.0
    dlogits *= (valid[:, None] / denom)
    return float(loss), dlogits


# --------------------------------------------------------------------------
# 模型
# --------------------------------------------------------------------------
class ShellLM:
    """decoder-only Transformer：pre-LN + 多头自注意力 + GELU FFN + 权重共享。"""

    def __init__(self, vocab_size: int, d_model: int = 96, n_layers: int = 2,
                 n_heads: int = 4, max_seq: int = 64, seed: int = 0):
        if d_model % n_heads:
            raise ValueError("d_model 必须能被 n_heads 整除")
        self.vocab_size = vocab_size
        self.d_model = d_model
        self.n_layers = n_layers
        self.n_heads = n_heads
        self.head_dim = d_model // n_heads
        self.max_seq = max_seq
        self.cfg = dict(vocab_size=vocab_size, d_model=d_model, n_layers=n_layers,
                        n_heads=n_heads, max_seq=max_seq)
        rng = np.random.default_rng(seed)
        self.params: dict[str, np.ndarray] = {}
        p = self.params

        p["tok_emb"] = rng.normal(0, 0.02, (vocab_size, d_model))
        p["pos_emb"] = rng.normal(0, 0.01, (max_seq, d_model))

        def _w(*shape, scale=None):
            fan_in = shape[0]
            std = scale if scale is not None else 1.0 / math.sqrt(fan_in)
            return rng.normal(0, std, shape)

        for i in range(n_layers):
            p[f"l{i}.ln1_g"] = np.ones(d_model)
            p[f"l{i}.ln1_b"] = np.zeros(d_model)
            p[f"l{i}.wqkv"] = _w(d_model, 3 * d_model)
            p[f"l{i}.bqkv"] = np.zeros(3 * d_model)
            p[f"l{i}.wo"] = _w(d_model, d_model)
            p[f"l{i}.bo"] = np.zeros(d_model)
            p[f"l{i}.ln2_g"] = np.ones(d_model)
            p[f"l{i}.ln2_b"] = np.zeros(d_model)
            p[f"l{i}.w1"] = _w(d_model, 4 * d_model)
            p[f"l{i}.b1"] = np.zeros(4 * d_model)
            p[f"l{i}.w2"] = _w(4 * d_model, d_model)
            p[f"l{i}.b2"] = np.zeros(d_model)
        p["lnf_g"] = np.ones(d_model)
        p["lnf_b"] = np.zeros(d_model)

        # 因果掩码
        self._mask = np.triu(np.ones((max_seq, max_seq), dtype=np.float32), k=1) * -1e9

    # ---------------- 前向 ----------------
    def forward(self, idx: np.ndarray, targets: np.ndarray | None = None, cache: bool = True):
        """idx: (B, T) int。返回 (loss 或 None, logits, cache)。"""
        B, T = idx.shape
        if T > self.max_seq:
            raise ValueError(f"序列长度 {T} 超过上限 {self.max_seq}")
        p = self.params
        H, hd = self.n_heads, self.head_dim
        d = self.d_model

        x = p["tok_emb"][idx] + p["pos_emb"][:T][None, :, :]
        blocks = []
        mask = self._mask[:T, :T]

        for i in range(self.n_layers):
            ln1, c_ln1 = layernorm(x, p[f"l{i}.ln1_g"], p[f"l{i}.ln1_b"])
            qkv = ln1 @ p[f"l{i}.wqkv"] + p[f"l{i}.bqkv"]           # (B,T,3d)
            qkv = qkv.reshape(B, T, 3, H, hd).transpose(2, 0, 3, 1, 4)
            q, k, v = qkv[0], qkv[1], qkv[2]                        # (B,H,T,hd)
            scale = 1.0 / math.sqrt(hd)
            scores = (q @ k.transpose(0, 1, 3, 2)) * scale           # (B,H,T,T)
            scores = scores + mask
            att, _ = (softmax(scores), None)
            ctx = att @ v                                            # (B,H,T,hd)
            ctx_flat = ctx.transpose(0, 2, 1, 3).reshape(B, T, d)
            proj = ctx_flat @ p[f"l{i}.wo"] + p[f"l{i}.bo"]
            x = x + proj

            ln2, c_ln2 = layernorm(x, p[f"l{i}.ln2_g"], p[f"l{i}.ln2_b"])
            h1 = ln2 @ p[f"l{i}.w1"] + p[f"l{i}.b1"]
            a1, c_gelu = gelu(h1)
            h2 = a1 @ p[f"l{i}.w2"] + p[f"l{i}.b2"]
            x = x + h2

            if cache:
                blocks.append(dict(c_ln1=c_ln1, c_ln2=c_ln2, c_gelu=c_gelu,
                                   q=q, k=k, v=v, att=att, ctx=ctx_flat,
                                   ln1=ln1, ln2=ln2, a1=a1, scale=scale))

        xf, c_lnf = layernorm(x, p["lnf_g"], p["lnf_b"])
        logits = xf @ p["tok_emb"].T                                  # (B,T,V)

        loss = None
        if targets is not None:
            loss, _ = cross_entropy(logits.reshape(-1, self.vocab_size),
                                   targets.reshape(-1))
        state = dict(idx=idx, blocks=blocks, c_lnf=c_lnf, xf=xf, T=T)
        return loss, logits, state

    # ---------------- 反向 ----------------
    def backward(self, logits: np.ndarray, targets: np.ndarray, state):
        p = self.params
        grads = {k: np.zeros_like(v) for k, v in p.items()}
        B, T = state["idx"].shape
        H, hd, d = self.n_heads, self.head_dim, self.d_model

        _, dlogits = cross_entropy(logits.reshape(-1, self.vocab_size), targets.reshape(-1))
        dlogits = dlogits.reshape(B, T, self.vocab_size)

        grads["tok_emb"] += dlogits.reshape(-1, self.vocab_size).T @ state["xf"].reshape(-1, d)
        dxf = dlogits @ p["tok_emb"]                                    # (B,T,d)

        dx, grads["lnf_g"], grads["lnf_b"] = layernorm_backward(dxf, state["c_lnf"])

        for i in reversed(range(self.n_layers)):
            blk = state["blocks"][i]
            # FFN 分支（残差：x = x_prev + h2）
            grads[f"l{i}.w2"] += blk["a1"].reshape(-1, 4 * d).T @ dx.reshape(-1, d)
            grads[f"l{i}.b2"] += dx.sum(axis=(0, 1))
            da1 = dx @ p[f"l{i}.w2"].T
            dh1 = gelu_backward(da1, blk["c_gelu"])
            grads[f"l{i}.w1"] += blk["ln2"].reshape(-1, d).T @ dh1.reshape(-1, 4 * d)
            grads[f"l{i}.b1"] += dh1.sum(axis=(0, 1))
            dln2 = dh1 @ p[f"l{i}.w1"].T
            dln2x, grads[f"l{i}.ln2_g"], grads[f"l{i}.ln2_b"] = layernorm_backward(dln2, blk["c_ln2"])
            dx = dx + dln2x

            # 注意力分支
            grads[f"l{i}.wo"] += blk["ctx"].reshape(-1, d).T @ dx.reshape(-1, d)
            grads[f"l{i}.bo"] += dx.sum(axis=(0, 1))
            dctx = (dx @ p[f"l{i}.wo"].T).reshape(B, T, H, hd).transpose(0, 2, 1, 3)

            att, v, q, k = blk["att"], blk["v"], blk["q"], blk["k"]
            datt = dctx @ v.transpose(0, 1, 3, 2)
            dv = att.transpose(0, 1, 3, 2) @ dctx
            dscores = att * (datt - (datt * att).sum(axis=-1, keepdims=True))
            dscores *= blk["scale"]

            dq = dscores @ k
            dk = dscores.transpose(0, 1, 3, 2) @ q
            dqkv = np.stack([dq, dk, dv], axis=2)                        # (B,H,3,T,hd)
            dqkv = dqkv.transpose(0, 1, 3, 2, 4).transpose(0, 2, 3, 1, 4)  # (B,T,3,H,hd)
            dqkv = dqkv.reshape(B, T, 3 * d)
            grads[f"l{i}.wqkv"] += blk["ln1"].reshape(-1, d).T @ dqkv.reshape(-1, 3 * d)
            grads[f"l{i}.bqkv"] += dqkv.sum(axis=(0, 1))
            dln1 = dqkv @ p[f"l{i}.wqkv"].T
            dln1x, grads[f"l{i}.ln1_g"], grads[f"l{i}.ln1_b"] = layernorm_backward(dln1, blk["c_ln1"])
            dx = dx + dln1x

        d_emb = dx
        np.add.at(grads["tok_emb"], state["idx"].reshape(-1), d_emb.reshape(-1, d))
        grads["pos_emb"][:T] += d_emb.sum(axis=0)
        return grads

    # ---------------- 推理 ----------------
    def logits_for(self, idx: np.ndarray) -> np.ndarray:
        _, logits, _ = self.forward(idx, None, cache=False)
        return logits

    def generate(self, prompt_ids: list[int], max_new_tokens: int = 48,
                 temperature: float = 0.85, top_k: int = 24,
                 stop_tokens: set[int] | None = None, seed: int | None = None,
                 repetition_penalty: float = 1.15) -> list[int]:
        rng = np.random.default_rng(seed)
        ids = list(prompt_ids)[-self.max_seq:]
        out: list[int] = []
        stop_tokens = stop_tokens or set()
        for _ in range(max_new_tokens):
            window = ids[-self.max_seq:]
            logits = self.logits_for(np.array([window], dtype=np.int64))[0, -1].astype(np.float64)
            for tok in set(window):
                if logits[tok] > 0:
                    logits[tok] /= repetition_penalty
                else:
                    logits[tok] *= repetition_penalty
            if temperature <= 0.01:
                nxt = int(np.argmax(logits))
            else:
                logits = logits / temperature
                k = min(top_k, logits.size)
                kth = np.partition(logits, -k)[-k]
                logits = np.where(logits < kth, -np.inf, logits)
                probs = softmax(logits)
                nxt = int(rng.choice(len(probs), p=probs))
            if nxt in stop_tokens:
                break
            out.append(nxt)
            ids.append(nxt)
        return out

    def num_params(self) -> int:
        return int(sum(v.size for v in self.params.values()))

    # ---------------- 存取 ----------------
    def save(self, path: str, extra: dict | None = None):
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        arrays = {f"param::{k}": v for k, v in self.params.items()}
        arrays["meta::config"] = np.frombuffer(json.dumps(self.cfg).encode("utf-8"), dtype=np.uint8)
        if extra:
            arrays["meta::extra"] = np.frombuffer(json.dumps(extra, ensure_ascii=False).encode("utf-8"), dtype=np.uint8)
        np.savez_compressed(path, **arrays)

    @classmethod
    def load(cls, path: str):
        data = np.load(path, allow_pickle=False)
        cfg = json.loads(bytes(data["meta::config"]).decode("utf-8"))
        model = cls(**cfg)
        for key in data.files:
            if key.startswith("param::"):
                model.params[key[len("param::"):]] = data[key].astype(np.float32)
        return model
