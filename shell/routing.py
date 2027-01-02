"""意图判断与分发：小模型给的意图要先过证据检查，别乱跑工具。"""

from __future__ import annotations

import re

from .nlu import FILE_RE, URL_RE, _extract_abs_path, _extract_filename
from .tools import files, web
from .types import Reply


class RoutingMixin:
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
