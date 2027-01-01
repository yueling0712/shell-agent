"""冒烟测试：确认模型、工具和 agent 主链路能跑通。"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from shell.agent import ShellAgent  # noqa: E402
from shell.sessions import SessionStore  # noqa: E402
from shell.intent import IntentModel  # noqa: E402
from shell.model import ShellLM  # noqa: E402
from shell.tokenizer import CharTokenizer  # noqa: E402
from shell.tools import files  # noqa: E402


class TestModel(unittest.TestCase):
    def test_forward_shapes_and_generate(self):
        model = ShellLM(vocab_size=32, d_model=16, n_layers=2, n_heads=2, max_seq=16, seed=0)
        out = model.generate([1, 2, 3, 4], max_new_tokens=5, temperature=0.0)
        self.assertLessEqual(len(out), 5)
        self.assertTrue(all(0 <= i < 32 for i in out))

    def test_params_count(self):
        model = ShellLM(vocab_size=64, d_model=32, n_layers=1, n_heads=2, max_seq=8)
        self.assertGreater(model.num_params(), 1000)


class TestTokenizer(unittest.TestCase):
    def test_roundtrip(self):
        tok = CharTokenizer.build(["你好，世界 hello 123", "今天天气不错"], max_vocab=100)
        ids = tok.encode("你好 hello")
        self.assertTrue(all(isinstance(i, int) for i in ids))
        self.assertIn("你好", tok.decode(ids))


class TestFiles(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ws = files.ensure_workspace(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_write_read_edit(self):
        files.write_file(self.ws, "a.txt", "第一行\n")
        info = files.read_file(self.ws, "a.txt")
        self.assertIn("第一行", info["text"])
        files.edit_file(self.ws, "a.txt", "第一行", "改过了")
        self.assertIn("改过了", files.read_file(self.ws, "a.txt")["text"])

    def test_escape_blocked(self):
        with self.assertRaises(files.WorkspaceError):
            files.write_file(self.ws, "../../evil.txt", "x")


class TestIntent(unittest.TestCase):
    def test_trained_model(self):
        path = ROOT / "models" / "intent.npz"
        if not path.exists():
            self.skipTest("模型未训练")
        clf = IntentModel.load(path)
        self.assertEqual(clf.predict("帮我查一下今天的新闻")[0], "web_search")
        self.assertEqual(clf.predict("新建一个文件叫笔记.txt")[0], "file_write")


class TestAgent(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.agent = ShellAgent(workspace=self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_help_command(self):
        self.assertIn("shell", self.agent.chat("/help").text)

    def test_file_flow(self):
        reply = self.agent.chat("新建一个文件叫 笔记.md，内容是「明天写代码」")
        self.assertTrue(Path(self.tmp.name, "笔记.md").exists(), reply.text)
        read = self.agent.chat("读一下 笔记.md")
        self.assertIn("明天写代码", read.text)
        edit = self.agent.chat("把 笔记.md 里的 明天 改成 今天")
        self.assertIn("今天", Path(self.tmp.name, "笔记.md").read_text(encoding="utf-8"))

    def test_chat_reply_not_empty(self):
        reply = self.agent.chat("你好")
        self.assertTrue(reply.text.strip())


class TestSessions(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = SessionStore(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_roundtrip(self):
        s = self.store.new()
        s.add("user", "帮我查一下 asyncio 怎么用")
        s.add("shell", "我搜了一下……", "工具 web_search(query=asyncio) · 完成 · 5 条结果 · 1.2s")
        self.store.save(s)

        loaded = self.store.load_all()
        self.assertEqual(len(loaded), 1)
        self.assertEqual(loaded[0].id, s.id)
        self.assertEqual(len(loaded[0].messages), 2)
        self.assertIn("asyncio", loaded[0].title)
        self.assertTrue(loaded[0].messages[1].meta.startswith("工具 web_search"))

    def test_title_from_first_message(self):
        s = self.store.new()
        s.add("user", "今天有点累")
        s.add("user", "还有一件事")
        self.assertEqual(s.title, "今天有点累")

    def test_delete_and_sorted(self):
        a, b = self.store.new(), self.store.new()
        a.add("user", "第一个")
        b.add("user", "第二个")
        b.updated = a.updated + 10
        self.store.save(a)
        self.store.save(b)
        self.assertEqual([x.id for x in self.store.load_all()][0], b.id)
        self.assertTrue(self.store.delete(a))
        self.assertEqual([x.id for x in self.store.load_all()], [b.id])

    def test_history_pairs_for_model(self):
        s = self.store.new()
        s.add("user", "你好")
        s.add("shell", "你好呀。")
        self.assertEqual(s.history_pairs(), [("用户", "你好"), ("Shell", "你好呀。")])

    def test_bad_file_ignored(self):
        Path(self.tmp.name, "broken.json").write_text("{not json", encoding="utf-8")
        self.assertEqual(self.store.load_all(), [])


if __name__ == "__main__":
    unittest.main()
