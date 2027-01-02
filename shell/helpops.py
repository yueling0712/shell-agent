"""身份、帮助和 / 命令。"""

from __future__ import annotations

from .intent import INTENT_CN
from .prompts import HELP_TEXT, IDENTITY_TEXT
from .types import Reply


class HelpToolsMixin:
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
        if cmd in ("web", "net", "online"):
            if arg in ("on", "开", "1", "true"):
                self.web_auto = True
                return Reply("好，之后知识库接不住的问题，我直接上网查再给你总结。", "ws")
            if arg in ("off", "关", "0", "false"):
                self.web_auto = False
                return Reply("行，之后只在你明说「帮我查一下」时才上网。", "ws")
            return Reply(f"自动上网现在是「{'开' if self.web_auto else '关'}」。"
                         f"用 /web on 或 /web off 改。", "ws")
        if cmd == "files":
            return self._do_list("", 0.0)
        return Reply(f"没有 /{cmd} 这个命令，/help 看看有哪些。", "help")
