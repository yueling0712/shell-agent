"""ShellAgent —— 把自研模型、本地知识库和工具串起来的那一层。

一句话：意图由本地小模型判断，闲聊由本地知识库/规则/语言模型接，
查资料 / 读写文件由内置工具完成，全程不联网也不用任何第三方大模型。
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from .config import (GENERATE_MAX_TOKENS, INTENT_FILE, KNOWLEDGE_FILE,
                     MAX_CONTEXT_TURNS, MODEL_FILE, VERSION, VOCAB_FILE,
                     default_workspace, resource_path)
from . import chat_rules
from .intent import INTENT_CN, IntentModel
from .knowledge import KnowledgeBase, load_dialogues
from .model import ShellLM
from .tokenizer import CharTokenizer
from .tools import files, web

FILE_EXT = r"(?:txt|md|markdown|py|json|jsonl|csv|log|html|htm|css|js|bat|cmd|ps1|yml|yaml|ini|toml|xml|java|c|cpp|h|go|rs|sh)"
URL_RE = re.compile(r"https?://[^\s，。、；！？）)】\]\"']+", re.I)
FILE_RE = re.compile(r"([\w\u4e00-\u9fff][\w\u4e00-\u9fff\-./\\]*\." + FILE_EXT + r")\b", re.I)
ABS_FILE_RE = re.compile(r"(?:[A-Za-z]:[\\/]|/)[^\n\r\"“”「」']*?\." + FILE_EXT + r"\b", re.I)
QUOTE_RE = re.compile(r"[「『“\"'](.+?)[」』”\"']", re.S)
AFTER_RE = re.compile(r"(?:内容是|内容为|内容|写下|写上|写|记录|保存)[:：是为]?\s*(.+)", re.S)
EDIT_RE = re.compile(r"(?:把|将)(.+?)(?:改成|改为|替换成|替换为|换成|修改成|修改为)(.+)", re.S)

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


IDENTITY_TEXT = (
    "我是 shell，运行在你这台电脑上的本地智能体。\n"
    "• 语言模型：ShellLM（自研，{params} 参数，纯 NumPy 推理）\n"
    "• 意图理解：ShellIntent（自研小分类器，{intents} 个意图）\n"
    "• 工具：联网搜索 / 网页正文抽取 / 本地文件读写改\n"
    "我不调用任何在线大模型，断网也能聊天，只有查资料时才需要联网。"
)

HELP_TEXT = f"""我是 shell（v{VERSION}），一个本地跑的 agent。你可以这样用我：

【闲聊】随便说，比如「今天有点累」「讲个笑话」。
【查资料】「帮我查一下 Python 的 asyncio 怎么用」——我会联网搜网页并把摘要列出来。
【读网页】直接贴链接：「看看 https://example.com 写了什么」。
【建文件】「新建一个文件叫 笔记.md，内容是今天要做的事…」。
【读文件】「读一下 笔记.md」。
【改文件】「把 笔记.md 里的 明天 改成 今天」。
【看目录】「列出工作目录的文件」。

命令（在输入框里以 / 开头）：
  /help   帮助
  /files  列出工作目录
  /ws 路径   切换工作目录
  /model  查看模型信息
  /clear  清空当前对话

