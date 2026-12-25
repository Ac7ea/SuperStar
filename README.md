<p align="center">
  <img src="images/logo.png" alt="Logo" width="156" height="156">
  <h2 align="center" style="font-weight: 600">Spring-Superstar</h2>
  <p align="center">
    学习通 / 超星 自动刷课 · Windows 桌面客户端版
  </p>
</p>

## 功能

- 章节任务：视频（自选倍速）、文档、阅读、直播回放
- 章节测验 / 前测自动答题：支持选项乱序（`randomOptions`）映射、图片题多模态识别、主观题 / LaTeX 公式渲染
- 作业：列表翻页、未交 / 待重做批量作答、计算题与简答题
- 听力 / 音频视频题：自动下载并由本地 Whisper 转写后作答（可选）
- 多账号独立目录并发运行，各自独立的日志 / 缓存 / cookie
- 断网自动重试；全部完成或出错时可推送（ServerChan / Qmsg / Bark / Telegram）
- 登录方式：手机号 + 密码 / Cookie / 机构账号（浏览器内过点选验证码）

## Windows 客户端（推荐）

**不用装 Python**：下载 Release 里的 `SuperStar-win64.zip`，解压后双击 `SuperStar.exe`。

- **控制台**：账号管理（密码 / Cookie 登录）、`▶ 运行选中账号` / `▶ 运行全部启用`、`■ 停止`、实时彩色日志
- **设置页**：`config.ini` 常用项做成了表单（通用 / 题库 / 大模型 / 通知 / 语音转写），保存直接写回原文件
- **首次运行**会在 exe 旁边自动生成 `config.ini`
- 用户数据都在 exe 同级目录，不打进包：`config.ini`、`accounts.json`、`cookies.txt`、`runs\`；升级只需替换 `SuperStar.exe` 和 `_internal\`
- **命令行**：`SuperStar.exe --run main -u 手机号 -p 密码 -l 课程ID`（`--run` 支持 `main / multi_run / do_homework / org_login / cookies_import / accounts`）
- 打包版不含 `playwright`（机构账号登录）与 `faster-whisper`（听力题转写），需要请用源码方式运行

### 自行构建

```bat
install.bat      :: 建 .venv 并安装依赖（源码方式运行用）
build.bat        :: PyInstaller 打包 → dist\SuperStar\SuperStar.exe
```

CI 见 `.github/workflows/build-windows.yml`：push 到 `main` 只构建并上传 Artifact；推送 `v*` tag 会自动构建并发布到 Releases。

### 源码方式

```bat
gui.bat                                   :: 打开图形界面（和客户端同一套界面）
run.bat -u 手机号 -p 密码 -l 课程ID        :: 命令行直接跑
```

更多用法（多账号、作业、Cookie 登录、常用参数等）见 [`本地运行说明.md`](本地运行说明.md)。

## 配置要点（`config.ini`）

| 配置 | 作用 |
| --- | --- |
| `[tiku] provider` | 题库：`TikuYanxi` / `TikuGo` / `TikuLike` / `TikuAdapter` / `AI` / `SiliconFlow`，可用逗号串成回退链 |
| `[tiku] submit` / `cover_rate` | 章节测验是否提交、最低题库覆盖率（低于该值只保存不提交） |
| `[tiku] tokens` | 言溪 / LIKE 题库的 Token |
| `[tiku] endpoint / key / model` | 大模型答题（OpenAI 兼容接口；图片题建议用多模态模型） |
| `[notification]` | 完成 / 出错推送：`ServerChan` / `Qmsg` / `Bark` / `Telegram` |
| `[common] speed` / `jobs` | 视频倍速（≤2，遇到防作弊课程请改 1） / 并发章节数 |

这些在客户端的「设置 config.ini」页里都有中文字段说明，直接改、直接保存即可。

## 常见问题

**登录成功但课程列表是 0？**
账号开启了二次验证。可在学习通安全中心关闭登录保护，或浏览器登录后导出 Cookie，用 Cookie 登录。

**视频看到 100% 仍不通过？**
该课程可能开了防作弊（禁止倍速 / 要求实际观看时长 / 人脸抓拍）。把倍速改成 1 再试，或到网页上检查该视频状态。

**章节测验分数很低 / 没有提交？**
`cover_rate` 太高会导致题库答不全时不提交，可降到 0.6 ~ 0.8；旧版本选项乱序问题已修复，可用 `--redo-finished` 重做已完成章节。

**作业提示缺少课程 enc？**
用任意一条作业链接当种子跑一次（`--seed <链接> --submit`）即可自动缓存；没有作业的课程，把账号模式改成「仅章节任务」。

**关闭窗口后后台还在跑？**
运行中关闭窗口会先确认并结束所有子进程；若仍有残留，可在任务管理器结束 `SuperStar.exe`。

## 免责声明

本项目仅供学习娱乐使用，切勿用于倒卖、售卖、二次传播等不被允许的违法违规行为。若出现以上行为，与本项目无关。使用本项目即默认已遵守该条款。

## 致谢

- 灵感来源 & 早期实现：[Samueli924/chaoxing](https://github.com/Samueli924/chaoxing)
- 原仓库 **Spring-Superstar** 的作者 **小春子** 与维护者 **ZemuZzz**，感谢他们的刷课核心以及题库 / 作业 / 多账号等实现
- 本分支在上面的基础上做了 Windows 客户端化：图形界面、Cookie 登录、设置页、PyInstaller 打包与 CI 发布
