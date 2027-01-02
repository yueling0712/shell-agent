"""把网页正文摘成人话：纯统计的办法，不靠任何大模型。

做法很朴素但够用——按句子切，挑跟问题重叠最多、位置靠前、长度合适、
不含导航广告的几句，最后去掉意思重复的，最多给四句。
"""

from __future__ import annotations

import math
import re

SPLIT = re.compile(r"[。！？!?；;\n]+")
BOILER = re.compile(
    r"登录|注册|广告|版权|点击|扫码|关注我们|订阅|隐私政策|免责声明|Cookie|cookie|"
    r"版权所有|转载请注明|更多内容|下载客户端|首页\s*[>»]|分享到|微信公众号")
QUESTION_HINT = re.compile(
    r"是什么|什么|怎么|怎样|如何|为什么|为啥|多少|几[个条种]|哪[个里些]|是谁|什么时候|"
    r"区别|对比|介绍|推荐|支持|有没有|能不能|可以吗|行不行|求[一介]|教程|用法|报错")
URL_LIKE = re.compile(r"https?://\S+|www\.\S+")


def _grams(text: str) -> list[str]:
    clean = re.sub(r"\s+", "", text)
    return [clean[i:i + 2] for i in range(max(0, len(clean) - 1))]


def looks_like_question(text: str) -> bool:
    """这句话像不像在问知识性的东西（闲聊、指令不算）。"""
    t = (text or "").strip()
    if len(t) < 4:
        return False
    if URL_LIKE.search(t):
        return True
    if QUESTION_HINT.search(t):
        return True
    return t.endswith(("？", "?"))


def split_sentences(text: str, min_len: int = 12, max_len: int = 110) -> list[str]:
    """切句：去掉短句、导航句和带一堆符号的句子。"""
    out: list[str] = []
    for raw in SPLIT.split(text or ""):
        s = raw.strip(" \t\r 　·•-—_|>»[]【】()（）“”\"'")
        s = re.sub(r"\s{2,}", " ", s)
        if not (min_len <= len(s) <= max_len):
            continue
        if BOILER.search(s):
            continue
        letters = len(re.findall(r"[\u4e00-\u9fffA-Za-z]", s))
        if letters / max(1, len(s)) < 0.55:      # 数字/符号占比太高，多半是表格或菜单
            continue
        if s.count("|") >= 2 or s.count("→") >= 2:
            continue
        out.append(s)
    return out


def _overlap(sentence: str, query_grams: set[str]) -> float:
    grams = set(_grams(sentence))
    if not grams or not query_grams:
        return 0.0
    hit = len(grams & query_grams)
    return hit / math.sqrt(len(grams))


def _jaccard(a: str, b: str) -> float:
    ga, gb = set(_grams(a)), set(_grams(b))
    if not ga or not gb:
        return 0.0
    return len(ga & gb) / len(ga | gb)


def summarize_pages(query: str, pages: list[dict], max_bullets: int = 4) -> list[dict]:
    """pages: [{"url":..,"title":..,"text":..}, ...]，按搜索排名从前到后。

    返回 [{"text": 句子, "title": 来源标题, "url": 来源网址}, ...]
    """
    query_grams = set(_grams(query))
    scored: list[tuple[float, int, int, str, dict]] = []
    for page_rank, page in enumerate(pages):
        sents = split_sentences(page.get("text", ""))
        for pos, sent in enumerate(sents[:80]):
            score = _overlap(sent, query_grams) * 3.0
            score += 1.0 / (1.0 + pos / 6.0)                    # 越靠前越可能是正文要点
            score += 1.0 / (1.0 + page_rank)                    # 排名靠前的结果权重高
            if 25 <= len(sent) <= 80:
                score += 0.4
            if re.search(r"[0-9]+\.[0-9]+|[0-9]+\s*(年|月|GB|MB|ms|万|亿|%)", sent):
                score += 0.2
            scored.append((score, page_rank, pos, sent, page))

    scored.sort(key=lambda x: -x[0])
    picked: list[tuple[int, int, str, dict]] = []
    for score, page_rank, pos, sent, page in scored:
        if len(picked) >= max_bullets:
            break
        if score <= 0.3:
            continue
        if any(_jaccard(sent, item[2]) > 0.45 for item in picked):
            continue
        picked.append((page_rank, pos, sent, page))
    picked.sort(key=lambda x: (x[0], x[1]))                     # 输出仍按原文顺序
    return [{"text": s, "title": p.get("title", ""), "url": p.get("url", "")}
            for _, _, s, p in picked]


def domains(urls: list[str], limit: int = 3) -> str:
    """把网址收敛成域名列表，给「依据」用，不铺一长串链接。"""
    seen: list[str] = []
    for url in urls:
        m = re.match(r"https?://([^/]+)", url or "")
        host = m.group(1) if m else ""
        host = host[4:] if host.startswith("www.") else host
        if host and host not in seen:
            seen.append(host)
        if len(seen) >= limit:
            break
    return "、".join(seen)
