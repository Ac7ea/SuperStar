# -*- coding: utf-8 -*-
"""Spring-Superstar 简易图形界面（tkinter）

启动方式：
    .venv\\Scripts\\python.exe gui.py
    或直接双击 gui.bat

功能：
    - 账号管理（读写 accounts.json）：新增 / 编辑 / 删除 / 启用停用
    - Cookie 登录：账号可用 --use-cookies 登录（支持粘贴 / 导入浏览器 cookie）
    - 一键运行全部启用账号，或只运行选中的账号
    - 实时显示运行日志，可随时停止
    - 快捷打开 config.ini / runs 日志目录 / 管理 cookies.txt
"""
from __future__ import annotations

import configparser
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time

import tkinter as tk
from tkinter import filedialog, font as tkfont, messagebox, ttk

import appenv
from cookies_import import parse_text as parse_cookie_text

ROOT = appenv.app_dir()
ACCOUNTS_FILE = os.path.join(ROOT, "accounts.json")
MULTI_RUN = os.path.join(ROOT, "multi_run.py")
CONFIG_FILE = os.path.join(ROOT, "config.ini")
RUNS_DIR = os.path.join(ROOT, "runs")
COOKIES_FILE = os.path.join(ROOT, "cookies.txt")

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")

MODE_CHOICES = [
    ("both", "both — 章节 + 作业"),
    ("chapters", "chapters — 仅章节任务"),
    ("homework", "homework — 仅作业"),
]
_MODE_LABEL = dict(MODE_CHOICES)
_MODE_KEY = {label: key for key, label in MODE_CHOICES}

UI_FONT = "Microsoft YaHei UI"
MAX_LOG_LINES = 4000


# ---------------------------------------------------------------- 账号读写
def load_accounts():
    """读取 accounts.json，返回 list（读失败返回空列表）"""
    if not os.path.exists(ACCOUNTS_FILE):
        return []
    try:
        with open(ACCOUNTS_FILE, encoding="utf8") as f:
            data = json.load(f)
    except Exception as exc:
        messagebox.showerror("读取失败", f"解析 accounts.json 失败：\n{exc}")
        return []
    if isinstance(data, dict):
        data = data.get("accounts", [])
    if not isinstance(data, list):
        return []
    return data


def save_accounts(accounts):
    with open(ACCOUNTS_FILE, "w", encoding="utf8") as f:
        json.dump(accounts, f, ensure_ascii=False, indent=2)


def _parse_courses(text):
    return [c.strip() for c in str(text).replace("，", ",").split(",") if c.strip()]


# ---------------------------------------------------------------- config.ini 读写
_SEC_RE = re.compile(r"^\s*\[([^\]]+)\]\s*$")
_KV_RE = re.compile(r"^(\s*)([A-Za-z0-9_.\-]+)(\s*=\s*)(.*)$")


def read_config_values():
    """读取 config.ini 为 {section: {key: value}}（不修改原文件）"""
    if not os.path.exists(CONFIG_FILE):
        return {}
    cp = configparser.ConfigParser(strict=False, interpolation=None)
    try:
        cp.read(CONFIG_FILE, encoding="utf8")
    except Exception:
        return {}
    return {sec: dict(cp.items(sec)) for sec in cp.sections()}


def patch_ini_lines(lines, updates):
    """把 updates = {section: {key: value}} 写进 ini 文本行。

    保留原有注释、空行和顺序；已存在的键就地改值，缺的键追加到对应节末尾，
    节不存在则在文件末尾新建。
    """
    remaining = {sec.strip().lower(): dict(kv) for sec, kv in updates.items()}
    out = []
    cur = None

    # 第一遍：替换已存在的键
    for line in lines:
        m = _SEC_RE.match(line)
        if m:
            cur = m.group(1).strip().lower()
            out.append(line)
            continue
        m = _KV_RE.match(line)
        if m and cur in remaining:
            low = m.group(2).strip().lower()
            bucket = remaining[cur]
            hit = next((k for k in bucket if k.lower() == low), None)
            if hit is not None:
                out.append(f"{m.group(2).strip()} = {bucket.pop(hit)}")
                continue
        out.append(line)

    # 记录每个节最后一行（含节头）的位置
    section_last = {}
    cur = None
    for idx, line in enumerate(out):
        m = _SEC_RE.match(line)
        if m:
            cur = m.group(1).strip().lower()
            section_last[cur] = idx
            continue
        stripped = line.strip()
        if cur is not None and stripped and not stripped.startswith((";", "#")):
            section_last[cur] = idx

    insert_at = {}
    for sec, kv in remaining.items():
        if not kv:
            continue
        block = [f"{k} = {v}" for k, v in kv.items()]
        if sec in section_last:
            insert_at.setdefault(section_last[sec], []).extend(block)
        else:
            out.append("")
            out.append(f"[{sec}]")
            out.extend(block)

    for idx in sorted(insert_at, reverse=True):
        out[idx + 1:idx + 1] = insert_at[idx]
    return out


def update_config_file(updates):
    """写回 config.ini（保留注释与顺序；旧文件自动备份为 config.ini.bak）"""
    lines = []
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, encoding="utf8") as f:
            lines = f.read().splitlines()
        try:
            shutil.copy2(CONFIG_FILE, CONFIG_FILE + ".bak")
        except Exception:
            pass
    lines = patch_ini_lines(lines, updates)
    with open(CONFIG_FILE, "w", encoding="utf8") as f:
        f.write("\n".join(lines).rstrip("\n") + "\n")


# ---------------------------------------------------------------- Cookie 辅助
def load_global_cookies():
    if not os.path.exists(COOKIES_FILE):
        return ""
    try:
        with open(COOKIES_FILE, encoding="utf8", errors="ignore") as f:
            return f.read().strip()
    except Exception:
        return ""


def save_global_cookies(text):
    """解析并写入根目录 cookies.txt（旧文件备份为 .bak）；解析失败返回 None"""
    pairs = parse_cookie_text(text)
    if not pairs:
        return None
    if os.path.exists(COOKIES_FILE):
        try:
            os.replace(COOKIES_FILE, COOKIES_FILE + ".bak")
        except Exception:
            pass
    with open(COOKIES_FILE, "w", encoding="utf8") as f:
        f.write(";".join(f"{k}={v}" for k, v in pairs.items()))
    return pairs


