"""训练脚本：一句话在本机把 ShellLM 和意图分类器从零训出来。

用法：
    python -m shell.train --steps 2000 --batch 24
产物：
    models/shelllm.npz   语言模型权重
    models/vocab.json    词表
    models/intent.npz    意图分类器
"""

from __future__ import annotations

import argparse
import json
import math
import time
from pathlib import Path

import numpy as np

from .config import INTENT_FILE, MODEL_FILE, VOCAB_FILE
from .intent import IntentModel, load_training_data
from .model import ShellLM
from .tokenizer import CharTokenizer

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
MODELS_DIR = Path(__file__).resolve().parent.parent / "models"


def read_dialogues(path: Path) -> list[dict]:
    items = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                items.append(json.loads(line))
    return items


def build_corpus(dialogues: list[dict], general_path: Path) -> list[str]:
    """把对话语料和通用文本拼成训练文本。"""
    chunks: list[str] = []
    for d in dialogues:
        q, a = d.get("q", "").strip(), d.get("a", "").strip()
        if q and a:
            chunks.append(f"用户：{q}\nShell：{a}\n")
    if general_path.exists():
        text = general_path.read_text(encoding="utf-8")
        paragraphs = [p.strip() for p in text.split("\n") if p.strip()]
        chunks.extend(p + "\n" for p in paragraphs)
    return chunks


def make_batches(ids: np.ndarray, batch_size: int, seq_len: int, rng: np.random.Generator):
    span = seq_len + 1
    max_start = len(ids) - span
    if max_start <= 1:
        raise ValueError("语料太短")
    starts = rng.integers(0, max_start, size=batch_size)
    x = np.stack([ids[s:s + seq_len] for s in starts])
    y = np.stack([ids[s + 1:s + span] for s in starts])
    return x.astype(np.int64), y.astype(np.int64)


def lr_at(step: int, total: int, base_lr: float, warmup: int = 60) -> float:
    if step < warmup:
        return base_lr * (step + 1) / warmup
    progress = (step - warmup) / max(1, total - warmup)
    return base_lr * (0.08 + 0.92 * 0.5 * (1 + math.cos(math.pi * progress)))


def train_lm(ids: np.ndarray, vocab_size: int, args, log=print) -> ShellLM:
    model = ShellLM(vocab_size=vocab_size, d_model=args.d_model, n_layers=args.layers,
                    n_heads=args.heads, max_seq=args.ctx, seed=args.seed)
    log(f"[ShellLM] 参数 {model.num_params():,} 个，上下文 {args.ctx} tokens")
    m = {k: np.zeros_like(v) for k, v in model.params.items()}
    v = {k: np.zeros_like(v) for k, v in model.params.items()}
    beta1, beta2, eps = 0.9, 0.999, 1e-8
    rng = np.random.default_rng(args.seed)
    t0 = time.time()
    smooth = None

    for step in range(1, args.steps + 1):
        x, y = make_batches(ids, args.batch, args.ctx, rng)
        loss, logits, state = model.forward(x, y)
        grads = model.backward(logits, y, state)

        norm = math.sqrt(sum(float((g.astype(np.float64) ** 2).sum()) for g in grads.values()))
        scale = args.clip / (norm + 1e-6) if norm > args.clip else 1.0
        lr = lr_at(step, args.steps, args.lr)

        for k, g in grads.items():
            g = g * scale
            m[k] = beta1 * m[k] + (1 - beta1) * g
            v[k] = beta2 * v[k] + (1 - beta2) * g ** 2
            mhat = m[k] / (1 - beta1 ** step)
            vhat = v[k] / (1 - beta2 ** step)
            model.params[k] -= (lr * mhat / (np.sqrt(vhat) + eps)).astype(model.params[k].dtype)

        smooth = loss if smooth is None else 0.95 * smooth + 0.05 * loss
        if step % 25 == 0 or step == 1:
            per_sec = step / (time.time() - t0)
            log(f"  step {step:5d}/{args.steps}  loss={loss:.4f}  avg={smooth:.4f}  "
                f"lr={lr:.2e}  {per_sec:.1f} it/s")
    log(f"[ShellLM] 训练完成，用时 {time.time() - t0:.0f}s，最终 loss={smooth:.4f}")
    return model


def main(argv: list[str] | None = None):
    ap = argparse.ArgumentParser(description="训练 shell 的自研模型")
    ap.add_argument("--steps", type=int, default=2000)
    ap.add_argument("--batch", type=int, default=24)
    ap.add_argument("--ctx", type=int, default=96)
    ap.add_argument("--d-model", type=int, default=96)
    ap.add_argument("--layers", type=int, default=2)
    ap.add_argument("--heads", type=int, default=4)
    ap.add_argument("--lr", type=float, default=3e-3)
    ap.add_argument("--clip", type=float, default=1.0)
    ap.add_argument("--vocab", type=int, default=1400)
    ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--intent-epochs", type=int, default=600)
    ap.add_argument("--data-dir", type=str, default=str(DATA_DIR))
    ap.add_argument("--out-dir", type=str, default=str(MODELS_DIR))
    args = ap.parse_args(argv)

    data_dir = Path(args.data_dir)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    dialogues = read_dialogues(data_dir / "dialogues.jsonl")
    chunks = build_corpus(dialogues, data_dir / "general.txt")
    corpus = "".join(chunks)
    print(f"[data] 对话 {len(dialogues)} 条，语料 {len(corpus)} 字符")

    tok = CharTokenizer.build([corpus], max_vocab=args.vocab)
    ids = np.array(tok.encode(corpus), dtype=np.int64)
    print(f"[data] 词表 {len(tok)}，token 数 {len(ids)}")
    tok.save(str(out_dir / VOCAB_FILE))

    model = train_lm(ids, len(tok), args)
    model.save(str(out_dir / MODEL_FILE), extra={"corpus_chars": len(corpus),
                                                 "tokenizer": "char", "version": "0.1.0"})

    texts, labels = load_training_data(data_dir / "intent_train.jsonl")
    print(f"[intent] 样本 {len(texts)} 条，类别 {len(set(labels))} 个")
    clf = IntentModel().fit(texts, labels, epochs=args.intent_epochs, verbose=True)
    acc = sum(clf.predict(t)[0] == l for t, l in zip(texts, labels)) / len(texts)
    print(f"[intent] 训练集准确率 {acc:.1%}")
    clf.save(out_dir / INTENT_FILE)

    print("[done] 模型已保存到", out_dir)


if __name__ == "__main__":
    main()
