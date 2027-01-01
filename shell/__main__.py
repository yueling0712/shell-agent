"""程序入口：默认打开窗口，带 --cli 时进命令行。"""

from __future__ import annotations

import sys


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if any(a in ("--cli", "-i", "--interactive", "--stats", "-c", "--chat") for a in argv):
        from .cli import main as cli_main
        return cli_main(argv)
    try:
        from .gui import main as gui_main
        gui_main(argv)
        return 0
    except Exception as exc:  # 没有图形环境时退回命令行
        print(f"[warn] 图形界面启动失败（{exc}），改用命令行模式。", file=sys.stderr)
        from .cli import main as cli_main
        return cli_main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
