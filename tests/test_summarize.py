"""summary 模块的碎测：切句、打分、去重、域名收敛。"""

from __future__ import annotations

import unittest

from shell import summarize


class TestSplit(unittest.TestCase):
    def test_split_basic(self):
        text = "Python 的 asyncio 是标准库里的异步 IO 框架，从 3.4 版本开始提供。它用协程把并发代码写得像同步代码一样好读。"
        sents = summarize.split_sentences(text)
        self.assertEqual(len(sents), 2)
        self.assertIn("asyncio", sents[0])

    def test_drop_boilerplate_and_short(self):
        text = "登录 注册 广告。好。这一句话是正文里比较像样的一句完整说明，长度够长可以留下。"
        sents = summarize.split_sentences(text)
        self.assertTrue(all("登录" not in s for s in sents))
        self.assertTrue(all(len(s) >= 12 for s in sents))

    def test_drop_symbol_heavy(self):
        sents = summarize.split_sentences("a | b | c | d | e | f | g | h | i | j | k | l")
        self.assertEqual(sents, [])


class TestQuestion(unittest.TestCase):
    def test_question_like(self):
        for q in ("asyncio 是什么", "怎么把 py 打包成 exe", "为什么我的程序报错",
                  "Python 和 Go 的区别", "https://example.com/a"):
            self.assertTrue(summarize.looks_like_question(q), q)

    def test_chat_not_question(self):
        for q in ("今天有点累", "讲个笑话", "你好呀", "嗯"):
            self.assertFalse(summarize.looks_like_question(q), q)


class TestSummary(unittest.TestCase):
    def setUp(self):
        self.pages = [
            {"url": "https://a.com/x", "title": "A",
             "text": ("asyncio 是 Python 标准库里的异步 IO 框架，从 3.4 开始提供。"
                      "它用协程和事件循环实现单线程并发，适合网络和 IO 密集型任务。"
                      "登录 注册 广告。")},
            {"url": "https://b.com/y", "title": "B",
             "text": ("asyncio 的核心是事件循环，所有协程都在这个循环上调度。"
                      "和多线程相比，asyncio 的并发是协作式的，切换开销更小。")},
        ]

    def test_bullets_picked(self):
        bullets = summarize.summarize_pages("asyncio 是什么", self.pages, max_bullets=3)
        self.assertTrue(1 <= len(bullets) <= 3)
        joined = "".join(b["text"] for b in bullets)
        self.assertIn("asyncio", joined)
        for b in bullets:
            self.assertIn("url", b)
            self.assertNotIn("广告", b["text"])

    def test_no_pages(self):
        self.assertEqual(summarize.summarize_pages("asyncio", []), [])

    def test_dedupe(self):
        same = "asyncio 的核心是事件循环，所有协程都在这个循环上调度。"
        pages = [{"url": "https://a.com", "title": "A", "text": same},
                 {"url": "https://b.com", "title": "B", "text": same}]
        bullets = summarize.summarize_pages("asyncio 事件循环", pages, max_bullets=4)
        self.assertEqual(len(bullets), 1)


class TestDomains(unittest.TestCase):
    def test_domains(self):
        got = summarize.domains(["https://www.python.org/doc/", "https://zhuanlan.zhihu.com/a",
                                 "https://python.org/b"], limit=3)
        self.assertEqual(got, "python.org、zhuanlan.zhihu.com")


if __name__ == "__main__":
    unittest.main()