def cookie_summary(text):
    """把 cookie 文本解析成一句人话，用于检查显示"""
    pairs = parse_cookie_text(text or "")
    if not pairs:
        return "未解析到 cookie"
    names = ", ".join(list(pairs)[:8]) + ("…" if len(pairs) > 8 else "")
    msg = f"共 {len(pairs)} 条：{names}"
    missing = [k for k in ("JSESSIONID", "_uid", "uf") if k not in pairs]
    if missing:
        msg += f"\n⚠ 缺少常见登录 cookie {missing}（HttpOnly 列要一起复制）"
    return msg


def dialog_paste_text(parent, widget):
    """把剪贴板文本放进 Text 控件"""
    try:
        text = parent.clipboard_get()
    except tk.TclError:
        text = ""
    if not str(text).strip():
        messagebox.showinfo("提示", "剪贴板里没有文本", parent=parent)
        return False
    widget.delete("1.0", "end")
    widget.insert("1.0", str(text).strip())
    return True


def dialog_load_text_file(parent, widget):
    """选择文件并把内容放进 Text 控件"""
    path = filedialog.askopenfilename(parent=parent, title="选择 cookie 文件",
                                      filetypes=[("文本文件", "*.txt"), ("所有文件", "*.*")])
    if not path:
        return False
    try:
        with open(path, encoding="utf8", errors="ignore") as f:
            text = f.read()
    except Exception as exc:
        messagebox.showerror("读取失败", str(exc), parent=parent)
        return False
    widget.delete("1.0", "end")
    widget.insert("1.0", text.strip())
    return True


