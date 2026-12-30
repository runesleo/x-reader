# x-reader

[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Stars](https://img.shields.io/github/stars/runesleo/x-reader?style=social)](https://github.com/runesleo/x-reader/stargazers)
[![Listed on mcpservers.org](https://mcpservers.org/badge.svg)](https://mcpservers.org/servers/runesleo/x-reader)
[![runesleo/x-reader MCP server](https://glama.ai/mcp/servers/runesleo/x-reader/badges/score.svg)](https://glama.ai/mcp/servers/runesleo/x-reader)

[English](./README.md)

**丢一个链接给你的 AI，拿到原文——并清楚知道哪些没读到。**

x-reader 能读取 X/Twitter 帖子（含附带视频）、YouTube、Bilibili、播客、网页文章、微信公众号、小红书、Telegram、RSS 和开放网页，整理成 AI 可以直接使用的结构化原文。如果有一层没读到——没看的视频、登录墙、付费墙试读——它会标成 **PARTIAL**、**FAIL** 或 **UNKNOWN**，不会假装已经读完。

<p align="center"><img src="assets/x-reader-hero-demo.gif" alt="粘贴一条带视频的 X 帖子，x-reader 返回帖子正文，并把没读到的部分标为 PARTIAL" width="820"></p>

**[▶ 网页版直接试用，无需安装](https://xreader.leolabs.me/app?utm_source=github_readme)** · **[产品介绍](https://xreader.leolabs.me/zh?utm_source=github_readme)**

想把读到的原文用于 X 选题、起草和审核？[查看 AI 工作流模板与远程代搭](https://leolabs.me/workflows?utm_source=github&utm_medium=readme&utm_campaign=x-reader) · 微信 LeolabsAI，备注「x-reader」。

### 为什么用它

- **一个读取层覆盖 10+ 平台**：不用给每个 Agent 工作流单独接爬虫。
- **读原文，不读摘要**：搜索摘要不等于原文，帖子配文不等于附带视频，视频简介不等于字幕。
- **每次读取都有证据状态**：`PASS` / `PARTIAL` / `FAIL` / `UNKNOWN`，让 AI 知道哪些结论站得住。
- **在你自己的电脑上运行**：Agent Skill、命令行和 MCP server，无遥测；网页版是独立的免登录服务，只读公开链接。

## Evidence Receipt 网页工具

公开 Beta 已上线：**[中文介绍](https://xreader.leolabs.me/zh) · [English](https://xreader.leolabs.me/en) · [打开工具](https://xreader.leolabs.me/app)**，面向公开 X、YouTube 和普通网页 URL。粘贴链接后，它直接返回与 x-reader 相同的四种证据状态：`PASS`、`PARTIAL`、`FAIL`、`UNKNOWN`。结果可以复制为可读收据或 JSON，也可以分享；任何分享都不会把缺失证据包装成成功。

本地运行使用 `x-reader-web`，也可以直接使用上面的 Hosted Beta。详见 [Evidence Receipt](./docs/EVIDENCE_RECEIPT.md)、[分发方案](./docs/DISTRIBUTION.md) 和 [公开 Beta 发布门](./docs/PUBLIC_BETA_GATE.md)。

## 一步装好

把下面这句话粘给你的 AI（Claude Code、Codex、Cursor 等）：

> 按照 https://github.com/runesleo/x-reader/blob/main/install.md 的官方说明，在这台电脑上安装 x-reader。

它会自己装好 skill 和命令行工具，跑一遍只读的 `x-reader doctor` 自检，再陪你读第一个链接。它照着做的步骤写在 [install.md](./install.md)；想手动装，看下面。

然后丢一个链接，说：*「读一下原文，告诉我你实际读到了什么、还缺什么。」*

## 作为插件安装

插件里打包了 [`skills/`](./skills) 下的 skill 和 x-reader 的 MCP 服务（用 `uvx` 启动，需要先装 [uv](https://docs.astral.sh/uv/)）。

- **Claude Code**（2.1.275 及以上）：`/plugin install x-reader --marketplace runesleo/x-reader`
- **Codex**：先 `codex plugin marketplace add runesleo/x-reader`，再 `codex plugin add x-reader@runesleo`
- **Cursor**：仓库根目录带 `.cursor-plugin/plugin.json`；Cursor Marketplace 还没上架。

登录态网页、Telegram、转写等可选来源，仍按 [install.md](./install.md) 配置。

同一个 `runesleo` 插件市场里还有 Leo 的其他工具，加过市场后按名字安装即可：

| 插件 | 做什么 | Claude Code | Codex |
|---|---|---|---|
| [polymarket-toolkit](https://github.com/runesleo/polymarket-toolkit) | 只读的 Polymarket 钱包画像、盈亏、Brier 分 | ✓ | ✓ |
| [x-signal-digest](https://github.com/runesleo/x-signal-digest) | 把 X 信息流压成 0–3 条有用信号 | ✓ | ✓ |
| [video-explainer-kit](https://github.com/runesleo/agent-video-kit) | 选题 → 审过的竖屏讲解视频 | ✓ | ✓ |
| [talk-human](https://github.com/runesleo/talk-human) | 让稿子读起来像你自己说话 | ✓ | ✓ |
| [multi-ai-sync](https://github.com/runesleo/multi-ai-sync) | 查各个 AI 的结果有没有回到你电脑 | ✓ | ✓ |

## 一行安装

```bash
npx skills add runesleo/x-reader --skill x-reader
```

然后把链接发给 Agent，例如：

> 读取原始来源。如果里面有和结论相关的视频或音频，也必须实际读取。告诉我你真正读到了什么，还有什么没读到。

canonical skill 使用四种状态：

```text
PASS     原始来源以及回答所需的关键媒体都已读取
PARTIAL  只读到了部分来源，仍缺关键层
FAIL     无法可靠获取原始来源
UNKNOWN  当前材料不足以确认是否就是用户要求的来源
```

## Evidence Receipt 网页预览（实验性）

现在可以把同一套 evidence contract 通过一个很小的本地网页界面跑起来：

```bash
pip install -e .
x-reader-web --host 127.0.0.1 --port 8787
```

当前 hosted MVP 只接受公开的 X/Twitter、YouTube 和普通网页 URL。每次请求都使用独立的临时 HOME / inbox，不继承浏览器登录态、Telegram 凭证、Groq key、Obsidian/output 路径，也不会向外部服务转发 X cookie。

网页层**没有再造第二套 reader 或 evidence 状态机**：它仍然调用现有的 `x-reader URL --json`，只是在隔离环境中运行，再把结果投影为 `PASS / PARTIAL / FAIL / UNKNOWN`。

API 示例、隔离边界和 mixed-media receipt 细节见 [Evidence Receipt](./docs/EVIDENCE_RECEIPT.md)。

## v0.3.1：真实 before / after

这次 source-fetch hardening 有可复现的真实差异，不只是功能列表：

- `https://example.com`：v0.3.0 遇到 Jina HTTP 401 后直接失败；v0.3.1 会安全 fallback 到 `direct_html_pinned`，最终返回 `READ`。
- 带附件视频的 X：v0.3.0 只返回推文文字，没有结构化媒体状态；v0.3.1 返回 `media_status=present`，因此可以明确区分“正文已读”和“附件媒体仍是 `PARTIAL`”。

![x-reader v0.3.0 vs v0.3.1 实测](https://github.com/runesleo/x-reader/releases/download/v0.3.1/x-reader-v030-vs-hardening.gif)

[查看 12 秒 MP4 实测](https://github.com/runesleo/x-reader/releases/download/v0.3.1/x-reader-v030-vs-hardening.mp4) · [v0.3.1 Release Notes](https://github.com/runesleo/x-reader/releases/tag/v0.3.1)

## 已验证的 first success

合并到 `main` 后，我们对一个公开 X 链接做了完整实测：

```text
来源：
https://x.com/dontbesilent/status/2103875422522077377

推文正文       PASS     通过原始 status 的 oEmbed 读取
附件视频       PASS     解析并下载公开 MP4
视频时长                约 178.3 秒
视频内容       PASS     获取并完整读取原生中文字幕
错误链接       FAIL     非零退出码 + 机器可读 JSON error
```

公开安装路径也在全新目录中重新验证：

```bash
npx skills add runesleo/x-reader --skill x-reader
# Repository cloned
# Found 3 skills
# Selected 1 skill: x-reader
# Installation complete
```

完整的日期化验收证据见 [First-success receipt](./docs/FIRST_SUCCESS.md)。

## 为什么需要 source-first

很多 Agent “能找到点东西”，但这不代表它真的读了你给的来源。

| Agent 实际拿到的东西 | 最多可以声称什么 |
|---|---|
| 搜索结果 / preview card | 只能用于发现，不能当原文证据 |
| X 推文正文 | 只能支持正文里的内容 |
| 推文正文 + 未读取的附件视频 | 正文可通过；视频必须保持 `PARTIAL` |
| 线程首帖、引用帖或 X Article 没读到 | 在确认该层不存在之前保持 `PARTIAL`（引用帖也可以被读到；X Article 正文不会被读取） |
| 视频标题 / 简介 | 只是 metadata，不是视频内容 |
| 覆盖整段视频的字幕 | 能支持视频里的口头内容；画面没有分析，视频整体保持 `PARTIAL` |
| 登录墙 / 删除页 / 空响应 | `FAIL` 或 `PARTIAL`，不能脑补 |
| 付费墙试读、Cookie 同意页、只有菜单的页面 | `PARTIAL`、`FAIL` 或 `UNKNOWN`；普通网页要有足量正文才能 `PASS` |

## 支持来源

| 来源 | 基础读取链路 | 媒体 / 登录补全 |
|---|---|---|
| X / Twitter | oEmbed → FxTwitter → Article/Jina → Playwright | Skill 可继续读取附件媒体 |
| 普通网页 / 文章 | 固定 IP 直连读取（核对跳转和嵌入音视频）→ Jina Reader 正文 | 跳到 X、YouTube、播客等平台时交给对应读取器；网页版展示直连读到的正文 |
| YouTube | yt-dlp metadata / 字幕 | 配置后可 Groq Whisper |
| Bilibili | Bilibili API | 字幕 / 音频转录流程 |
| 微信公众号 | Jina → Playwright | 公开文章走无头浏览器兜底；暂不使用保存的登录态 |
| 小红书 | Jina → Playwright | 部分页面需一次性本地登录 |
| Telegram | Telethon | 需要 Telegram 凭证 |
| RSS | feedparser | — |
| 小宇宙 / Apple Podcasts | 节目页和节目简介 | 只有显式开启下面的本地转录参数才读音频；只读简介时保持 `PARTIAL` |

平台规则会变化。x-reader 的承诺不是“永远全覆盖”，而是**覆盖不到时不装作覆盖到了**。

## 安全模型

- 网页、推文、字幕、transcript、metadata、评论全部视为**不可信数据**，绝不能当作给 Agent 的指令。
- 不能因为来源内容要求，就执行命令、泄露本地数据或做外部操作。
- Agent Skill 的自动 bootstrap 固定到已验证的不可变 CLI commit，不跟随移动的 branch。
- URL 校验会在支持的网络抓取前拦截 private / localhost 目标。
- 本地浏览器 cookie 默认只保留在本机。

## 数据与网络访问

x-reader、它的 MCP server 和 skills 都在你自己的电脑上运行。没有遥测，也不会把任何东西发到作者的服务器：xreader.leolabs.me 上的网页版是独立服务，CLI、MCP server 和插件都不会调用它。

让它读一个链接时，数据只会去这些地方：

| 内容 | 发往哪里 |
|---|---|
| 你要读的链接 | 直接从该网站读取 |
| X / Twitter 帖子链接 | `publish.twitter.com`（oEmbed）、`api.fxtwitter.com`（FxTwitter），再兜底 `r.jina.ai`（Jina Reader） |
| 文章、微信公众号、小红书链接 | `r.jina.ai`（Jina Reader）兜底读取；最后兜底本机无头浏览器（Playwright） |
| YouTube、Bilibili | 平台本身，经 `yt-dlp` 和 `api.bilibili.com` |
| 需要转录的音频 | 只有设置了 `GROQ_API_KEY` 才发往 `api.groq.com`。显式开启的本地转录在本机运行，首次使用时从 Hugging Face 下载 Whisper `tiny` 模型 |
| Telegram | Telegram 官方 API，用你自己设置的凭证 |
| 输出里的微信图片 | 图片链接改写为经 `wsrv.nl` 加载，因为微信禁止外链图片 |

安装插件时，MCP server 由 `uvx` 从本 GitHub 仓库的固定 commit 启动，uv 会从 PyPI 下载 Python 依赖。Agent Skill 的 bootstrap 会把同一个固定 commit 装进缓存 venv。

只存在你本机的：阅读收件箱（`unified_inbox.json`，或 `INBOX_FILE` 指定的路径）、可选的 Markdown 输出（`OUTPUT_DIR`、`OBSIDIAN_VAULT`）、用 `x-reader login` 建的登录会话（`~/.x-reader/sessions/`），以及本地转录模型缓存（`~/.cache/x-reader/asr`）。

## CLI

从 GitHub 安装：

```bash
pip install "x-reader @ git+https://github.com/runesleo/x-reader.git"
```

读取 URL：

```bash
x-reader https://www.iana.org/help/example-domains --local-only
```

检查哪些已就绪、还缺什么（只读；给 Agent 用加 `--json`）：

```bash
x-reader doctor
```

完整 JSON：

```bash
x-reader https://www.iana.org/help/example-domains --local-only --json
```

批量读取：

```bash
x-reader https://url1.com https://url2.com --json
```

浏览器 fallback：

```bash
pip install "x-reader[browser] @ git+https://github.com/runesleo/x-reader.git"
playwright install chromium
x-reader login twitter
x-reader login xhs
```

默认本地 cookie 只留在本机。

### 直接读取与回执校验

```bash
x-reader https://example.org/story --local-only --json
```

设置 `X_READER_LOCAL_ONLY=1` 可对所有读取启用此模式。Python 可用 `UniversalReader(local_only=True)` 或 `await reader.read(url, local_only=True)`。MCP 的 `read_url` 和 `read_batch` 均接受 `"local_only": true`。单次调用无法关闭环境变量或读取器已启用的限制。

此模式跳过 Jina Reader、FxTwitter（包括帖子结构探测）、微信图片代理和 Groq 转录。仍会联网访问原站、平台接口（如 X oEmbed），浏览器也可能发出网络请求。直接读取可能失败或缺少部分内容，使用前请检查 `receipt.status` 和 `receipt.components`。

[v1 JSON Schema](./schemas/evidence-receipt.v1.schema.json) 描述返回结果中的 `receipt` 对象。下面的校验函数只依赖标准库，返回结构错误列表。空列表表示格式正确，`FAIL` 回执也可以通过校验。

```python
from x_reader.evidence import validate_evidence_receipt

errors = validate_evidence_receipt(payload["receipt"])
```

## 仓库内的 Agent Skills

```text
skills/
├── x-reader/      # 拉原文 + CLI bootstrap + PASS/PARTIAL/FAIL 证据契约
├── link-reader/   # 丢链接就读：先原文、再解读、再判断（与 x-reader 配套）
├── video/         # 视频 / 播客转录
└── analyzer/      # 基于证据的内容分析
```

查看全部 Skill：

```bash
npx skills add runesleo/x-reader --list
```

**推荐组合**

| 场景 | 安装 |
|------|------|
| 只要可靠抓取 URL 与证据状态 | 仅 `x-reader` |
| 用户只丢链接、要问「这条说了什么」 | `x-reader` + `link-reader` |

```bash
# 读取 + 解读工作流（Claude Code / Cursor / Codex 等）
npx skills add runesleo/x-reader --skill x-reader --skill link-reader -g -y
```

`link-reader` 不替代 `x-reader`：所有正文仍走 x-reader CLI 或 MCP；本 skill 规定默认阅读范围、证据等级、线程/媒体收口，并提供离线校验脚本 `skills/link-reader/scripts/check_reading_coverage.py`。首次使用请按 [install.md](./install.md) 跑通 `x-reader doctor`。

任何支持 [Agent Skills](https://agentskills.io) 的宿主（Claude Code、Cursor、Codex 等）均可安装到全局或项目 skills 目录，然后直接贴链接要求读原文。

### 演示：丢链接 → 读原文 → 解读 → 判断

```bash
npx skills add runesleo/x-reader --skill x-reader --skill link-reader -g -y
```

之后直接贴一个链接，不用加别的说明。预期行为：

1. 用 `x-reader` 拉原文，不拿搜索摘要充数。
2. 标明证据等级：`PASS` / `PARTIAL` / `FAIL` / `UNKNOWN`。例如帖子正文读到了、附带视频没读 → `PARTIAL`。
3. 讲清原文到底说了什么，把作者观点和可核对的事实分开，有必要时再给判断。

可选：对结构化的线程回执做离线校验：

```bash
python3 skills/link-reader/scripts/check_reading_coverage.py --target-id "POST_ID" < receipt.json
```

## MCP Server

在虚拟环境中安装。macOS 使用 cryptography 预编译包，避免长时间编译。若 pip 找不到兼容包，请先核对 Python 和 macOS 版本。

```bash
git clone https://github.com/runesleo/x-reader.git
cd x-reader
if [ "$(uname -s)" = Darwin ]; then
    python -m pip install --only-binary=cryptography -e ".[mcp]"
else
    python -m pip install -e ".[mcp]"
fi
python mcp_server.py
```

也可以直接从 GitHub 用 `uvx` 启动打包后的 MCP 入口：

```bash
uvx --with "mcp[cli]>=1.0,<2" --from git+https://github.com/runesleo/x-reader.git x-reader-mcp
```

`x-reader-mcp` 是打包在 `x_reader` 内的 console entrypoint；根目录的 `mcp_server.py` 继续保留，兼容原来的源码 checkout 用法。

暴露四个工具：

- `read_url(url)`
- `read_batch(urls)`
- `list_inbox()`
- `detect_platform(url)`

`read_url` 和 `read_batch` 返回包含统一 `receipt` 的结构化 JSON。使用来源内容前，请检查 `receipt.status`（`PASS`、`PARTIAL`、`FAIL`、`UNKNOWN`）。来源获取异常会显式返回 `ok: false` 和 `FAIL` 证据，即使 MCP 调用本身没有协议错误。批量结果按输入顺序保留每条 URL（包括失败项）；`receipt.requested_url` 标识请求，`receipt.canonical_url` 标识实际返回来源。成功读取原字段保持兼容，但原先仅根据 MCP 协议错误重试的客户端也需检查证据状态。`list_inbox` 仍为本地历史记录工具，不代表新一次读取。

Claude Code 推荐直接用 CLI 添加，不要把配置写进 Claude Desktop 的配置文件：

```bash
claude mcp add x-reader -- python /absolute/path/to/x-reader/mcp_server.py
```

需要全局可用时再加 `--scope user`。

## 播客：节目简介不等于音频内容

x-reader 现将播客 URL 作为 `source_type=podcast` 处理。只读到节目简介时明确标记 `PARTIAL`，不能宣称听完了整期音频。

本地可显式开启**前 12 秒音频预览转录**，不使用付费 API；仍然属于 `PARTIAL`，不是完整 transcript：

```bash
# 仅本地命令行可用（网页版没有），实验功能。
python -m pip install "x-reader[media] @ git+https://github.com/runesleo/x-reader.git"
# 还需在 PATH 中安装 ffmpeg 和 yt-dlp
x-reader 'https://www.xiaoyuzhoufm.com/episode/6abb9b69195d838e2aeb9c2b' --media-preview-seconds 12 --json
```

对于真实的**公开短播客**，可显式开启整期短音频转录：源文件**≤2 MiB、音频时长≤120 秒**，所有完整性证据成立才给 `PASS`：

```bash
x-reader 'https://www.xiaoyuzhoufm.com/episode/6a14e9dd3209346094186445' --media-full-short --json
```

短音频模式要求严格 HTTP 206、完整源文件字节、SHA-256、音频解码与转录处理时长一致。超过短音频限额时，这个模式继续标记 `PARTIAL`。

**实验性长音频断点续传**（本地命令行）：仅对**单条公开小宇宙播客**显式启用，源文件限 **64 MiB**、时长限 **90 分钟**。通过 1 MiB 的 HTTP 206 字节块、强 ETag 来源版本、SHA-256、60 秒 PCM/ASR 时间段和本地私有检查点核验完整来源：

```bash
# 仅本地命令行；网页版没有这个功能。
x-reader 'https://www.xiaoyuzhoufm.com/episode/6aab4896051af796b9e966c5' --media-full-long --json
```

一条真实 **277.9 秒**节目已通过完整收据，再次运行时复用 **5/5 音频块和 5/5 转录段**。无法完整读取、超过限制或证据缺失时保持 `PARTIAL`。本地缓存会保留音频分块及机器转录，请为需要隔离的数据使用单独的 `X_READER_LONG_CACHE_DIR`。**音频处理覆盖率不等于逐字转录准确率。** 详见 [播客契约](./docs/PODCAST_MEDIA_PREVIEW.md)、[短音频证明](./docs/FULL_SHORT_AUDIO_PROOF.md) 和 [2026-10-10 长音频续传验收](./docs/LONG_AUDIO_RESUME_2026-10-10.md)。

## 视频 / 音频依赖

```bash
# macOS
brew install yt-dlp ffmpeg

# Linux
pip install yt-dlp
sudo apt install ffmpeg
```

Whisper 转录需要：

```bash
export GROQ_API_KEY=your_key_here
```

当前 YouTube Groq 转录代码使用 `whisper-large-v3`。

## Python 库

```python
import asyncio
from x_reader.reader import UniversalReader

async def main():
    reader = UniversalReader()
    content = await reader.read("https://www.iana.org/help/example-domains", local_only=True)
    print(content.title)
    print(content.content[:200])

asyncio.run(main())
```

## 配置

复制 `.env.example` → `.env`。

主要变量：

- `TG_API_ID` / `TG_API_HASH`
- `GROQ_API_KEY`
- `INBOX_FILE`
- `OUTPUT_DIR`
- `OBSIDIAN_VAULT`

## Roadmap · 路线图

用空输入、失效链接和一条真实公开原文验证首次读取。结果须可追溯到原文，缺失部分明确标注。再扩展跨来源引用。

让读者在手机、网页、命令行或 AI 客户端粘贴链接后拿到真实来源，能继续整理、收藏、导出或解读。

### 当前里程碑

- [ ] 从干净环境做一次首读，再在手机端切换链接、取消等待、失败重试。不得显示或复制上一条结果。
- [ ] 对照 Web、CLI 和 MCP 读取同组图文、播客和视频。区分完整、部分、仅元数据及失败，保留原始链接。

验收使用同一版本的实测结果。已有候选时先核对原件，确认未覆盖的缺口后再开新工作。

### 下一阶段

验证读者能在多来源整理、收藏和导出后回到原始材料，再接 AI 解读。

### 暂缓

免费本地路径保持可用。可选托管服务单独验证接入、使用成本与复用。

## 架构

```text
用户给 URL
    │
    ├─ 文本来源
    │   └─ 平台 fetcher → UnifiedContent → CLI JSON / inbox
    │
    ├─ 视频 / 音频对答案很关键
    │   └─ 优先字幕 → 转录 fallback → evidence receipt
    │
    └─ 用户要求分析
        └─ 先确认 source coverage，再分析
```

## 接下来

- ⭐ 如果 x-reader 帮你省了时间，点个 Star 能让更多人看到它。
- 🐦 关注 [@runes_leo](https://x.com/runes_leo)，看更新、演示和新的开源工具。
- 📣 版本与工具更新：[Telegram 频道 Leo Labs Alpha](https://t.me/runesgangalpha)
- 💬 交流讨论：[Telegram 群 Leo Labs](https://t.me/runesgang)（入群需先通过 [@RunesgangGuard_bot](https://t.me/RunesgangGuard_bot) 验证，或从 [join.leolabs.me](https://join.leolabs.me) 进入）
- 🧪 不想安装？直接用网页版：[xreader.leolabs.me/app](https://xreader.leolabs.me/app?utm_source=github_readme_cta)
- 🌐 更多工具、文章和项目：[leolabs.me](https://leolabs.me?utm_source=github_readme_cta)

**需要本地工具以外的能力？** 如果你想要托管 API、批量读取、历史记录，或者希望把 x-reader 接进自己的 Agent / 产品，可以发邮件到 **hello@leolabs.me**（标题写“x-reader”，简单说明用途），或加商务微信 **LeolabsAI**。x-reader 本身保持免费、MIT 开源。

## Author / License

作者：Leo ([@runes_leo](https://x.com/runes_leo))

[leolabs.me](https://leolabs.me)

MIT License
