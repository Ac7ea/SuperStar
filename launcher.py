# -*- coding: utf-8 -*-
"""Windows 客户端入口（PyInstaller 打包用）。

用法：
    SuperStar.exe                        → 打开图形界面（默认）
    SuperStar.exe --run main -u ... -p ... → 后台子进程方式跑项目内的脚本
    SuperStar.exe --run multi_run --accounts ... --yes --no-split
    SuperStar.exe --run do_homework ...
    SuperStar.exe --run org_login ...
    SuperStar.exe --run cookies_import ...
    SuperStar.exe --run accounts ...

打包后 multi_run / gui 用 `appenv.subprocess_cmd()` 调子脚本时，命令是
`SuperStar.exe --run <名字> ...`，由这里的 run_script() 分发到对应模块的 main()。
"""
from __future__ import annotations

import importlib
import os
import sys

# --run 名字 → 模块名（模块里都有 main()）
SCRIPTS = {
    "main": "main",
    "multi_run": "multi_run",
    "do_homework": "do_homework",
    "org_login": "org_login",
    "cookies_import": "cookies_import",
    "accounts": "accounts",
}

HELP = """Spring-Superstar Windows 客户端

用法：
  SuperStar.exe                                   打开图形界面
  SuperStar.exe --run <脚本> [参数...]            后台跑项目内脚本
        脚本可选：main / multi_run / do_homework / org_login / cookies_import / accounts
  例：SuperStar.exe --run main --help
"""


def run_script(name: str, argv: list[str]) -> int:
    """跑项目内某个脚本的 main()（argv 已去掉 --run <name>）"""
    mod_name = SCRIPTS.get(name.lower().removesuffix(".py"))
    if not mod_name:
        print(f"未知脚本: {name}（可选: {', '.join(SCRIPTS)}）")
        return 2

    sys.argv = [f"{mod_name}.py"] + list(argv)
    module = importlib.import_module(mod_name)
    main_fn = getattr(module, "main", None)
    if not callable(main_fn):
        print(f"{mod_name} 没有 main() 入口")
        return 2
    try:
        rc = main_fn()
    except SystemExit as exc:
        code = exc.code
        return code if isinstance(code, int) else (0 if code is None else 1)
    return rc if isinstance(rc, int) else 0


def main() -> int:
    argv = sys.argv[1:]
    if argv and argv[0] == "--run":
        if len(argv) < 2:
            print("用法: SuperStar.exe --run <main|multi_run|do_homework|org_login|cookies_import|accounts> [参数...]")
            return 2
        return run_script(argv[1], argv[2:])
    if argv and argv[0] in ("-h", "--help", "/?"):
        print(HELP)
        return 0

    # 默认：启动图形界面
    import gui
    gui.main()
    return 0


if __name__ == "__main__":
    sys.exit(main())