工作目录之外的文件我不会碰，删除操作会先问你一次。"""

SCAFFOLDS = {
    "py": '"""新建的 Python 脚本。"""\n\n\ndef main():\n    print("hello from shell")\n\n\nif __name__ == "__main__":\n    main()\n',
    "html": "<!doctype html>\n<html lang=\"zh-CN\">\n<head>\n  <meta charset=\"utf-8\">\n  <title>新建页面</title>\n</head>\n<body>\n  <h1>Hello from shell</h1>\n</body>\n</html>\n",
    "json": "{\n  \"name\": \"shell\",\n  \"version\": \"" + VERSION + "\"\n}\n",
    "css": "body {\n  font-family: system-ui, sans-serif;\n}\n",
    "js": "console.log(\"hello from shell\");\n",
    "bat": "@echo off\nchcp 65001 > nul\necho hello from shell\npause\n",
    "yml": "# 由 shell 生成\nname: shell\n",
    "yaml": "# 由 shell 生成\nname: shell\n",
}


@dataclass
class Step:
    tool: str
    args: dict
    ok: bool
    detail: str
    elapsed: float = 0.0


@dataclass
class Reply:
    text: str
    intent: str = "chat"
    source: str = "rule"          # kb / lm / tool / rule
    steps: list[Step] = field(default_factory=list)
    confidence: float = 0.0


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


class ShellAgent:
    def __init__(self, workspace: str | Path | None = None,
                 model_dir: str | Path | None = None,
                 search_engine: str = "bing", searx_base: str = "",
                 on_event=None):
        self.workspace = files.ensure_workspace(workspace or default_workspace())
        self.model_dir = Path(model_dir) if model_dir else resource_path("models")
        self.search_engine = search_engine
        self.searx_base = searx_base
        self.on_event = on_event
        self.history: list[tuple[str, str]] = []
        self.last_error = ""
        # 工作目录外、本次对话被用户点头允许读的路径（写改删一律不放开）
        self.allowed_files: set[str] = set()
        self.on_outside_access = None   # Callable[[Path], bool]，由界面/命令行提供

        self.tok: CharTokenizer | None = None
        self.lm: ShellLM | None = None
        self.intent: IntentModel | None = None
        self.kb: KnowledgeBase | None = None
        self._load()

    # ------------------------------------------------------------------
    # 加载
    # ------------------------------------------------------------------
    def _load(self):
        md = self.model_dir
        try:
            self.tok = CharTokenizer.load(str(md / VOCAB_FILE))
            self.lm = ShellLM.load(str(md / MODEL_FILE))
        except Exception as exc:  # 模型缺失时降级为知识库模式
            self.last_error = f"语言模型未加载（{exc.__class__.__name__}），已降级为检索模式"
            self.tok, self.lm = None, None
            if self.on_event:
                self.on_event("warn", self.last_error)
        try:
            self.intent = IntentModel.load(md / INTENT_FILE)
        except Exception as exc:
            self.intent = None
            if self.on_event:
                self.on_event("warn", f"意图模型未加载：{exc}")
        try:
            self.kb = KnowledgeBase(load_dialogues(resource_path("data", KNOWLEDGE_FILE)))
        except Exception as exc:
            self.kb = None
            if self.on_event:
                self.on_event("warn", f"知识库未加载：{exc}")

    # ------------------------------------------------------------------
    # 状态
    # ------------------------------------------------------------------
    def stats(self) -> dict:
        return {
            "workspace": str(self.workspace),
            "params": self.lm.num_params() if self.lm else 0,
            "vocab": len(self.tok) if self.tok else 0,
            "kb_items": len(self.kb.items) if self.kb else 0,
            "model_ok": self.lm is not None,
            "intent_ok": self.intent is not None,
            "version": VERSION,
        }

    def reset(self):
        self.history.clear()
        self.clear_permissions()

    def clear_permissions(self):
        """换会话、清空对话时，把上次授权读的目录外文件作废。"""
        self.allowed_files.clear()

    def set_workspace(self, path: str) -> Path:
        self.workspace = files.ensure_workspace(Path(path).expanduser())
        self.clear_permissions()
        return self.workspace

    # ------------------------------------------------------------------
    # 主入口
    # ------------------------------------------------------------------
    def chat(self, text: str) -> Reply:
        text = (text or "").strip()
        if not text:
            return Reply("说点什么吧，我听着。", "empty")

        if text.startswith("/"):
            return self._command(text)

        intent, conf = self._predict(text)
        reply = self._dispatch(intent, text, conf)
        self.history.append(("用户", text))
        self.history.append(("Shell", reply.text))
        self.history = self.history[-MAX_CONTEXT_TURNS * 2:]
        return reply

    def _predict(self, text: str) -> tuple[str, float]:
        url = URL_RE.search(text)
        if url and not FILE_RE.search(text):
            return "web_fetch", 0.99
        if self.intent is None:
            return self._rule_intent(text), 0.5
        intent, conf = self.intent.predict(text)
        rule = self._rule_intent(text)
        # 文件类意图必须有“文件名”或“文件/目录”这类证据，否则小模型容易误判
        if intent.startswith("file_") and not (
                _extract_filename(text) or re.search(r"文件|目录|文件夹|\.(?:txt|md|py|json|html|csv|log)", text, re.I)):
            intent, conf = "chat", 0.45
        # 联网/帮助/身份类同理：没有对应的说法就当成闲聊，别乱跑工具
        if intent == "web_search" and not re.search(
                r"搜|查|联网|百度|谷歌|资料|最新|新闻|天气|价格|多少钱|怎么|如何|是什么|哪个|在哪|介绍", text):
            intent, conf = "chat", 0.45
        if intent == "web_fetch" and not re.search(
                r"https?://|www\.|网址|网页|链接|这个页面|抓一下", text, re.I):
            intent, conf = "chat", 0.45
        if intent == "help" and not re.search(
                r"怎么用|如何使用|能做什么|能干什么|你会什么|功能|帮助|说明|指令|命令|支持什么", text):
            intent, conf = "chat", 0.45
        if intent == "identity" and not re.search(
                r"你是谁|你叫什么|你的模型|什么模型|你自己|介绍一下你|你是什么|谁做的|你多大|几个参数|你从哪", text):
            intent, conf = "chat", 0.45
        # 打字贴了个绝对路径：不管模型怎么判，都按文件意图走（跟拖放一致）
        if _extract_abs_path(text):
            if re.search(r"(改成|改为|替换成|替换为|换成|修改成|修改为)", text):
                return "file_edit", 0.9
            if re.search(r"(新建|创建|写入|写到|保存到|存成)", text):
                return "file_write", 0.85
            return "file_read", 0.9
        # 规则命中的强信号优先（模型小，遇到生僻说法会退化到闲聊）
        if rule and conf < 0.55:
            return rule, max(conf, 0.6)
        return intent, conf

    @staticmethod
    def _rule_intent(text: str) -> str:
        if re.search(r"(列出|看看|查看|有哪些).{0,6}(文件|目录|夹子)|^ls$|ls\s", text, re.I):
            return "file_list"
        if re.search(r"(新建|创建|生成|写|保存|存成|输出).{0,8}(文件|脚本|页面|文档)|\.(?:txt|md|py|json|html)\b", text, re.I) \
                and not re.search(r"(读取|读一下|打开|改成|替换)", text):
            if re.search(r"(新建|创建|生成|写一个|写到|保存|存成|输出)", text):
                return "file_write"
        if re.search(r"(读取|读一下|念一下|打开|显示|打印).{0,6}(文件|\.(?:txt|md|py|json))", text, re.I):
            return "file_read"
        if re.search(r"(修改|改一下|改成|替换|追加|更新|删掉|删除)", text) and \
                re.search(r"\.(?:txt|md|py|json|html|csv|log)\b|文件", text, re.I):
            return "file_edit"
        if re.search(r"(搜|查|联网|百度|谷歌|找一下|最新|新闻|天气|价格)", text):
            return "web_search"
        return ""

    def _dispatch(self, intent: str, text: str, conf: float) -> Reply:
        handler = {
            "web_search": self._do_search,
            "web_fetch": self._do_fetch,
            "file_write": self._do_write,
            "file_read": self._do_read,
            "file_edit": self._do_edit,
            "file_list": self._do_list,
            "identity": self._do_identity,
            "help": self._do_help,
        }.get(intent, self._do_chat)
        try:
            reply = handler(text, conf)
        except (files.WorkspaceError, web.SearchError) as exc:
            reply = Reply(f"没做成：{exc}", intent, "tool", confidence=conf)
        except Exception as exc:
            reply = Reply(f"出错了：{exc.__class__.__name__}: {exc}", intent, "tool",
                          confidence=conf)
        reply.intent = intent
        reply.confidence = conf
        return reply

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

        # 5) 什么都没接住，老实说，并给出可执行的下一步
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

    # ------------------------------------------------------------------
    # 身份 / 帮助
    # ------------------------------------------------------------------
    def _do_identity(self, text: str, conf: float) -> Reply:
        if self.kb:
            score, item = self.kb.best(text)
            if item and score >= 0.5:
                return Reply(item["a"], "identity", "kb")
        st = self.stats()
        return Reply(IDENTITY_TEXT.format(params=f"{st['params']:,}",
                                         intents=len(INTENT_CN)), "identity", "rule")

    def _do_help(self, text: str, conf: float) -> Reply:
        return Reply(HELP_TEXT, "help", "rule")

    # ------------------------------------------------------------------
    # 联网
    # ------------------------------------------------------------------
    def _do_search(self, text: str, conf: float) -> Reply:
        query = _strip_query(URL_RE.sub("", text))
        if len(query) < 2:
            return Reply("你想让我查什么？把关键词说清楚一点，我就去搜。", "web_search")
        t0 = time.time()
        results = web.search(query, engine=self.search_engine, count=5,
                             searx_base=self.searx_base)
        step = Step("web_search", {"query": query, "engine": self.search_engine},
                    True, f"{len(results)} 条结果", time.time() - t0)
        lines = [f"我搜了「{query}」，拿到 {len(results)} 条结果：", ""]
        for i, r in enumerate(results, 1):
            lines.append(f"{i}. {r['title']}")
            if r.get("snippet"):
                snippet = r["snippet"]
                if len(snippet) > 110:
                    snippet = snippet[:110] + "…"
                lines.append(f"   {snippet}")
            lines.append(f"   {r['url']}")
        lines.append("")
        lines.append("想让我把某一条的正文读出来，把链接发我，或者说「读第1条」。")
        return Reply("\n".join(lines), "web_search", "tool", steps=[step])

    def _do_fetch(self, text: str, conf: float) -> Reply:
        m = URL_RE.search(text)
        if not m:
            return Reply("把网址贴给我，我就能读它的正文。", "web_fetch")
        url = m.group(0).rstrip(".,;")
        t0 = time.time()
        page = web.fetch_page(url)
        step = Step("web_fetch", {"url": url}, True, f"{len(page['text'])} 字", time.time() - t0)
        body = page["text"]
        shown = body[:900] + ("…" if len(body) > 900 else "")
        text_out = (f"【{page['title']}】\n{url}\n\n{shown}\n\n"
                    f"（正文共 {len(body)} 字，先给你前面这部分；要全文的话我再截。）")
        return Reply(text_out, "web_fetch", "tool", steps=[step])

    # ------------------------------------------------------------------
    # 文件
    # ------------------------------------------------------------------
    def _do_write(self, text: str, conf: float) -> Reply:
        name = _extract_abs_path(text) or _extract_filename(text) or "note.txt"
        content = _extract_content(text)
        if not content:
            ext = Path(name).suffix.lower().lstrip(".")
            content = SCAFFOLDS.get(ext, "")
            if not content:
                return Reply(f"文件可以建，但你还得告诉我写什么。比如：\n"
                             f"新建 {name}，内容是「…」", "file_write")
        append = bool(re.search(r"(追加|接着写|在后面加)", text))
        t0 = time.time()
        try:
            info = files.write_file(self.workspace, name, content, append=append)
        except files.WorkspaceError as exc:
            return Reply(f"{exc}\n写文件只能在当前工作目录里；跨目录只有「读」能借授权。",
                         "file_write")
        step = Step("file_write", {"path": info["relative"], "append": append}, True,
                    f"{info['bytes']} 字节", time.time() - t0)
        verb = "追加写入了" if append else ("覆盖写入了" if not info["created"] else "建好了")
        return Reply(f"文件{verb}：{info['relative']}\n"
                     f"路径：{info['path']}\n"
                     f"现在 {info['lines']} 行 / {info['bytes']} 字节。", "file_write",
                     "tool", steps=[step])

    def _outside_allowed(self, rel: str) -> Path | None:
        """路径在工作目录外：问一句，同意就记进本次对话的白名单。"""
        target = files.outside_of(self.workspace, rel)
        if target is None:
            return None
        if str(target) in self.allowed_files:
            return target
        allowed = False
        if callable(self.on_outside_access):
            try:
                allowed = bool(self.on_outside_access(target))
            except Exception:      # 界面侧出问题就当没允许
                allowed = False
        if not allowed:
            return None
        self.allowed_files.add(str(target))
        return target

    def _read_path(self, rel: str) -> dict:
        """读文件。目录外的先问一次，同意后本次对话内不再重复问。"""
        target = files.outside_of(self.workspace, rel)
        if target is not None and str(target) not in self.allowed_files:
            if self._outside_allowed(rel) is None:
                raise files.WorkspaceError(
                    f"「{target}」在工作目录外面，需要你允许一次才能读；"
                    f"不同意的话可以把工作目录切到它所在的位置。")
        return files.read_file(self.workspace, rel, allowed=self.allowed_files)

    def open_file(self, path: str) -> Reply:
        """给界面用：拖进来的文件直接读（目录外会先弹一次允许）。"""
        t0 = time.time()
        try:
            info = self._read_path(path)
        except files.WorkspaceError as exc:
            return Reply(str(exc), "file_read")
        except OSError as exc:
            return Reply(f"读不了这个文件：{exc}", "file_read")
        step = Step("file_read", {"path": info["relative"]}, True,
                    f"{info['chars']} 字", time.time() - t0)
        where = "（工作目录外 · 本次对话已授权）\n" if info.get("outside") else ""
        return Reply(f"{where}「{info['relative']}」共 {info['lines']} 行 / {info['chars']} 字：\n\n"
                     f"{info['text']}", "file_read", "tool", steps=[step])

    def _do_read(self, text: str, conf: float) -> Reply:
        name = _extract_abs_path(text) or _extract_filename(text)
        if not name:
            listing = files.list_files(self.workspace)
            if not listing:
                return Reply("工作目录是空的。要我先写一个文件吗？", "file_read")
            names = "、".join(i["relative"] for i in listing[:8])
            return Reply(f"你想读哪个文件？工作目录里有：{names}", "file_read")
        t0 = time.time()
        try:
            info = self._read_path(name)
        except files.WorkspaceError as exc:
            return Reply(str(exc), "file_read")
        step = Step("file_read", {"path": info["relative"]}, True, f"{info['chars']} 字", time.time() - t0)
        where = "（工作目录外 · 本次对话已授权）\n" if info.get("outside") else ""
        return Reply(f"{where}「{info['relative']}」共 {info['lines']} 行 / {info['chars']} 字：\n\n"
                     f"{info['text']}", "file_read", "tool", steps=[step])

    def _do_edit(self, text: str, conf: float) -> Reply:
        name = _extract_abs_path(text) or _extract_filename(text)
        m = EDIT_RE.search(text)
        if not name:
            return Reply("改哪个文件？把文件名带上，比如：把 笔记.md 里的 明天 改成 今天。", "file_edit")
        if not m:
            return Reply("要替换的两段内容我没听清。可以这样说：把 笔记.md 里的「明天」改成「今天」。",
                         "file_edit")
        old, new = m.group(1).strip(" 「」『』“”\"'"), m.group(2).strip(" 「」『』“”\"'")
        if name in old:
            old = old.replace(name, "").strip(" ，,里中的")
        t0 = time.time()
        try:
            info = files.edit_file(self.workspace, name, old, new,
                                  replace_all=bool(re.search(r"(全部|所有|都)", text)))
        except files.WorkspaceError as exc:
            return Reply(f"{exc}\n改文件也只能在当前工作目录里。", "file_edit")
        step = Step("file_edit", {"path": name, "old": old, "new": new}, True,
                    f"替换 {info['replaced']} 处", time.time() - t0)
        return Reply(f"改好了：{info['relative']} 里替换了 {info['replaced']} 处。\n"
                     f"「{old}」→「{new}」", "file_edit", "tool", steps=[step])

    def _do_list(self, text: str, conf: float) -> Reply:
        t0 = time.time()
        items = files.list_files(self.workspace)
        step = Step("file_list", {"path": "."}, True, f"{len(items)} 项", time.time() - t0)
        if not items:
            return Reply(f"工作目录 {self.workspace} 还是空的。", "file_list", "tool", steps=[step])
        lines = [f"工作目录：{self.workspace}", ""]
        for it in items[:40]:
            icon = "DIR " if it["type"] == "dir" else "    "
            size = "" if it["type"] == "dir" else f"  {files.human_size(it['size'])}"
            lines.append(f"{icon}{it['relative']}{size}  ({it['modified']})")
        lines.append("")
        lines.append("想看哪个文件，跟我说「读一下 xxx」就行。")
        return Reply("\n".join(lines), "file_list", "tool", steps=[step])

    # ------------------------------------------------------------------
    # 命令
    # ------------------------------------------------------------------
    def _command(self, text: str) -> Reply:
        cmd, _, arg = text[1:].partition(" ")
        cmd, arg = cmd.strip().lower(), arg.strip()
        if cmd in ("help", "?", "h"):
            return Reply(HELP_TEXT, "help")
        if cmd in ("clear", "reset"):
            self.reset()
            return Reply("对话已清空，我这边也忘干净了。", "clear")
        if cmd in ("model", "info", "status"):
            st = self.stats()
            return Reply(
                f"ShellLM v{st['version']}\n"
                f"参数量：{st['params']:,}\n"
                f"词表：{st['vocab']} 个 token\n"
                f"知识库：{st['kb_items']} 条对话\n"
                f"推理：纯 NumPy，本机 CPU，不联网\n"
                f"工作目录：{st['workspace']}", "model")
        if cmd in ("ws", "workspace"):
            if not arg:
                return Reply(f"当前工作目录：{self.workspace}", "ws")
            path = self.set_workspace(arg)
            return Reply(f"工作目录已切到：{path}", "ws")
        if cmd == "files":
            return self._do_list("", 0.0)
        return Reply(f"没有 /{cmd} 这个命令，/help 看看有哪些。", "help")
