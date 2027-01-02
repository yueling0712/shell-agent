"""给用户看的固定文案：自我介绍、帮助、新建文件的骨架。"""

from __future__ import annotations

from .config import VERSION


IDENTITY_TEXT = (
    "我是 shell，运行在你这台电脑上的本地智能体。\n"
    "• 语言模型：ShellLM（自研，{params} 参数，纯 NumPy 推理）\n"
    "• 意图理解：ShellIntent（自研小分类器，{intents} 个意图）\n"
    "• 工具：联网搜索 / 网页正文抽取 / 本地文件读写改\n"
    "我不调用任何在线大模型，断网也能聊天，只有查资料时才需要联网。"
)

HELP_TEXT = f"""我是 shell（v{VERSION}），一个本地跑的 agent。你可以这样用我：

【闲聊】随便说，比如「今天有点累」「讲个笑话」。
【问知识】直接问，比如「asyncio 是什么」——本地接不住的话我会上网查，再摘几句结论给你（不甩一堆链接）。
【查资料】「帮我查一下 Python 的 asyncio 怎么用」——搜网页 + 打开正文 + 给摘要。
【读网页】直接贴链接：「看看 https://example.com 写了什么」。
【建文件】「新建一个文件叫 笔记.md，内容是今天要做的事…」。
【读文件】「读一下 笔记.md」；也可以把文件直接拖进窗口，或按 Ctrl+O 选。
【改文件】「把 笔记.md 里的 明天 改成 今天」。
【看目录】「列出工作目录的文件」。

命令（在输入框里以 / 开头）：
  /help   帮助
  /files  列出工作目录
  /ws 路径   切换工作目录
  /web on|off   开关「接不住就上网查」
  /model  查看模型信息
  /clear  清空当前对话

工作目录之外的文件我只会「读」，而且要你点头一次；写改删一律锁在工作目录里。"""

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
