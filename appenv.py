# -*- coding: utf-8 -*-
"""运行环境探测：区分「源码运行」与「PyInstaller 打包后的 Windows 客户端」。

源码运行：
    app_dir()      = 项目根目录（可写：config.ini / accounts.json / cookies.txt / runs/ …）
    resource_dir() = 项目根目录（resource/、_mathjax/、config_template.ini …）

打包运行（PyInstaller onedir）：
    app_dir()      = exe 所在目录（用户的配置、账号、runs/ 都在 exe 旁边，方便改和备份）
    resource_dir() = sys._MEIPASS（打包进去的只读资源）

子脚本调用统一走 subprocess_cmd()：
    源码：  [python, 项目根/main.py, 参数...]
    打包：  [SuperStar.exe, --run, main, 参数...]   ← launcher.py 负责分发
"""
from __future__ import annotations

import os
import shutil
import sys

FROZEN = bool(getattr(sys, "frozen", False))


def app_dir() -> str:
    """可写工作目录：源码=项目根；打包=exe 所在目录"""
    if FROZEN:
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def resource_dir() -> str:
    """只读资源目录：源码=项目根；打包=PyInstaller 解包目录(_MEIPASS)"""
    if FROZEN:
        return getattr(sys, "_MEIPASS", app_dir())
    return os.path.dirname(os.path.abspath(__file__))


def find_resource(*parts: str) -> str:
    """找资源文件：app_dir 旁的优先（方便用户替换），没有再回退到打包内的资源"""
    rel = os.path.join(*parts)
    cand = os.path.join(app_dir(), rel)
    if os.path.exists(cand):
        return cand
    return os.path.join(resource_dir(), rel)


def subprocess_cmd(script: str, args=None) -> list[str]:
    """构造调用项目内脚本的命令（兼容源码 / 打包两种形态）"""
    args = [str(a) for a in (args or [])]
    name = script[:-3] if script.lower().endswith(".py") else script
    if FROZEN:
        return [sys.executable, "--run", name, *args]
    return [sys.executable, os.path.join(app_dir(), script), *args]


def ensure_config() -> str:
    """确保工作目录有 config.ini；没有就从模板复制一份"""
    target = os.path.join(app_dir(), "config.ini")
    if not os.path.exists(target):
        tpl = find_resource("config_template.ini")
        try:
            if os.path.exists(tpl):
                shutil.copy2(tpl, target)
        except Exception:
            pass
    return target


def hide_own_console() -> None:
    """打包成客户端后双击启动会带一个控制台窗口：只有“独享控制台”（双击）时才隐藏它，
    从 cmd/PowerShell 里启动时不动用户的终端窗口。"""
    if not (FROZEN and os.name == "nt"):
        return
    try:
        import ctypes

        k32 = ctypes.windll.kernel32
        hwnd = k32.GetConsoleWindow()
        if not hwnd:
            return
        buf = (ctypes.c_uint32 * 4)()
        n = k32.GetConsoleProcessList(buf, 4)
        if n <= 1:  # 只有自己 = 双击启动
            ctypes.windll.user32.ShowWindow(hwnd, 0)  # SW_HIDE
    except Exception:
        pass
