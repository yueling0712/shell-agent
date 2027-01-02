"""文本侧的小工具：正则、句子抽取，以及把一句话拆成参数。"""

from __future__ import annotations

import json
import re

from .config import KNOWLEDGE_FILE, resource_path


FILE_EXT = r"(?:txt|md|markdown|py|json|jsonl|csv|log|html|htm|css|js|bat|cmd|ps1|yml|yaml|ini|toml|xml|java|c|cpp|h|go|rs|sh)"
URL_RE = re.compile(r"https?://[^\s，。、；！？）)】\]\"']+", re.I)
FILE_RE = re.compile(r"([\w\u4e00-\u9fff][\w\u4e00-\u9fff\-./\\]*\." + FILE_EXT + r")\b", re.I)
ABS_FILE_RE = re.compile(r"(?:[A-Za-z]:[\\/]|/)[^\n\r\"“”「」']*?\." + FILE_EXT + r"\b", re.I)
QUOTE_RE = re.compile(r"[「『“\"'](.+?)[」』”\"']", re.S)
AFTER_RE = re.compile(r"(?:内容是|内容为|内容|写下|写上|写|记录|保存)[:：是为]?\s*(.+)", re.S)
EDIT_RE = re.compile(r"(?:把|将)(.+?)(?:改成|改为|替换成|替换为|换成|修改成|修改为)(.+)", re.S)
PICK_RE = re.compile(r"^(?:读一下|读|看看|看|打开|展开)\s*(?:第)?\s*(\d+)\s*(?:条|个|篇)?$")

_STRIP_LEAD = ["请帮我", "帮我", "麻烦你", "麻烦", "可以帮我", "能不能帮我", "能不能", "你可以",
               "请", "你帮我", "现在", "稍微"]
_STRIP_VERB = ["查一下", "查一查", "查查", "查询", "搜索一下", "搜一下", "搜一搜", "搜索", "搜",
               "百度一下", "百度", "谷歌一下", "联网查", "联网搜索", "网上搜", "找一下", "找找", "找",
               "看一下", "看看", "了解一下", "告诉我", "查", "搜下"]
_STRIP_TAIL = ["可以吗", "好吗", "吧", "呢", "啊", "呀", "吗", "一下", "。"]

_POS_RE = re.compile(r"不错|开心|高兴|心情好|挺好|顺利|放松|舒服|考好了|赢了")
_NEG_RE = re.compile(r"不好|难过|烦|累|焦虑|难受|孤独|失望|压力|emo|丧|哭|失败")


def _polarity_ok(query: str, candidate: str) -> bool:
    """「心情不错」不能被「心情不好」的标准答案接走。"""
    qp, qn = bool(_POS_RE.search(query)), bool(_NEG_RE.search(query))
    cp, cn = bool(_POS_RE.search(candidate)), bool(_NEG_RE.search(candidate))
    return not ((qp and cn) or (qn and cp))


_CORPUS_BIGRAMS: set[str] = set()


def _corpus_bigrams() -> set[str]:
    """训练语料里出现过的相邻两字集合，用来判断模型输出是不是硬凑的。"""
    if _CORPUS_BIGRAMS:
        return _CORPUS_BIGRAMS
    texts: list[str] = []
    try:
        path = resource_path("data", KNOWLEDGE_FILE)
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    item = json.loads(line)
                except json.JSONDecodeError:
                    continue
                texts.append(item.get("q", ""))
                texts.append(item.get("a", ""))
    except OSError:
        pass
    try:
        gen = resource_path("data", "general.txt")
        if gen.exists():
            texts.append(gen.read_text(encoding="utf-8"))
    except OSError:
        pass
    for t in texts:
        for i in range(len(t) - 1):
            _CORPUS_BIGRAMS.add(t[i:i + 2])
    return _CORPUS_BIGRAMS


def _strip_query(text: str) -> str:
    q = text.strip()
    for _ in range(3):
        changed = False
        for pat in _STRIP_LEAD:
            if q.startswith(pat):
                q = q[len(pat):].strip(" ，,：:")
                changed = True
        for pat in _STRIP_VERB:
            if q.startswith(pat):
                q = q[len(pat):].strip(" ，,：:下的")
                changed = True
        if not changed:
            break
    for pat in _STRIP_TAIL:
        if q.endswith(pat) and len(q) > len(pat):
            q = q[:-len(pat)]
    return q.strip(" ，,。:：")


def _extract_abs_path(text: str) -> str:
    """从一句话里捞出绝对路径（C:\\a\\b.md 或 /home/me/a.md）。"""
    found = ABS_FILE_RE.findall(text or "")
    if not found:
        return ""
    return max(found, key=len).strip().strip('"').strip("'")


def _extract_filename(text: str) -> str:
    quoted = QUOTE_RE.findall(text)
    for cand in quoted:
        if re.search(r"\." + FILE_EXT + r"$", cand.strip(), re.I):
            return cand.strip()
    names = FILE_RE.findall(text)
    if names:
        name = max(names, key=len)
        name = name.split("里的")[0]
        return name.strip()
    return ""


def _extract_content(text: str) -> str:
    spans = QUOTE_RE.findall(text)
    for s in spans:
        if len(s) > 0 and not re.search(r"\." + FILE_EXT + r"$", s.strip(), re.I):
            return s
    m = AFTER_RE.search(text)
    if m:
        content = m.group(1).strip()
        content = re.sub(r"^(叫|为|是)\s*", "", content)
        content = re.sub(r"^[\w\-./]+\.(" + FILE_EXT + r")", "", content, flags=re.I).strip(" ，,：:")
        if content:
            return content
    return ""
