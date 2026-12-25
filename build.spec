# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置：Windows 客户端（onedir，单目录）

命令：
    .venv\\Scripts\\python.exe -m PyInstaller --noconfirm --clean build.spec
                            （或直接双击 build.bat）

产物：
    dist/SuperStar/SuperStar.exe      双击 → 图形界面
    dist/SuperStar/_internal/...      运行库 + resource/ + images/ + _mathjax/ + 模板

用户数据（config.ini / accounts.json / cookies.txt / runs/ …）都在
SuperStar.exe 同级目录，不打进包，升级时只替 exe 和 _internal 即可。
"""
import os

ROOT = os.path.abspath(os.getcwd())
ICON = os.path.join(ROOT, "images", "logo.ico")

hiddenimports = [
    "launcher", "appenv", "gui",
    "main", "multi_run", "do_homework", "org_login", "cookies_import", "accounts",
    "api", "api.answer", "api.answer_check", "api.base", "api.captcha", "api.cipher",
    "api.config", "api.cookies", "api.cxsecret_font", "api.decode", "api.exceptions",
    "api.font_decoder", "api.live", "api.live_process", "api.logger", "api.mathfmt",
    "api.notification", "api.process",
]

# 不打进客户端的依赖：
#   celery / flask 只有 app.py 示例用；playwright 只给 org_login.py 用（且体积大）；
#   faster-whisper 是可选的听力题转写，本来就要用户单独装
excludes = [
    "celery", "flask", "app", "playwright", "faster_whisper", "ctranslate2",
    "onnxruntime", "numpy", "pandas", "matplotlib", "scipy", "IPython", "pytest",
]

datas = [
    ("resource", "resource"),
    ("images", "images"),
    ("_mathjax/tex2svg.js", "_mathjax"),
    ("_mathjax/package.json", "_mathjax"),
    ("config_template.ini", "."),
    ("accounts.example.json", "."),
]

a = Analysis(
    ["launcher.py"],
    pathex=[ROOT],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="SuperStar",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,  # 保留控制台句柄（子进程日志捕获更稳）；GUI 双击启动时会自动隐藏控制台窗口
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=ICON if os.path.exists(ICON) else None,  # exe 文件/任务栏图标
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="SuperStar",
)