# ---------------------------------------------------------------- 账号编辑弹窗
class AccountDialog(tk.Toplevel):
    """新增 / 编辑账号"""

    def __init__(self, master, account=None, on_save=None):
        super().__init__(master)
        self.title("编辑账号" if account else "新增账号")
        self.transient(master)
        self.resizable(False, False)
        self.account = dict(account or {})
        self.on_save = on_save

        frm = ttk.Frame(self, padding=14)
        frm.pack(fill="both", expand=True)
        self.vars: dict[str, tk.Variable] = {}
        row = 0

        def add_row(label, key, default="", show=None, hint=None):
            nonlocal row
            ttk.Label(frm, text=label).grid(row=row, column=0, sticky="w", pady=4, padx=(0, 10))
            var = tk.StringVar(value=str(self.account.get(key, default)))
            ent = ttk.Entry(frm, textvariable=var, width=36, show=show or "")
            ent.grid(row=row, column=1, sticky="we", pady=4)
            self.vars[key] = var
            row += 1
            if hint:
                ttk.Label(frm, text=hint, foreground="#666").grid(
                    row=row, column=1, sticky="w", pady=(0, 4))
                row += 1
            return ent

        self.name_entry = add_row("名称 *", "name", hint="用于区分不同账号（英文名即可）")
        add_row("手机号 *", "username")
        add_row("密码 *", "password", show="*")
        add_row("课程ID", "courses", hint="多个用英文逗号分隔，如 268741619,268741620")
        # courses 在 JSON 里是数组，这里转一下
        self.vars["courses"].set(",".join(str(c) for c in (self.account.get("courses") or [])))
        add_row("倍速", "speed", default=2, hint="1~2，最大 2")
        add_row("并发章节数", "jobs", default=2)
        add_row("启动延时(秒)", "start_delay", default=0, hint="多账号启动错开时间")
        add_row("种子作业链接", "homework_seed", hint="没有作业 enc 时填一条作业链接（可选）")

        # ---- Cookie 登录 ----
        self.use_cookie_var = tk.BooleanVar(value=bool(self.account.get("use_cookies")))
        ttk.Checkbutton(frm, text="使用 Cookie 登录（--use-cookies，可免手机号/密码）",
                        variable=self.use_cookie_var).grid(
            row=row, column=0, columnspan=2, sticky="w", pady=(8, 2))
        row += 1

        self.cookie_text = tk.Text(frm, height=4, width=52, wrap="char")
        self.cookie_text.grid(row=row, column=0, columnspan=2, sticky="we", pady=(0, 4))
        if self.account.get("cookies"):
            self.cookie_text.insert("1.0", self.account.get("cookies"))
        row += 1

        ck_btns = ttk.Frame(frm)
        ck_btns.grid(row=row, column=0, columnspan=2, sticky="w", pady=(0, 2))
        row += 1
        ttk.Button(ck_btns, text="从剪贴板粘贴", command=self._paste_cookie).pack(side="left")
        ttk.Button(ck_btns, text="从文件导入…", command=self._import_cookie).pack(side="left", padx=(6, 0))
        ttk.Button(ck_btns, text="解析检查", command=self._check_cookie).pack(side="left", padx=(6, 0))

        ttk.Label(frm, text="留空 = 使用项目根目录 cookies.txt；支持 DevTools 表格 / Netscape / name=value 三种格式",
                  foreground="#666", wraplength=430, justify="left").grid(
            row=row, column=0, columnspan=2, sticky="w", pady=(0, 2))
        row += 1

        # 模式
        ttk.Label(frm, text="模式").grid(row=row, column=0, sticky="w", pady=4, padx=(0, 10))
        self.mode_var = tk.StringVar(
            value=_MODE_LABEL.get(self.account.get("mode", "both"), _MODE_LABEL["both"]))
        ttk.Combobox(frm, textvariable=self.mode_var, state="readonly",
                     values=[label for _, label in MODE_CHOICES], width=34).grid(
            row=row, column=1, sticky="we", pady=4)
        row += 1

        # 勾选项
        self.checks: dict[str, tk.BooleanVar] = {}
        checks_frame = ttk.Frame(frm)
        checks_frame.grid(row=row, column=0, columnspan=2, sticky="w", pady=(8, 4))
        row += 1
        for i, (key, text) in enumerate([
            ("no_cache", "禁用答题缓存"),
            ("redo_finished", "重做已完成章节"),
            ("skip_work", "跳过章节测验"),
            ("homework_submit", "作业自动提交"),
        ]):
            var = tk.BooleanVar(value=bool(self.account.get(key)))
            self.checks[key] = var
            ttk.Checkbutton(checks_frame, text=text, variable=var).grid(
                row=i // 2, column=i % 2, sticky="w", padx=(0, 16), pady=2)

        self.limit_var = tk.StringVar(value=str(self.account.get("homework_limit", "") or ""))
        ttk.Label(frm, text="作业数量上限").grid(row=row, column=0, sticky="w", pady=4, padx=(0, 10))
        ttk.Entry(frm, textvariable=self.limit_var, width=12).grid(row=row, column=1, sticky="w", pady=4)
        row += 1

        btns = ttk.Frame(frm)
        btns.grid(row=row, column=0, columnspan=2, sticky="e", pady=(14, 0))
        ttk.Button(btns, text="取消", command=self.destroy).pack(side="right")
        ttk.Button(btns, text="保存", command=self._save).pack(side="right", padx=(0, 8))

        self.bind("<Escape>", lambda _e: self.destroy())
        self.bind("<Return>", lambda _e: self._save())
        self.name_entry.focus_set()

    # —— Cookie 小按钮
    def _paste_cookie(self):
        if dialog_paste_text(self, self.cookie_text):
            messagebox.showinfo("解析结果", cookie_summary(self.cookie_text.get("1.0", "end")), parent=self)

    def _import_cookie(self):
        if dialog_load_text_file(self, self.cookie_text):
            messagebox.showinfo("解析结果", cookie_summary(self.cookie_text.get("1.0", "end")), parent=self)

    def _check_cookie(self):
        raw = self.cookie_text.get("1.0", "end").strip()
        if raw:
            messagebox.showinfo("解析结果", cookie_summary(raw), parent=self)
        elif os.path.exists(COOKIES_FILE):
            messagebox.showinfo("解析结果", "输入框为空，将使用根目录 cookies.txt：\n"
                                + cookie_summary(load_global_cookies()), parent=self)
        else:
            messagebox.showinfo("解析结果", "输入框为空，根目录也没有 cookies.txt", parent=self)

    def _save(self):
        name = self.vars["name"].get().strip()
        username = self.vars["username"].get().strip()
        pwd = self.vars["password"].get()
        use_cookie = bool(self.use_cookie_var.get())
        raw_cookie = self.cookie_text.get("1.0", "end").strip()
        if not name:
            messagebox.showwarning("提示", "请填写名称", parent=self)
            return
        if use_cookie:
            if not username and not raw_cookie and not os.path.exists(COOKIES_FILE):
                messagebox.showwarning("提示", "Cookie 登录：请填写手机号，或粘贴 Cookie（留空则用根目录 cookies.txt）", parent=self)
                return
            if raw_cookie and not parse_cookie_text(raw_cookie):
                messagebox.showwarning("提示", "没能从 Cookie 文本里解析出内容，请检查复制是否完整", parent=self)
                return
        else:
            if not username:
                messagebox.showwarning("提示", "请填写手机号", parent=self)
                return
            if not pwd:
                messagebox.showwarning("提示", "请填写密码", parent=self)
                return
        try:
            speed = float(self.vars["speed"].get() or 2)
        except ValueError:
            messagebox.showwarning("提示", "倍速需要是数字", parent=self)
            return
        try:
            jobs = int(self.vars["jobs"].get() or 2)
        except ValueError:
            messagebox.showwarning("提示", "并发章节数需要是整数", parent=self)
            return
        try:
            start_delay = int(self.vars["start_delay"].get() or 0)
        except ValueError:
            messagebox.showwarning("提示", "启动延时需要是整数", parent=self)
            return

        entry = dict(self.account)  # 保留未知字段，如 homework_enc
        entry.update({
            "name": name,
            "courses": _parse_courses(self.vars["courses"].get()),
            "mode": _MODE_KEY.get(self.mode_var.get(), "both"),
            "speed": speed,
            "jobs": jobs,
        })
        if username:
            entry["username"] = username
        else:
            entry.pop("username", None)
        if pwd:
            entry["password"] = pwd
        else:
            entry.pop("password", None)

        if use_cookie:
            entry["use_cookies"] = True
            pairs = parse_cookie_text(raw_cookie) if raw_cookie else {}
            if pairs:
                entry["cookies"] = ";".join(f"{k}={v}" for k, v in pairs.items())
            else:
                entry.pop("cookies", None)
        else:
            entry.pop("use_cookies", None)
            entry.pop("cookies", None)

        for key, var in self.checks.items():
            if var.get():
                entry[key] = True
            else:
                entry.pop(key, None)

        limit = self.limit_var.get().strip()
        if limit:
            try:
                entry["homework_limit"] = int(limit)
            except ValueError:
                messagebox.showwarning("提示", "作业数量上限需要是整数", parent=self)
                return
        else:
            entry.pop("homework_limit", None)

        seed = self.vars["homework_seed"].get().strip()
        if seed:
            entry["homework_seed"] = seed
        else:
            entry.pop("homework_seed", None)

        entry["start_delay"] = start_delay
        entry.setdefault("enabled", True)

        self.on_save(entry)
        self.destroy()


# ---------------------------------------------------------------- Cookie 管理弹窗
class CookieDialog(tk.Toplevel):
    """管理项目根目录的 cookies.txt（供 --use-cookies 使用）"""

    def __init__(self, master, on_change=None):
        super().__init__(master)
        self.title("Cookie 管理（cookies.txt）")
        self.transient(master)
        self.resizable(True, True)
        self.on_change = on_change

        frm = ttk.Frame(self, padding=14)
        frm.pack(fill="both", expand=True)

        self.status_var = tk.StringVar()
        ttk.Label(frm, textvariable=self.status_var, justify="left",
                  wraplength=560).pack(anchor="w")

        ttk.Label(frm, text="Cookie 内容（DevTools 表格粘贴 / Netscape / name=value 三种格式均可）：",
                  foreground="#666").pack(anchor="w", pady=(8, 2))
        self.text = tk.Text(frm, height=12, width=72, wrap="char")
        self.text.pack(fill="both", expand=True)

        btns = ttk.Frame(frm)
        btns.pack(fill="x", pady=(10, 0))
        ttk.Button(btns, text="从剪贴板粘贴", command=self._paste).pack(side="left")
        ttk.Button(btns, text="从文件导入…", command=self._import).pack(side="left", padx=(6, 0))
        ttk.Button(btns, text="解析检查", command=self._check).pack(side="left", padx=(6, 0))
        ttk.Button(btns, text="保存为 cookies.txt", command=self._save).pack(side="left", padx=(6, 0))
        ttk.Button(btns, text="清空", command=self._clear).pack(side="left", padx=(6, 0))
        ttk.Button(btns, text="关闭", command=self.destroy).pack(side="right")

        ttk.Label(frm, wraplength=560, justify="left", foreground="#666",
                  text="导出方法：Edge 登录学习通并打开一次课程页 → F12 → Application → "
                       "Cookies → 选 mooc1.xuexitong.com → 表格里 Ctrl+A 全选复制（含 HttpOnly 列）。"
                       "\n保存时旧文件会自动备份为 cookies.txt.bak。").pack(anchor="w", pady=(8, 0))

        self._reload()

    def _reload(self):
        text = load_global_cookies()
        self.text.delete("1.0", "end")
        if text:
            self.text.insert("1.0", text)
            self.status_var.set("当前 cookies.txt：" + cookie_summary(text).replace("\n", "  "))
        else:
            self.status_var.set("当前还没有 cookies.txt")

    def _paste(self):
        dialog_paste_text(self, self.text)

    def _import(self):
        dialog_load_text_file(self, self.text)

    def _check(self):
        raw = self.text.get("1.0", "end").strip()
        messagebox.showinfo("解析结果", cookie_summary(raw) if raw else "输入框为空", parent=self)

    def _clear(self):
        self.text.delete("1.0", "end")

    def _save(self):
        raw = self.text.get("1.0", "end").strip()
        if not raw:
            messagebox.showinfo("提示", "请先粘贴或导入 cookie 内容", parent=self)
            return
        pairs = save_global_cookies(raw)
        if not pairs:
            messagebox.showwarning("提示", "没能解析出 cookie，请检查复制是否完整", parent=self)
            return
        self._reload()
        messagebox.showinfo("已保存", f"已写入 cookies.txt（{len(pairs)} 条）", parent=self)
        if self.on_change:
            self.on_change()


# ---------------------------------------------------------------- 设置页（config.ini）
SETTINGS_GROUPS = [
    ("通用设置 [common]", None, [
        ("common", "use_cookies", "使用 Cookie 登录（use_cookies）", "bool"),
        ("common", "username", "手机号（username）", "entry"),
        ("common", "password", "密码（password）", "password"),
        ("common", "course_list", "课程ID列表（course_list）", "entry"),
        ("common", "speed", "视频倍速（speed，最大 2）", "entry"),
        ("common", "jobs", "并发章节数（jobs）", "entry"),
        ("common", "notopen_action", "遇到关闭任务点（notopen_action）", "choice:retry,ask,continue"),
        ("common", "skip_work", "跳过章节测验（skip_work）", "bool"),
    ]),
    ("题库 · 通用 [tiku]",
     "provider 可选：TikuYanxi / TikuLike / TikuAdapter / AI / SiliconFlow / TikuGo，可用英文逗号组合多个作回退", [
        ("tiku", "provider", "题库来源（provider）", "entry"),
        ("tiku", "submit", "自动提交答案（submit）", "bool"),
        ("tiku", "cover_rate", "最低覆盖率（cover_rate，0~1）", "entry"),
        ("tiku", "delay", "查题间隔秒（delay）", "entry"),
        ("tiku", "check_llm_connection", "启动时检查大模型连接（check_llm_connection）", "bool"),
        ("tiku", "tokens", "题库 Token（tokens，逗号分隔）", "entry"),
        ("tiku", "true_list", "判断题-正确（true_list）", "entry"),
        ("tiku", "false_list", "判断题-错误（false_list）", "entry"),
    ]),
    ("题库 · 大模型 [tiku]", "使用 provider=AI 或 SiliconFlow 时填写", [
        ("tiku", "endpoint", "API 地址（endpoint）", "entry"),
        ("tiku", "key", "API Key（key）", "password"),
        ("tiku", "model", "模型名（model）", "entry"),
        ("tiku", "min_interval_seconds", "请求最小间隔秒（min_interval_seconds）", "entry"),
        ("tiku", "http_proxy", "代理（http_proxy）", "entry"),
        ("tiku", "siliconflow_key", "硅基流动 Key（siliconflow_key）", "password"),
        ("tiku", "siliconflow_model", "硅基流动模型（siliconflow_model）", "entry"),
        ("tiku", "siliconflow_endpoint", "硅基流动地址（siliconflow_endpoint）", "entry"),
    ]),
    ("题库 · LIKE / GO / TikuAdapter [tiku]", "使用前先在上面的 provider 里加上对应名称", [
        ("tiku", "url", "TikuAdapter 地址（url）", "entry"),
        ("tiku", "likeapi_search", "LIKE 联网搜索（likeapi_search）", "bool"),
        ("tiku", "likeapi_vision", "LIKE 视觉能力（likeapi_vision）", "bool"),
        ("tiku", "likeapi_model", "LIKE 模型（likeapi_model）", "entry"),
        ("tiku", "likeapi_retry", "LIKE 自动重试（likeapi_retry）", "bool"),
        ("tiku", "likeapi_retry_times", "LIKE 重试次数（likeapi_retry_times）", "entry"),
        ("tiku", "go_authorization", "GO题 Token（go_authorization）", "entry"),
        ("tiku", "go_min_interval", "GO题最小间隔（go_min_interval）", "entry"),
        ("tiku", "go_retry_times", "GO题重试次数（go_retry_times）", "entry"),
        ("tiku", "go_retry_backoff", "GO题退避基数（go_retry_backoff）", "entry"),
    ]),
    ("通知 [notification]", None, [
        ("notification", "provider", "推送方式（provider）", "choice:ServerChan,Qmsg,Bark,Telegram"),
        ("notification", "url", "推送地址（url）", "entry"),
        ("notification", "tg_chat_id", "Telegram chat_id（tg_chat_id）", "entry"),
    ]),
    ("其他 [answer] / [asr]", None, [
        ("answer", "math_format", "公式渲染为 SVG（math_format）", "bool"),
        ("asr", "engine", "语音转写引擎（asr.engine）", "choice:local,remote,off"),
        ("asr", "model", "Whisper 模型（asr.model）", "entry"),
    ]),
]

NUMERIC_KEYS = {"speed", "jobs", "cover_rate", "delay", "min_interval_seconds",
                "likeapi_retry_times", "go_min_interval", "go_retry_times", "go_retry_backoff"}


class SettingsTab(ttk.Frame):
    """config.ini 选项页：直接编辑并写回，保留原文件注释与顺序"""

    def __init__(self, master, on_status=None, ui_font=UI_FONT):
        super().__init__(master, padding=(12, 10, 12, 8))
        self.on_status = on_status or (lambda _msg: None)
        self.vars: dict[tuple[str, str], tk.Variable] = {}
        self.kinds: dict[tuple[str, str], str] = {}
        self.secret_entries: list[ttk.Entry] = []

        top = ttk.Frame(self)
        top.pack(fill="x", pady=(0, 8))
        ttk.Label(top, text="config.ini 选项", font=(ui_font, 12, "bold")).pack(side="left")
        ttk.Label(top, text="  保存后直接写回 config.ini（保留注释，旧文件备份为 .bak）",
                  foreground="#666").pack(side="left", padx=(6, 0), pady=(4, 0))
        ttk.Button(top, text="保存设置", command=self.save).pack(side="right")
        ttk.Button(top, text="重新加载", command=lambda: self.reload()).pack(side="right", padx=(0, 6))
        self.show_secret = tk.BooleanVar(value=False)
        ttk.Checkbutton(top, text="显示敏感内容", variable=self.show_secret,
                        command=self._toggle_secret).pack(side="right", padx=(0, 12))

        wrap = ttk.Frame(self)
        wrap.pack(fill="both", expand=True)
        canvas = tk.Canvas(wrap, highlightthickness=0)
        vsb = ttk.Scrollbar(wrap, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        inner = ttk.Frame(canvas)
        win = canvas.create_window((0, 0), window=inner, anchor="nw")
        inner.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(win, width=e.width))

        def _on_wheel(event):
            canvas.yview_scroll(int(-event.delta / 120), "units")

        canvas.bind("<Enter>", lambda _e: canvas.bind_all("<MouseWheel>", _on_wheel))
        canvas.bind("<Leave>", lambda _e: canvas.unbind_all("<MouseWheel>"))

        for title, hint, fields in SETTINGS_GROUPS:
            box = ttk.LabelFrame(inner, text=title, padding=(12, 8))
            box.pack(fill="x", pady=(0, 10), padx=2)
            r = 0
            if hint:
                ttk.Label(box, text=hint, foreground="#666", wraplength=820,
                          justify="left").grid(row=r, column=0, columnspan=2, sticky="w", pady=(0, 6))
                r += 1
            for section, key, label, kind in fields:
                self.kinds[(section, key)] = kind
                if kind == "bool":
                    var = tk.BooleanVar(value=False)
                    ttk.Checkbutton(box, text=label, variable=var).grid(
                        row=r, column=0, columnspan=2, sticky="w", pady=3)
                else:
                    ttk.Label(box, text=label).grid(row=r, column=0, sticky="w", pady=3, padx=(0, 10))
                    var = tk.StringVar(value="")
                    if kind.startswith("choice:"):
                        choices = kind.split(":", 1)[1].split(",")
                        ttk.Combobox(box, textvariable=var, values=choices, width=34).grid(
                            row=r, column=1, sticky="w", pady=3)
                    else:
                        ent = ttk.Entry(box, textvariable=var, width=46, show="*" if kind == "password" else "")
                        ent.grid(row=r, column=1, sticky="we", pady=3)
                        if kind == "password":
                            self.secret_entries.append(ent)
                self.vars[(section, key)] = var
                r += 1

        self.reload(silent=True)

    def _toggle_secret(self):
        show = "" if self.show_secret.get() else "*"
        for ent in self.secret_entries:
            ent.configure(show=show)

    def reload(self, silent=False):
        """从 config.ini 读取当前值填进表单"""
        values = read_config_values()
        for (sec, key), var in self.vars.items():
            kind = self.kinds[(sec, key)]
            raw = values.get(sec, {}).get(key, "")
            if kind == "bool":
                var.set(str(raw).strip().lower() in ("1", "true", "yes", "y", "on"))
            else:
                var.set(str(raw))
        if not silent:
            self.on_status("已从 config.ini 重新加载")

    def save(self):
        updates: dict[str, dict[str, str]] = {}
        for (sec, key), var in self.vars.items():
            kind = self.kinds[(sec, key)]
            if kind == "bool":
                val = "true" if var.get() else "false"
            else:
                val = str(var.get()).strip()
                if key in NUMERIC_KEYS and val:
                    try:
                        float(val)
                    except ValueError:
                        messagebox.showwarning("提示", f"{key} 需要是数字，当前填的是：{val!r}", parent=self)
                        return
            updates.setdefault(sec, {})[key] = val
        try:
            update_config_file(updates)
        except Exception as exc:
            messagebox.showerror("保存失败", f"写入 config.ini 失败：\n{exc}", parent=self)
            return
        self.on_status("已保存 config.ini（下次运行生效）")
        messagebox.showinfo("已保存", "已写入 config.ini。\n正在运行的任务不受影响，下次运行生效。", parent=self)


# ---------------------------------------------------------------- 主窗口
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self._set_icon()
        self.title("Spring-Superstar 控制台")
        self.geometry("1120x740")
        self.minsize(920, 600)

        self.accounts = load_accounts()
        self.proc: subprocess.Popen | None = None
        self.log_queue: queue.Queue = queue.Queue()

        self._init_fonts()
        self._build_ui()
        self.refresh_list()
        self._poll_queue()

        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ---------------- 界面
    def _set_icon(self):
        """窗口/任务栏/Alt+Tab 图标：优先用 images/logo.ico，没有再用 logo.png"""
        try:
            ico = appenv.find_resource("images", "logo.ico")
            if os.path.exists(ico):
                self.iconbitmap(default=ico)
                return
        except Exception:
            pass
        try:
            p = appenv.find_resource("images", "logo.png")
            if os.path.exists(p):
                self._icon_img = tk.PhotoImage(file=p)
                self.iconphoto(True, self._icon_img)
        except Exception:
            pass

    def _init_fonts(self):
        families = set(tkfont.families())
        self.ui_font = UI_FONT if UI_FONT in families else "TkDefaultFont"
        self.log_font = tkfont.Font(family=self.ui_font, size=10)
        style = ttk.Style(self)
        try:
            style.theme_use("vista")
        except Exception:
            pass
        style.configure(".", font=(self.ui_font, 10))
        style.configure("Treeview", rowheight=26)

    def _build_ui(self):
        # 标签页：控制台 / 设置
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True)
        tab_main = ttk.Frame(self.notebook)
        tab_settings = ttk.Frame(self.notebook)
        self.notebook.add(tab_main, text="  控制台  ")
        self.notebook.add(tab_settings, text="  设置 config.ini  ")

        # 顶部标题
        header = ttk.Frame(tab_main, padding=(12, 10, 12, 4))
        header.pack(fill="x")
        ttk.Label(header, text="Spring-Superstar 控制台",
                  font=(self.ui_font, 15, "bold")).pack(side="left")
        ttk.Label(header, text="  （账号管理 + 一键运行 + 实时日志）",
                  foreground="#666").pack(side="left", padx=(4, 0), pady=(6, 0))

        # 主体：左侧账号列表，右侧日志
        body = ttk.PanedWindow(tab_main, orient="horizontal")
        body.pack(fill="both", expand=True, padx=12, pady=(4, 8))

        # —— 左侧：账号区
        left = ttk.LabelFrame(body, text="账号列表（accounts.json）", padding=8)
        body.add(left, weight=2)

        tree_wrap = ttk.Frame(left)
        tree_wrap.pack(fill="both", expand=True)
        cols = ("name", "state", "username", "mode", "courses")
        self.tree = ttk.Treeview(tree_wrap, columns=cols, show="headings",
                                 selectmode="extended", height=10)
        for cid, text, width in [
            ("name", "名称", 110),
            ("state", "状态", 56),
            ("username", "账号", 120),
            ("mode", "模式", 84),
            ("courses", "课程", 160),
        ]:
            self.tree.heading(cid, text=text)
            self.tree.column(cid, width=width, anchor="w", stretch=(cid == "courses"))
        vsb = ttk.Scrollbar(tree_wrap, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")
        self.tree.bind("<Double-1>", lambda _e: self.edit_account())

        # 账号操作按钮
        ops = ttk.Frame(left)
        ops.pack(fill="x", pady=(8, 0))
        ttk.Button(ops, text="新增", width=8, command=self.add_account).pack(side="left")
        ttk.Button(ops, text="编辑", width=8, command=self.edit_account).pack(side="left", padx=(6, 0))
        ttk.Button(ops, text="删除", width=8, command=self.delete_account).pack(side="left", padx=(6, 0))
        ttk.Button(ops, text="启用/停用", width=10, command=self.toggle_account).pack(side="left", padx=(6, 0))
        ttk.Button(ops, text="刷新", width=8, command=self.reload_accounts).pack(side="left", padx=(6, 0))

        # 运行控制
        run_bar = ttk.Frame(left)
        run_bar.pack(fill="x", pady=(10, 0))
        self.btn_run_sel = ttk.Button(run_bar, text="▶ 运行选中账号", command=self.run_selected)
        self.btn_run_sel.pack(side="left")
        self.btn_run_all = ttk.Button(run_bar, text="▶ 运行全部启用", command=self.run_all)
        self.btn_run_all.pack(side="left", padx=(6, 0))
        self.btn_stop = ttk.Button(run_bar, text="■ 停止", command=self.stop_run, state="disabled")
        self.btn_stop.pack(side="left", padx=(6, 0))

        tools = ttk.Frame(left)
        tools.pack(fill="x", pady=(6, 0))
        ttk.Button(tools, text="⚙ 设置", command=self.show_settings).pack(side="left")
        ttk.Button(tools, text="打开 config.ini", command=self._open_config).pack(side="left", padx=(6, 0))
        ttk.Button(tools, text="打开 runs 目录", command=self._open_runs).pack(side="left", padx=(6, 0))
        ttk.Button(tools, text="Cookie 管理…", command=self.open_cookie_manager).pack(side="left", padx=(6, 0))

        # —— 右侧：日志区
        right = ttk.LabelFrame(body, text="运行日志", padding=8)
        body.add(right, weight=3)

        log_wrap = ttk.Frame(right)
        log_wrap.pack(fill="both", expand=True)
        self.log_text = tk.Text(log_wrap, wrap="word", state="disabled",
                                font=self.log_font, bg="#1e1e1e", fg="#d4d4d4",
                                insertbackground="#ffffff", relief="flat", padx=8, pady=6)
        log_vsb = ttk.Scrollbar(log_wrap, orient="vertical", command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=log_vsb.set)
        self.log_text.pack(side="left", fill="both", expand=True)
        log_vsb.pack(side="right", fill="y")

        # 日志配色
        self.log_text.tag_configure("info", foreground="#d4d4d4")
        self.log_text.tag_configure("ok", foreground="#6cc644")
        self.log_text.tag_configure("warn", foreground="#d7a600")
        self.log_text.tag_configure("err", foreground="#f14c4c")
        self.log_text.tag_configure("head", foreground="#4fc1ff")

        log_ops = ttk.Frame(right)
        log_ops.pack(fill="x", pady=(8, 0))
        ttk.Button(log_ops, text="清空日志", width=10, command=self.clear_log).pack(side="left")
        ttk.Button(log_ops, text="复制全部日志", width=14, command=self.copy_log).pack(side="left", padx=(6, 0))

        # 底部状态栏
        self.status_var = tk.StringVar(value="就绪")
        status = ttk.Frame(self, padding=(12, 0, 12, 8))
        status.pack(fill="x")
        ttk.Label(status, textvariable=self.status_var, foreground="#333").pack(side="left")
        self.acct_count_var = tk.StringVar(value="")
        ttk.Label(status, textvariable=self.acct_count_var, foreground="#666").pack(side="right")

        # 设置页（config.ini）
        self.settings_tab = SettingsTab(tab_settings,
                                        on_status=lambda msg: self.status_var.set(msg),
                                        ui_font=self.ui_font)
        self.settings_tab.pack(fill="both", expand=True)

    # ---------------- 列表渲染
    def refresh_list(self):
        selected_names = set()
        for iid in self.tree.selection():
            vals = self.tree.item(iid, "values")
            if vals:
                selected_names.add(vals[0])

        for iid in self.tree.get_children():
            self.tree.delete(iid)

        for idx, a in enumerate(self.accounts):
            name = a.get("name") or a.get("username", "")
            enabled = a.get("enabled", True)
            extra = []
            if a.get("use_cookies"):
                extra.append("cookie")
            if a.get("no_cache"):
                extra.append("no-cache")
            if a.get("homework_submit"):
                extra.append("作业提交")
            if a.get("homework_enc"):
                extra.append(f"enc×{len(a['homework_enc'])}")
            if a.get("homework_seed"):
                extra.append("有seed")
            courses = ",".join(str(c) for c in (a.get("courses") or [])) or "未设置"
            if extra:
                courses += "  [" + " ".join(extra) + "]"
            self.tree.insert("", "end", iid=str(idx), values=(
                name,
                "启用" if enabled else "停用",
                a.get("username") or "（cookie 登录）",
                a.get("mode", "both"),
                courses,
            ))

        # 恢复选中
        restored = False
        for iid in self.tree.get_children():
            if self.tree.item(iid, "values")[0] in selected_names:
                self.tree.selection_add(iid)
                restored = True
        if not restored and self.tree.get_children():
            self.tree.selection_set(self.tree.get_children()[0])

        enabled_count = sum(1 for a in self.accounts if a.get("enabled", True))
        self.acct_count_var.set(f"共 {len(self.accounts)} 个账号，启用 {enabled_count} 个")

    def reload_accounts(self):
        self.accounts = load_accounts()
        self.refresh_list()
        self.status_var.set("已重新加载 accounts.json")

    def _selected_indices(self):
        idxs = []
        for iid in self.tree.selection():
            if iid.isdigit():
                idxs.append(int(iid))
        return sorted(i for i in idxs if i < len(self.accounts))

    def _save(self):
        try:
            save_accounts(self.accounts)
        except Exception as exc:
            messagebox.showerror("保存失败", f"写入 accounts.json 失败：\n{exc}")

    # ---------------- 账号操作
    def add_account(self):
        def on_save(entry):
            if any(a.get("name") == entry["name"] for a in self.accounts):
                messagebox.showwarning("提示", f"账号名 {entry['name']} 已存在，请换一个名称")
                return
            self.accounts.append(entry)
            self._save()
            self.refresh_list()
            self.status_var.set(f"已新增账号 {entry['name']}")

        AccountDialog(self, account=None, on_save=on_save)

    def edit_account(self):
        idxs = self._selected_indices()
        if not idxs:
            messagebox.showinfo("提示", "请先在列表里选一个账号")
            return
        # 双击/按钮都用第一个选中的
        idx = self.tree.focus()
        if idx and idx.isdigit() and int(idx) < len(self.accounts):
            idx = int(idx)
        else:
            idx = idxs[0]
        account = self.accounts[idx]

        def on_save(entry):
            if entry["name"] != account.get("name") and \
                    any(a.get("name") == entry["name"] for a in self.accounts):
                messagebox.showwarning("提示", f"账号名 {entry['name']} 已存在")
                return
            self.accounts[idx] = entry
            self._save()
            self.refresh_list()
            self.status_var.set(f"已保存账号 {entry['name']}")

        AccountDialog(self, account=account, on_save=on_save)

    def delete_account(self):
        idxs = self._selected_indices()
        if not idxs:
            messagebox.showinfo("提示", "请先选中要删除的账号")
            return
        names = [self.accounts[i].get("name", "") for i in idxs]
        if not messagebox.askyesno("确认删除", "确认删除以下账号？\n\n" + "\n".join(names)):
            return
        for i in sorted(idxs, reverse=True):
            del self.accounts[i]
        self._save()
        self.refresh_list()
        self.status_var.set("已删除：" + "、".join(names))

    def toggle_account(self):
        idxs = self._selected_indices()
        if not idxs:
            messagebox.showinfo("提示", "请先选中要启用/停用的账号")
            return
        for i in idxs:
            self.accounts[i]["enabled"] = not self.accounts[i].get("enabled", True)
        self._save()
        self.refresh_list()
        self.status_var.set("已切换启用/停用状态")

    # ---------------- 运行控制
    def _set_running(self, running: bool):
        state = "disabled" if running else "normal"
        self.btn_run_sel.configure(state=state)
        self.btn_run_all.configure(state=state)
        self.btn_stop.configure(state="normal" if running else "disabled")

    def run_all(self):
        accounts = [a for a in self.accounts if a.get("enabled", True)]
        if not accounts:
            messagebox.showinfo("提示", "没有启用的账号，请先新增或启用账号")
            return
        if not appenv.FROZEN and not os.path.exists(MULTI_RUN):
            messagebox.showerror("错误", f"找不到 {MULTI_RUN}")
            return
        self._start([])

    def run_selected(self):
        idxs = self._selected_indices()
        if not idxs:
            messagebox.showinfo("提示", "请先在列表里选中账号（可按住 Ctrl 多选）")
            return
        names = []
        disabled = []
        for i in idxs:
            a = self.accounts[i]
            name = a.get("name") or a.get("username")
            if not a.get("enabled", True):
                disabled.append(name)
                continue
            names.append(name)
        if not names:
            messagebox.showinfo("提示", "选中的账号都是停用状态，请先启用")
            return
        if disabled:
            messagebox.showinfo("提示", "以下停用账号会被跳过：\n" + "\n".join(disabled))
        self._start(names)

    def _start(self, names):
        if self.proc is not None:
            messagebox.showinfo("提示", "已有任务在运行中，请先停止")
            return
        # Cookie 登录账号：既没自己的 cookie、根目录也没有 cookies.txt 时提醒
        if names:
            targets = [a for a in self.accounts if a.get("name") in names]
        else:
            targets = [a for a in self.accounts if a.get("enabled", True)]
        no_cookie = [a.get("name") for a in targets
                     if a.get("use_cookies") and not (a.get("cookies") or "").strip()
                     and not os.path.exists(COOKIES_FILE)]
        if no_cookie:
            messagebox.showinfo("提示", "以下账号用 Cookie 登录，但没填自己的 Cookie，"
                                "根目录也没有 cookies.txt：\n" + "\n".join(map(str, no_cookie)))
        cmd = appenv.subprocess_cmd("multi_run.py",
                                    ["--accounts", ACCOUNTS_FILE, "--yes", "--no-split"])
        if names:
            cmd += ["--only", ",".join(names)]

        env = dict(os.environ)
        env.update({
            "PYTHONUTF8": "1",
            "PYTHONIOENCODING": "utf-8",
            "PYTHONUNBUFFERED": "1",
            "TQDM_DISABLE": "1",
            "SUPERSTAR_NONINTERACTIVE": "1",
            "SUPERSTAR_SPLIT": "0",
        })
        kwargs = dict(cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                      text=True, encoding="utf-8", errors="replace", bufsize=1, env=env)
        if os.name == "nt":
            kwargs["creationflags"] = 0x08000000  # CREATE_NO_WINDOW

        try:
            self.proc = subprocess.Popen(cmd, **kwargs)
        except Exception as exc:
            self.proc = None
            messagebox.showerror("启动失败", f"启动运行失败：\n{exc}")
            return

        self._set_running(True)
        target = "全部启用账号" if not names else "、".join(names)
        self.status_var.set(f"运行中… 目标：{target}")
        self.append_log(f"===== {self._now()} 开始运行：{target} =====", "head")
        threading.Thread(target=self._reader, args=(self.proc,), daemon=True).start()

    def _reader(self, proc):
        try:
            for raw in proc.stdout:
                line = _ANSI_RE.sub("", raw).rstrip("\r\n")
                self.log_queue.put(line)
        except Exception:
            pass
        finally:
            rc = proc.wait()
            self.log_queue.put(("__EXIT__", rc))

    def stop_run(self):
        if self.proc is None:
            return
        if not messagebox.askyesno("停止运行", "确认停止当前正在运行的账号任务？"):
            return
        self.status_var.set("正在停止…")
        self.append_log(f"===== {self._now()} 用户请求停止 =====", "warn")
        pid = self.proc.pid
        try:
            if os.name == "nt":
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            else:
                self.proc.terminate()
        except Exception as exc:
            self.append_log(f"停止失败：{exc}", "err")

    def _on_exit(self, rc):
        self.proc = None
        self._set_running(False)
        self.append_log(f"===== {self._now()} 运行结束（exit={rc}）=====",
                        "ok" if rc == 0 else "err")
        self.status_var.set(f"运行结束（exit={rc}）")

    # ---------------- 日志
    def append_log(self, line, tag=None):
        if tag is None:
            if any(k in line for k in ("失败", "错误", "异常", "Traceback", "未通过")):
                tag = "err"
            elif any(k in line for k in ("完成", "成功", "全部步骤成功")):
                tag = "ok"
            elif any(k in line for k in ("警告", "重试", "中断")):
                tag = "warn"
            elif line.startswith("=====") or "汇总" in line:
                tag = "head"
            else:
                tag = "info"

        self.log_text.configure(state="normal")
        self.log_text.insert("end", line + "\n", tag)
        # 限制日志长度，避免越跑越卡
        line_count = int(self.log_text.index("end-1c").split(".")[0])
        if line_count > MAX_LOG_LINES:
            self.log_text.delete("1.0", f"{line_count - MAX_LOG_LINES}.0")
        self.log_text.configure(state="disabled")
        self.log_text.see("end")

    def clear_log(self):
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")

    def copy_log(self):
        text = self.log_text.get("1.0", "end-1c")
        self.clipboard_clear()
        self.clipboard_append(text)
        self.status_var.set("已复制全部日志到剪贴板")

    def _poll_queue(self):
        try:
            while True:
                item = self.log_queue.get_nowait()
                if isinstance(item, tuple) and item and item[0] == "__EXIT__":
                    self._on_exit(item[1])
                else:
                    self.append_log(item)
        except queue.Empty:
            pass
        self.after(100, self._poll_queue)

    # ---------------- 杂项
    @staticmethod
    def _now():
        return time.strftime("%H:%M:%S")

    def _open_config(self):
        if os.path.exists(CONFIG_FILE):
            os.startfile(CONFIG_FILE)  # type: ignore[attr-defined]
        else:
            messagebox.showinfo("提示", "还没有 config.ini，请先复制 config_template.ini")

    def show_settings(self):
        self.notebook.select(1)

    def open_cookie_manager(self):
        CookieDialog(self, on_change=lambda: self.status_var.set("cookies.txt 已更新"))

    def _open_runs(self):
        os.makedirs(RUNS_DIR, exist_ok=True)
        os.startfile(RUNS_DIR)  # type: ignore[attr-defined]

    def _on_close(self):
        if self.proc is not None:
            if not messagebox.askyesno("退出", "任务正在运行，确认退出并停止所有账号？"):
                return
            try:
                if os.name == "nt":
                    subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.proc.pid)],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                else:
                    self.proc.terminate()
            except Exception:
                pass
        self.destroy()


def main():
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    # 打包后的 Windows 客户端：双击启动时藏掉控制台，首次运行自动生成 config.ini
    appenv.hide_own_console()
    appenv.ensure_config()
    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()
