"""联网能力：搜索 + 抓取网页正文。只用标准库，不依赖任何搜索 API 密钥。"""

from __future__ import annotations

import gzip
import html as html_mod
import io
import re
import urllib.error
import urllib.parse
import urllib.request
import zlib
from html.parser import HTMLParser

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")
TIMEOUT = 20


class SearchError(RuntimeError):
    pass


# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------
def http_get(url: str, timeout: int = TIMEOUT) -> str:
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Accept-Encoding": "gzip, deflate",
    })
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
        enc = (resp.headers.get("Content-Encoding") or "").lower()
        if "gzip" in enc:
            raw = gzip.GzipFile(fileobj=io.BytesIO(raw)).read()
        elif "deflate" in enc:
            try:
                raw = zlib.decompress(raw)
            except zlib.error:
                raw = zlib.decompress(raw, -zlib.MAX_WBITS)
        charset = resp.headers.get_content_charset()
        if not charset:
            match = re.search(rb'charset=["\']?([\w-]+)', raw[:4000], re.I)
            charset = match.group(1).decode("ascii", "ignore") if match else "utf-8"
        try:
            return raw.decode(charset, errors="ignore")
        except LookupError:
            return raw.decode("utf-8", errors="ignore")


# --------------------------------------------------------------------------
# HTML → 纯文本
# --------------------------------------------------------------------------
_SKIP_TAGS = {"script", "style", "noscript", "svg", "head", "nav", "footer",
              "form", "iframe", "aside", "template"}


class _TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.chunks: list[str] = []
        self.title_parts: list[str] = []
        self._skip_depth = 0
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in _SKIP_TAGS:
            self._skip_depth += 1
        elif tag == "title":
            self._in_title = True

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in _SKIP_TAGS and self._skip_depth:
            self._skip_depth -= 1
        elif tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title_parts.append(data)
            return
        if self._skip_depth:
            return
        text = data.strip()
        if text:
            self.chunks.append(text)


def html_to_text(html: str) -> tuple[str, str]:
    parser = _TextExtractor()
    try:
        parser.feed(html)
    except Exception:
        pass
    title = re.sub(r"\s+", " ", " ".join(parser.title_parts)).strip()
    text = "\n".join(parser.chunks)
    text = re.sub(r"[ \t\u3000]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return title, text.strip()


# --------------------------------------------------------------------------
# 搜索
# --------------------------------------------------------------------------
class SearchResult(dict):
    """{title, url, snippet}"""


def _strip_tags(fragment: str) -> str:
    txt = re.sub(r"<[^>]+>", "", fragment)
    return html_mod.unescape(re.sub(r"\s+", " ", txt)).strip()


def _bing_search(query: str, count: int) -> list[SearchResult]:
    url = "https://cn.bing.com/search?q=" + urllib.parse.quote(query) + "&setlang=zh-CN&ensearch=0"
    html = http_get(url)
    results: list[SearchResult] = []
    blocks = html.split('<li class="b_algo"')[1:]
    for block in blocks:
        block = block.split('<li class="b_')[0]
        m = re.search(r'<h2[^>]*>\s*<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', block, re.S)
        if not m:
            continue
        link = html_mod.unescape(m.group(1))
        title = _strip_tags(m.group(2))
        snippet_m = re.search(r'<p[^>]*>(.*?)</p>', block, re.S)
        snippet = _strip_tags(snippet_m.group(1)) if snippet_m else ""
        if not link.startswith("http"):
            continue
        results.append(SearchResult(title=title, url=link, snippet=snippet))
        if len(results) >= count:
            break
    return results


def _duckduckgo_search(query: str, count: int) -> list[SearchResult]:
    url = "https://html.duckduckgo.com/html/?q=" + urllib.parse.quote(query)
    html = http_get(url)
    results: list[SearchResult] = []
    for m in re.finditer(
            r'<a rel="nofollow" class="result__a" href="([^"]+)">(.*?)</a>(.*?)(?=<a rel="nofollow" class="result__a"|$)',
            html, re.S):
        link = html_mod.unescape(m.group(1))
        if "uddg=" in link:
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(link).query)
            link = qs.get("uddg", [link])[0]
        snip_m = re.search(r'class="result__snippet"[^>]*>(.*?)</a>', m.group(3), re.S)
        results.append(SearchResult(
            title=_strip_tags(m.group(2)),
            url=link,
            snippet=_strip_tags(snip_m.group(1)) if snip_m else ""))
        if len(results) >= count:
            break
    return results


def _searx_search(query: str, count: int, base: str) -> list[SearchResult]:
    url = base.rstrip("/") + "/search?q=" + urllib.parse.quote(query) + "&format=json"
    import json
    payload = json.loads(http_get(url))
    out = []
    for item in payload.get("results", [])[:count]:
        out.append(SearchResult(title=item.get("title", ""), url=item.get("url", ""),
                                snippet=item.get("content", "")))
    return out


def search(query: str, engine: str = "bing", count: int = 5,
           searx_base: str = "") -> list[SearchResult]:
    """按引擎搜索；主引擎失败时自动换一个备用引擎。"""
    engines = [engine, "bing", "duckduckgo"]
    if searx_base:
        engines.insert(0, "searx")
    seen, errors = set(), []
    for name in engines:
        if name in seen:
            continue
        seen.add(name)
        try:
            if name == "searx":
                res = _searx_search(query, count, searx_base)
            elif name == "duckduckgo":
                res = _duckduckgo_search(query, count)
            else:
                res = _bing_search(query, count)
            if res:
                return res
            errors.append(f"{name}: 没有解析到结果")
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            errors.append(f"{name}: {exc}")
        except Exception as exc:  # 解析异常也不该让整个搜索崩掉
            errors.append(f"{name}: {exc}")
    raise SearchError("；".join(errors) or "搜索失败")


def fetch_page(url: str, max_chars: int = 6000) -> dict:
    """抓取网页正文，返回 {title, url, text}。"""
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    html = http_get(url)
    title, text = html_to_text(html)
    if len(text) > max_chars:
        text = text[:max_chars] + "\n…（正文过长已截断）"
    return {"title": title or url, "url": url, "text": text}
