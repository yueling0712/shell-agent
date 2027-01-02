"""联网类工具的实现（搜索/摘结论/读网页），作为 ShellAgent 的一个 mixin。"""

from __future__ import annotations

import time

from . import summarize
from .nlu import PICK_RE, URL_RE, _strip_query
from .tools import web
from .types import Reply, Step


class WebToolsMixin:
    def _do_search(self, text: str, conf: float) -> Reply:
        query = _strip_query(URL_RE.sub("", text))
        if len(query) < 2:
            return Reply("你想让我查什么？把关键词说清楚一点，我就去搜。", "web_search")
        reply = self._answer_from_web(query, max_pages=3)
        if reply is None:
            return Reply(f"「{query}」我没搜到能用的东西，换个说法或换个关键词试试。", "web_search")
        return reply

    def _pick_result(self, text: str) -> Reply | None:
        """「读第 1 条」：把刚才那批搜索结果的第 N 条正文打开。"""
        m = PICK_RE.match(text.strip())
        if not m or not self._last_results:
            return None
        idx = int(m.group(1))
        if not 1 <= idx <= len(self._last_results):
            return Reply(f"刚才一共 {len(self._last_results)} 条，第 {idx} 条没有。", "web_fetch")
        return self._fetch_url(self._last_results[idx - 1]["url"])

    def _answer_from_web(self, question: str, max_pages: int = 3) -> Reply | None:
        """上网查 + 摘结论：打开前几篇正文，从原文里挑几句给你，不是只列链接。"""
        query = _strip_query(URL_RE.sub("", question))
        if len(query) < 2:
            return None
        t0 = time.time()
        try:
            results = web.search(query, engine=self.search_engine, count=5,
                                 searx_base=self.searx_base)
        except web.SearchError as exc:
            return Reply(f"这句我本地接不住，想上网替你查，但搜索没连上（{exc}）。",
                         "web_search")
        if not results:
            return None
        self._last_results = [dict(r) for r in results]
        search_step = Step("web_search", {"query": query, "engine": self.search_engine},
                           True, f"{len(results)} 条结果", time.time() - t0)

        pages: list[dict] = []
        t1 = time.time()
        for r in results[:max_pages]:
            try:
                page = web.fetch_page(r["url"], max_chars=9000)
            except Exception:
                continue
            body = (page.get("text") or "")
            if r.get("snippet"):
                body = r["snippet"] + "\n" + body
            if len(body) >= 200:
                pages.append({"url": r["url"],
                              "title": page.get("title") or r.get("title", ""),
                              "text": body})
        fetch_step = Step("web_fetch", {"pages": len(pages)}, True,
                          f"{len(pages)} 篇正文", time.time() - t1)

        bullets = summarize.summarize_pages(query, pages, max_bullets=4) if pages else []
        if not bullets:
            titles = "；".join((r["title"] or r["url"])[:26] for r in results[:3])
            return Reply(f"「{query}」我在网上看到几篇（{titles}…），但正文都没打开，"
                         f"没法替你总结。换个说法再问一次试试？", "web_search", "tool",
                         steps=[search_step])
        lines = [f"「{query}」我上网查了一下，捡要紧的说：", ""]
        for i, b in enumerate(bullets, 1):
            lines.append(f"{i}. {b['text']}")
        lines.append("")
        ref = summarize.domains([b["url"] for b in bullets])
        lines.append(f"（来源：{ref}。想看原文就说「读第1条」，按搜索排名打开。）")
        return Reply("\n".join(lines), "web_search", "tool",
                     steps=[search_step, fetch_step])

    def _do_fetch(self, text: str, conf: float) -> Reply:
        m = URL_RE.search(text)
        if not m:
            return Reply("把网址贴给我，我就能读它的正文。", "web_fetch")
        return self._fetch_url(m.group(0).rstrip(".,;"))

    def _fetch_url(self, url: str) -> Reply:
        t0 = time.time()
        page = web.fetch_page(url)
        step = Step("web_fetch", {"url": url}, True, f"{len(page['text'])} 字", time.time() - t0)
        body = page["text"]
        shown = body[:900] + ("…" if len(body) > 900 else "")
        text_out = (f"【{page['title']}】\n{url}\n\n{shown}\n\n"
                    f"（正文共 {len(body)} 字，先给你前面这部分；要全文的话我再截。）")
        return Reply(text_out, "web_fetch", "tool", steps=[step])
