"""闲聊那部分的实现：知识库 → 规则 → 自研模型 → 上网查 → 老实说不会。"""

from __future__ import annotations

import re

from . import chat_rules, summarize
from .config import GENERATE_MAX_TOKENS, MAX_CONTEXT_TURNS
from .nlu import _corpus_bigrams, _polarity_ok
from .types import Reply


class ChatToolsMixin:
    # ------------------------------------------------------------------
    # 闲聊
    # ------------------------------------------------------------------
    def _do_chat(self, text: str, conf: float) -> Reply:
        kb_score, item = 0.0, None
        if self.kb:
            for score, cand in self.kb.search(text, top_k=4):
                if _polarity_ok(text, cand["q"]):
                    kb_score, item = score, cand
                    break

        # 1) 知识库里几乎一模一样的问法，直接用存好的回答
        if item is not None and kb_score >= 0.72:
            return Reply(item["a"], "chat", "kb", confidence=conf)

        # 2) 模型接不住的说法，先用关键词规则给一句贴题的话
        ruled = chat_rules.reply(text)
        if ruled:
            return Reply(ruled, "chat", "rule", confidence=conf)

        # 3) 自研模型生成（问法和语料足够像时才让它接，只取第一句并过质量闸门）
        generated = self._generate(text) if kb_score >= 0.45 else ""
        if generated:
            return Reply(generated, "chat", "lm", confidence=conf)

        # 4) 相似度还行的知识库条目，加一句缓冲
        if item is not None and kb_score >= 0.52:
            return Reply(item["a"], "chat", "kb", confidence=conf)

        # 5) 知识性问题本地接不住：自动上网查，摘几句结论（不甩链接）
        if self.web_auto and summarize.looks_like_question(text):
            from_web = self._answer_from_web(text)
            if from_web is not None:
                return from_web

        # 6) 什么都没接住，老实说，并给出可执行的下一步
        generic = [
            "这句话我还没学会怎么接。你可以说得更具体一点，或者让我联网查点东西（「帮我查一下…」）。",
            "我词库小，接不住这句。换个说法，或者直接告诉我要做什么。",
            "没听懂。你可以问我「你能干什么」，看看我擅长的范围。",
        ]
        return Reply(generic[len(text) % len(generic)], "chat", "rule", confidence=conf)

    def _generate(self, text: str) -> str:
        if not (self.lm and self.tok):
            return ""
        ctx = self.lm.max_seq
        prompt = ""
        for role, said in self.history[-MAX_CONTEXT_TURNS * 2:]:
            prompt += f"{role}：{said}\n"
        prompt += f"用户：{text}\nShell："
        ids = self.tok.encode(prompt)[-ctx:]
        if not ids:
            return ""
        out = self.lm.generate(ids, max_new_tokens=GENERATE_MAX_TOKENS, temperature=0.65,
                               top_k=12, stop_tokens=self.tok.stop_ids, seed=None,
                               repetition_penalty=1.2)
        said = self.tok.decode(out).strip()
        said = re.split(r"\n|用户|Shell|：|:", said)[0].strip()
        # 只保留第一句：小模型后面的句子容易跑偏
        m = re.match(r"[^。！？!?]{0,60}[。！？!?]", said)
        if m:
            said = m.group(0)
        if not self._plausible(said, text):
            return ""
        if said[-1] not in "。！？!?…~）)":
            said += "。"
        return said

    @staticmethod
    def _plausible(said: str, prompt: str) -> bool:
        """小模型容易冒出残句和重复字，这里做几道最基本的体检。"""
        if len(said) < 6 or len(said) > 40:
            return False
        if "<unk>" in said or "unk" in said:
            return False
        # 语料里常见的工具型片段，闲聊时不合适
        if re.search(r"工作目录|文件名|替换|参数|编译|报错行|shell 的|命令", said):
            return False
        if said in prompt or (prompt in said and len(said) <= len(prompt) + 1):
            return False
        for i in range(len(said) - 2):
            if said[i] == said[i + 1] == said[i + 2]:
                return False
        # 至少有个逗号，说明是一句完整的话，而不是半截残句
        if "，" not in said and "、" not in said:
            return False
        # 语料里没出现过的相邻两字，说明是硬凑出来的，不要拿给用户看
        grams = [said[i:i + 2] for i in range(len(said) - 1)]
        grams = [g for g in grams if not re.match(r"^[，。！？、,.!?「」]", g[0])]
        corpus = _corpus_bigrams()
        if grams and corpus:
            hit = sum(1 for g in grams if g in corpus) / len(grams)
            if hit < 0.8:
                return False
        return True
