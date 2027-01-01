"""命令行模式：不打开窗口也能用 shell。"""

from __future__ import annotations

import argparse
import sys

from .agent import ShellAgent
from .config import VERSION


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="shell", description="shell —— 本地运行的 AI agent")
    ap.add_argument("-c", "--chat", nargs="*", help="直接说一句话（不进入交互）")
    ap.add_argument("-w", "--workspace", help="工作目录")
    ap.add_argument("--engine", default="bing", help="搜索引擎：bing / duckduckgo / searx")
    ap.add_argument("--searx", default="", help="searx 实例地址（engine=searx 时用）")
    ap.add_argument("--stats", action="store_true", help="打印模型信息后退出")
    # --cli / -i 只是用来告诉 run.py 走命令行，cli 自己不需要它们
    argv = [a for a in (argv or []) if a not in ("--cli", "-i", "--interactive")]
    args = ap.parse_args(argv)

    def ask_outside(path) -> bool:
        print(f"\n这个文件在工作目录外：{path}")
        try:
            return input("允许读它吗（只对这次运行有效）？[y/N] ").strip().lower() in ("y", "yes", "是")
        except (EOFError, KeyboardInterrupt):
            return False

    agent = ShellAgent(workspace=args.workspace, search_engine=args.engine,
                       searx_base=args.searx,
                       on_event=lambda kind, msg: print(f"[{kind}] {msg}", file=sys.stderr))
    agent.on_outside_access = ask_outside

    if args.stats:
        st = agent.stats()
        for k, v in st.items():
            print(f"{k:12s} {v}")
        return 0

    if args.chat:
        reply = agent.chat(" ".join(args.chat))
        print(reply.text)
        return 0

    print(f"shell agent v{VERSION} —— 本地模型，Ctrl+C 退出")
    print(f"工作目录：{agent.workspace}")
    print("输入内容后回车，/help 查看用法。\n")
    while True:
        try:
            line = input("你 > ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n再见。")
            return 0
        if not line:
            continue
        reply = agent.chat(line)
        print(f"\nshell > {reply.text}\n")
        for step in reply.steps:
            flag = "ok" if step.ok else "fail"
            print(f"  · [{flag}] {step.tool} {step.args} → {step.detail} ({step.elapsed:.2f}s)")
        print()


if __name__ == "__main__":
    raise SystemExit(main())
