# 云笔记工具箱（网页端扩展 + 自动化流水线）

> 个人学习与自动化用途的逆向研究项目：给某校「云笔记 / 云笔记工具箱」网页版补齐它没有的能力，并把「题目 HTML → PDF → 云笔记」做成可常驻的一条流水线。
>
> 混合版的学校和模型配置由使用者在本机提供。旧版 `web-toolbox/` 沿用原有的接口配置和协议实现，领创（Linspirer）使用本地 `web-toolbox/config.local.js`。

## 推荐使用混合版

Windows 上需要自动处理云笔记时，推荐从仓库根目录启动 [混合版批处理](答题-混合版.bat)。它按云笔记根目录下的 `Codex`、`DeepSeek Harness` 分流，并提供原 WorkBuddy 的唤醒入口。答复回到对应的来源文件夹。克隆后不用改源码：装好 Windows 依赖后双击，选 `5` 完成学校账号与模型线路设置，再用 `1` 只读检查、`2` 生成本地答案。脚本会自动准备仓库内的 Python 环境；学校授权编码参数与模型凭据仍须自行提供，**并且只在本机用 Windows DPAPI 加密保存**（只有只读列表与文件夹验证通过后才写入，不进仓库、不落明文）。详见 [混合版说明](pipeline/mix/README.md)。

## 与上游的关系

本仓库基于 [BennyLoshop/ZhongYuToolbox](https://github.com/BennyLoshop/ZhongYuToolbox)。上游是「中育云笔记」网页端的逆向工具箱（`index.html` + `index.js` + pdf 相关脚本）；本仓库保留它的页面骨架与接口封装，在其之上做了下面这些改动。

### 相对上游改了什么

| 类别 | 内容 |
| --- | --- |
| 新增模块 | `batch_pick.js`（批量下载）、`share_read.js`（老师分享）、`column_read.js` / `column_batch.js`（专栏）、`pdf-upload.js`（PDF/图片转笔记）、`chem.js` + `chem.html`（化学卷）、`linspirer.js`（领创模块）、`cloudnote-window.html` |
| PDF 上传链路 | 8 处修复，每处都有复现与验证数据 → [docs/pdf-upload-fixes.md](docs/pdf-upload-fixes.md) |
| 新流水线 | `pipeline/html2note.js`：HTML → PDF → 云笔记，含 `--watch` 常驻、`--check-cloud` 巡检、自动续期登录 |
| 新流水线 | `pipeline/scripts/pipeline.py` + `pipeline/tools/answer-pipeline/`：读题作答 → 渲染 → 校验 → 发布 |
| 安全 | **领创 KEY/IV 不出现在仓库里**（中育种子与上游一致，已内置），账号凭据不入库 |
| 文档 | `docs/`、`sample/` 与这份 README 均为新增 |

逐条变更见 [CHANGELOG.md](CHANGELOG.md)。

### 关于 AES 密钥

上游把密钥直接写在脚本里。本仓库分两类处理：

- **中育 codeUtils 种子**（`index.js` / `chem.js` / `pdf-upload.js` 加密请求体用的那把）：与上游公开仓库完全一致，已经**内置**在 `web-toolbox/key-store.js`，克隆下来即可登录，不需要额外配置。
- **领创（Linspirer）KEY / IV**：仓库**不提供**，需要你自己从所连接的领创环境中取得，写在 `web-toolbox/config.local.js`（**已在 .gitignore 中**）。没配置时领创模块会抛出明确提示，其它功能不受影响。

```bash
cp web-toolbox/config.local.example.js web-toolbox/config.local.js
# 只填 LINSPIRER_KEY / LINSPIRER_IV 即可
```

细节见 [docs/keys.md](docs/keys.md)。

### 关于域名与学校信息

旧版 `web-toolbox/` 沿用原有的接口配置。混合版在设置时发现学校 API，或读取操作者在本机指定的 HTTPS 入口。

这意味着：

- 里面出现的学校代码、接口域名属于学校自有信息，请在**自用或小范围分享**的前提下使用；
- 如果你打算公开分发，建议自己再脱敏一遍（发布版曾提供 `build-repo.js` 的替换规则，见 [docs/sanitization.md](docs/sanitization.md)）；
- 领创的 KEY/IV 与任何账号凭据都**不在**仓库里，这一点没有妥协。

## 两条旧链（另有混合版，见顶部）

```
┌──────────────────────────── web-toolbox/ ────────────────────────────┐
│  index.html + 12 个模块（批量下载 / 老师分享 / 专栏 / PDF / 答题 …）    │
│  运行方式：静态服务托管 + Chrome 开调试端口，页面里直接操作            │
└───────────────────────────────┬──────────────────────────────────────┘
                                │ 复用页面内的 uploadFile / saveNote /
                                │ aesEncrypt / localStorage.token
┌───────────────────────────────┴──────────────────────────────────────┐
│  pipeline/html2note.js                                                │
│  output/*.html → 无头 Chrome printToPDF → 塞进页面 → 上传成云笔记     │
│  --watch 常驻 + fs.watch + 30s rescan + 按天日志 + 自动续期登录        │
│  --check-cloud 顺带巡检云端文件夹，把新笔记下载到 input/               │
└───────────────────────────────┬──────────────────────────────────────┘
                                │ input/ 里出现新笔记目录
┌───────────────────────────────┴──────────────────────────────────────┐
│  pipeline/tools/answer-pipeline（另一条 AI 链路的产物，Python 包）     │
│  读题 → 作答 → 渲染 HTML（KaTeX + 打印样式）→ 11 项校验 → 发布到       │
│  output/，随后被上面的 html2note.js 接走                              │
└──────────────────────────────────────────────────────────────────────┘
```

最后那环里「**谁来读题作答**」不在代码里——`tools/answer-pipeline/` 只做作答之后的渲染、校验与发布。
这部分由三份提示词之一来定义，按答题者的形态三选一：

| 答题者 | 用哪份 | 它负责到哪一步 |
| --- | --- | --- |
| 本机 Agent（有文件系统与命令权限） | [`docs/answer-pipeline-prompt.md`](docs/answer-pipeline-prompt.md) | 读图 → 写稿 → `render --check` → `publish` → `done` 全流程 |
| 本机 Codex CLI | [`docs/answer-pipeline-prompt-codex.md`](docs/answer-pipeline-prompt-codex.md) | 同上，另含搜索规则与 Codex 的启动方式 |
| 通过 API 密钥调用的模型（单次请求、无文件系统） | [`docs/answer-pipeline-prompt-api.md`](docs/answer-pipeline-prompt-api.md) | 只读图 → 产 Markdown 草稿；渲染与发布由调用方程序做 |

API 版不需要哨兵、不需要定时任务——请求是调用方主动发的，没有"等人来叫"这一环。
三份的命名与版面规则保持一致：草稿与成品都叫 `<编号> <概述>`，跨页没有上限，
长题自然跨页，不必为收进单页删内容。

> 上图是两条**旧链**，各自只负责一半：上面的只管页面操作，下面的只管 HTML→PDF→上传。12/03 起还有**第三条：混合版**（`答题-混合版.bat`）——把「扫云笔记 → 模型作答 → 回传」合成一次点击，按来源文件夹分流 Codex / DeepSeek，并保留 WorkBuddy 唤醒入口。日常建议直接用它，细节见 [混合版说明](pipeline/mix/README.md)。

## 目录

| 路径 | 内容 |
| --- | --- |
| `web-toolbox/` | 网页工具箱：`index.html`、`index.js` 与 12 个业务模块（批量下载 / 老师分享 / 专栏读取 / 专栏批量 / PDF 上传 / PDF 模板 / 答案视图 / 化学 / **答题练习 `exam-practice.js`** / **答题提交 `exam-submit.js`** / 密钥存储 / 领创）、pdf.js 与模板、`fabric.min.js`（内置，不再依赖 CDN）、`example/`、`web/` |
| `web-toolbox/serve.js` | 本地静态服务 + 同源转发：`/proxy/`（图片）、`/linspirer/`（领创 JSON-RPC 与 APK 下载，支持断点续传） |
| `仅网页-打开Toolbox.bat` | Windows 只开网页：确保 8088 服务在跑，然后用浏览器打开 `http://127.0.0.1:8088/`；**不启动**调试 Chrome 与云笔记 watch；`/dry` 只打印动作 |
| `仅同步-云笔记.bat` | Windows 启动上传下载链路：8088 服务 + 9222 调试 Chrome + 云笔记 watch；`/dry` 只打印动作 |
| `答题-Codex.bat` | 上面那条 + 自动答题：调 `launch-auto.ps1`，再拉起 `codex-wake.ps1`（队列里有新任务就叫 Codex 写稿；失败时按 `templates/failure-template.html` 出一页说明）；`/dry` 只打印动作 |
| `答题-WorkBuddy-图片唤醒.bat` | 上面那条 + 图片唤醒：跑 `wake_on_image.py`，按图片 md5 精确匹配 `.workbuddy/wake_refs.json`，命中后由 `wake_workbuddy.py` 唤醒本机助手；`/dry`、`/probe`（只做输入框定位自检） |
| `答题-WorkBuddy-笔记唤醒.bat` | 上面那条 + 笔记唤醒：跑 `wake_on_note.py`，**每条新笔记都唤醒**；执行器同上；`/dry`、`/probe` |
| `答题-DeepSeek.bat` | **一键自动答题（常驻）**：先确保 8088/9222/单 watcher 在跑，再跑 `note_answer.py --watch`；每条笔记走「读图 → 写稿 → `render --check` → `publish`」，成品 `output/<编号> <概述>.html`。详见「答题-DeepSeek.bat 会做什么」 |
| `答题-混合版.bat` | **推荐**的 Windows 云笔记入口：统一启动 Codex、DeepSeek Harness，并提供原 WorkBuddy 唤醒入口 |
| `pipeline/mix/` | 混合版程序、单线路批处理、可编辑提示词与配置说明 |
| `pipeline/scripts/note_answer.py` | 上一条的编排器：扫 `input/`、拼提示词、调 DSH 或 HTTP 接口、最多 3 次改写、发布并记账 |
| `pipeline/scripts/chem_draw.py` | 化学结构图：一条命令把 SMILES / 反应式画成键线式 PNG（支持图注与宽度自适应），供答题时嵌图；「含苯环必须画结构式」靠它落地 |
| `launch-auto.ps1` / `codex-wake.ps1` / `templates/failure-template.html` | 自动答题的 PowerShell 实现：前者补充启动、后者是队列驱动的答题器（锁、退避、并行、超时都在这），模板是失败时的占位成品 |
| `pipeline/scripts/wake_on_image.py` / `wake_on_note.py` / `wake_workbuddy.py` | 唤醒链路三件套：两个检测器 + 一个执行器（定位目标客户端输入框并投递） |
| `start.sh` | Linux / macOS 一键启动（同上，容器里自动带 `--no-sandbox` 等）；`--watch` / `--status` / `--stop` |
| `package.json` | 只声明 `engines: node >= 21` 与几个 `npm run` 快捷方式，无第三方依赖 |
| `pipeline/AGENTS.md` | 工作区约定：`codex-wake.ps1` 投递的提示词会引用它，Codex 每次会话也会自动加载 |
| `docs/answer-pipeline-prompt-codex.md` | Codex 版交接提示词（含搜索规则）；另有 `docs/answer-pipeline-prompt.md`（常驻版）与 `-api.md`（纯 API 版） |
| `pipeline/html2note.js` | HTML → PDF → 云笔记，支持 `--watch` 常驻与 `--check-cloud` |
| `pipeline/scripts/pipeline.py` | 另一条流水线的调度脚本（扫描 / 队列 / 校验 / 发布） |
| `pipeline/tools/answer-pipeline/` | 「读题作答 → HTML」Python 包（含 KaTeX 资源与单元测试） |
| `docs/answer-pipeline-prompt.md` | **给上层 AI 的交接提示词（Agent 版）**：答题者本机能跑命令，整段复制给它即可接管读题→写稿→渲染→发布全流程 |
| `docs/answer-pipeline-prompt-api.md` | **同一链路的 API 版提示词**：答题者是通过密钥调用的模型，只产草稿；不需要哨兵与定时任务 |
| `docs/` | 模块说明、PDF 上传链路的 8 处修复、流水线用法、脱敏说明 |
| `sample/` | 一份脱敏后的输入（笔记页图）与输出（答案 HTML）示例 |

## 快速开始

先确认 **Node >= 21**（`pipeline/html2note.js` 用了全局 `WebSocket`，Node 20 及以下会报 `WebSocket is not defined`）。之后三步：

```bash
git clone https://github.com/1XIROM/ZhongYuToolbox_Extension.git
cd ZhongYuToolbox_Extension

# Windows：双击 仅网页-打开Toolbox.bat（只看网页）
#          双击 仅同步-云笔记.bat（另加上传下载链路）
# Linux / macOS：
chmod +x start.sh && ./start.sh          # 加 --watch 则连常驻流水线一起起

# 浏览器会打开 http://127.0.0.1:8088/ —— 填学校代码 + 账号密码登录
```

`config.local.js` **不是必需的**：中育链路用的种子已内置在 `web-toolbox/key-store.js`，缺这个文件只会在控制台留一条 404，并且「领创」模块会提示缺少 KEY/IV。要跑领创再按 [docs/keys.md](docs/keys.md) 建一份。

### 1. 网页工具箱

```bash
# 起本地服务：静态文件 + /proxy/ 图片转发 + /linspirer/ 领创转发
# 领创模块必须用它，普通静态服务器没有 POST 转发，会直接 404/405
node web-toolbox/serve.js 8088
# 另开一个带调试端口的 Chrome
# --no-proxy-server 必须加：系统里若有残留代理（如 Clash 的 127.0.0.1:7890），
# 代理一旦不在运行，页面内所有外网请求都会 Failed to fetch；而 127.* 在代理
# 绕过名单里，本地页面看起来完全正常，很容易误判成"只是浏览器坏了"。
chrome --remote-debugging-port=9222 \
       --no-proxy-server \
       --user-data-dir="<你的临时 profile>" \
       http://127.0.0.1:8088/
```

Windows 下共五类启动方式，按需要选一个（都在**仓库根目录**）：

| 想做的事 | 双击 | 实际会启动 |
| --- | --- | --- |
| 只用网页（看题、下载、上传手选 PDF） | `仅网页-打开Toolbox.bat` | 8088 服务（已在跑就复用）+ 一个普通浏览器窗口 |
| 让 `output/` 自动转 PDF 并上传、定时同步云笔记 | `仅同步-云笔记.bat` | 8088 服务 + 9222 调试 Chrome + `html2note.js --watch --check-cloud` |
| 在上面基础上让 **Codex** 自动答题 | `答题-Codex.bat` | 上面三件 + `codex-wake.ps1`（队列驱动：有新任务才叫 Codex，失败按模板出一页说明） |
| 在上面基础上**唤醒本机助手**来答题 | `答题-WorkBuddy-图片唤醒.bat`<br>`答题-WorkBuddy-笔记唤醒.bat` | 8088 + 9222 + watch + 检测器（图片 md5 匹配 / 每条新笔记）+ `wake_workbuddy.py` 执行唤醒 |
| 用 **DeepSeek harness** 自动答题（可常驻） | `答题-DeepSeek.bat` | 8088 + 9222 + 单个 `html2note` watcher，再跑 `note_answer.py --watch`；新笔记自动读图作答、渲染、发布成 `output/<编号> <概述>.html`，随即被 watcher 传回云笔记 |
| **推荐：混合版** | `答题-混合版.bat` | 统一启动 Codex / DeepSeek Harness，按来源文件夹分流，另带 WorkBuddy 唤醒入口 |

> **推荐从「笔记答题」入手；Codex 自动答题仍是初版**
>
> `答题-DeepSeek.bat`（常驻编排器）已在日常使用：常驻监听、失败兜底、四层台账去重都在跑，双击之后可以走开。
> `答题-Codex.bat`（走 `codex-wake.ps1` 调 Codex）仍是初版：多图题、超页压缩、失败重试、断点续答这些边界只有零散验证，没有回归测试。想小范围试，先用 `/dry` 看计划、再 `/limit 1` 跑一条，确认读到了题、产物落在预期路径，再放大批量。

**图片唤醒与笔记唤醒的区别**

- **图片唤醒**：只有收到的图与 `.workbuddy/wake_refs.json` 里登记的 md5 **完全一致**时才触发。适合题型固定、内容重复的场景，误触发最少，但新题型要先登记参考图。
- **笔记唤醒**：每来一条新笔记就唤醒。适合内容每次都不同的场景，代价是唤醒频率高，一旦助手没及时跟上就会积压。
- 两者都会先生成/复用草稿，再由被唤醒的助手把答案写进 `output/`；`/probe` 参数只做一次输入框定位自检，用于排查"唤醒了但没投递进去"。

> **只在 WorkBuddy 桌面版 + Windows + 深色主题下可用**
>
> 两个「唤醒」脚本靠 `wake_workbuddy.py` 做界面自动化：它按亮度 24～52 的「面板色」去认输入框——深色主题下输入框与侧边栏同色、比纯黑页面背景亮，这个亮度区间就是识别依据。一旦换成浅色主题、换其他客户端（Codex CLI 等），或换到别的系统，前提就不成立，结果是定位失败、或把内容投到错的位置。
>
> 这条限制不牵连 `答题-Codex.bat`：它走 `codex-wake.ps1` 以子进程方式调用 Codex，全程不碰界面。

### 2. 流水线

云笔记自动答题优先使用 [混合版](pipeline/mix/README.md)。下面是旧版 HTML 转换及上传入口。

```bash
# 只检查登录态（会尝试用 refreshToken 续期，不转换、不上传）
node pipeline/html2note.js --check-auth

# 处理一次 output/ 里的未上传 HTML
node pipeline/html2note.js

# 常驻：监听 output/，并每 10 秒巡检云端根目录里标题含「ds」的笔记并下载
node pipeline/html2note.js --watch --check-cloud
```

状态与产物默认落在运行目录下（见 [docs/pipeline.md](docs/pipeline.md)）：

```
output/     题目 HTML（监听目录）
pdf/        生成的 PDF
logs/       watch-YYYY-MM-DD.log（按天）
.workbuddy/ uploaded.json（已上传记录）、cloud-seen.json（已下载记录）
input/      从云端下载回来的笔记目录
```

### 答题-DeepSeek.bat 会做什么

**DeepSeek harness 的常驻入口**：双击就是一条常驻流水线，全程不碰界面、不需要人守着。若要一条入口同时跑 Codex 与 DeepSeek，用 `答题-混合版.bat`。

**启动阶段**

1. 8088 / 9222 没在监听就拉起来：`serve.js` 静态服务、带远程调试端口的 Chrome；
2. 只启动**一个** `node html2note.js --watch --check-cloud --interval 1000`。云端扫描
   （`config.json` 里 `cloud.intervalMs`，默认 10 秒）与 `output/` 扫描（1 秒）由同一进程负责，
   避免两个进程抢同一个浏览器页；
3. 最多等 15 秒确认两个端口就绪。栈起来了就给 Python 传 `/no-cloud /no-upload`
   （云端与上传归 watcher）；没起来就只传 `/watch`，由 Python 自己做云端扫描与上传。

**答题阶段**（`pipeline/scripts/note_answer.py --watch`）

4. 每秒看一次 `input/`。`resources.json` 存在且能解析才算下载完整——半截目录不会被动，
   也不用等固定秒数；
5. 优先取名字含 `DS` 的子目录（不分大小写），没有才回退到 `input/` 本身，并在日志里说明原因；
6. 已出现在 `cloud-seen.json`、`wake_note_seen.json`、`uploaded.json`、`answer-ledger.json`
   任一记录里的笔记直接跳过（这里只写最后那本台账）；
7. 同一系列（`ds 140` 与 `ds 140.1` 算系列 140）共用一次 DSH 会话、一次只跑一条；无编号的各自独立；
8. 模型只负责写 Markdown 草稿，脚本接着跑 `render --check`（最多重写 3 次）与 `publish`，
   成品是 `output/<编号> <概述>.html`——编号取 `ds` 后面那个数字（不带 `ds`、不补零），
   概述由模型在草稿第二行的 `<!-- 概述: … -->` 里给出，两者用一个空格连接，文件名不带「答案」字样；
9. 3 次仍不过，就发一页内置的「无法作答」说明，**保证每条笔记都留一个 HTML**，不会静默跳过；
10. 新 HTML 由 html2note 转成 PDF 上传回云笔记；脚本自己的台账记「笔记 → HTML」。

这个 bat 不修改 toolbox 启动器：原来的 Launcher、目录结构与配置都原样保留，它只是伴生脚本。

**常用参数**（转发给 `note_answer.py`）

```bat
答题-DeepSeek.bat                  :: 默认常驻：/watch，轮流答 input 里的新笔记
答题-DeepSeek.bat /once            :: 只跑一轮就退出
答题-DeepSeek.bat /limit 5         :: 本轮最多答 5 条
答题-DeepSeek.bat /only 144        :: 只答标题/目录名含 144 的
答题-DeepSeek.bat /engine api      :: 不跑本地 DSH，改调 OpenAI 兼容 HTTP 接口
答题-DeepSeek.bat /no-cloud        :: 不扫云笔记，只处理 input\ 里已有的
答题-DeepSeek.bat /cloud-all       :: 首次全量回填（把历史笔记都拉下来）
答题-DeepSeek.bat /force           :: 已有答案的也重答
答题-DeepSeek.bat /no-upload       :: 本轮不转 PDF、不上传
答题-DeepSeek.bat /no-start        :: 不自动拉起 8088 / 9222
答题-DeepSeek.bat /dry             :: 只打印计划：不调模型、不写文件
答题-DeepSeek.bat /help
```

Key 的读取顺序：`DEEPSEEK_API_KEY` → `<root>\.workbuddy\deepseek.key` → `<root>\config.api.key`。
都没有时会明确提示；默认的 DSH 引擎仍会尝试用已保存的凭据。

它与两个「唤醒」脚本是两套东西：那两条靠界面自动化把消息投给本机助手，这条全程命令行 + API，
不依赖客户端窗口，因此也不受主题、输入框定位这些因素影响。

### 这些脚本会匹配哪些笔记、怎么自动作答

四条自动化链路共用同一套「从云笔记往下捞」的规则，区别只在**怎么触发**和**谁来答**。

**① 云笔记侧：哪些笔记会被下载**

由 `html2note.js --cloud` 决定，判据在 `pipeline/config.json` 的 `cloud` 段：

| 条件 | 默认 | 改法 |
| --- | --- | --- |
| 扫描范围 | 根目录 | `cloud.folder`，或命令行 `--cloud-folder <文件夹名或 parentId>` |
| 标题关键词 | `ds` | `cloud.title`；传 `--cloud-title ""` 关掉这层过滤 |
| 落地目录 | `input/` | `cloud.dir` |
| 已见记录 | `.workbuddy/cloud-seen.json` | `cloud.stateFile` |

- **只下载标题含 `ds` 的笔记**（这是本机的命名约定：题目类笔记都叫 `ds N`）。其余笔记只被"看见"，不落地。
- 首次运行只建基线、不回溯；要补历史用 `--cloud-all`。
- 每个笔记落成一个目录：`input/<创建时间>_<标题>_<fileId前8>/`。里面是 `resources.json` + 原始图片（`resources.json` 里 `type=0` 那张，字大清楚）+ `00_screenshot.png` 整页预览。
- `00_data.mdb` / `00_lock.mdb` / `00_snapshot.bin` 是云笔记的私有容器，**一律忽略**：不解析、不参与提示词、不联网下载。
- 全程只发 GET，不写云端。

**② 本地：哪些笔记会被作答**

| 链路 | 判据 | 谁答 |
| --- | --- | --- |
| 图片唤醒 | 收到的图与 `.workbuddy/wake_refs.json` 登记的 md5 **完全一致** | 被唤醒的本机助手 |
| 笔记唤醒 | `input/` 下出现新目录（对比 `wake_note_seen.json`），每条都触发 | 同上 |
| Codex 自动答题 | `answer-pipeline` 扫到 `input/` 新文件夹并入队（`status == pending_answer`） | `codex-wake.ps1` 调 Codex |
| 笔记答题（DeepSeek）**推荐** | `input/` 下出现新目录且 `resources.json` 可解析；`cloud-seen` / `wake_note_seen` / `uploaded` / `answer-ledger` 任一有记录就跳过 | `note_answer.py` 调 DSH 或 HTTP 接口 |

**③ 答案落到哪、谁来上传**

| 链路 | 产物 | 会不会自动上云 |
| --- | --- | --- |
| Codex 自动答题 | `output/<编号> <概述>.html`（已过 `render --check`） | 会：html2note 立刻转 PDF 上传 |
| 两个唤醒脚本 | 同上，由被唤醒的助手按 `AGENTS.md` 走完 publish | 会 |
| 笔记答题（DeepSeek）**推荐** | `output/<编号> <概述>.html`（已过 `render --check`；3 次仍不过则发「无法作答」页） | 会：watcher 立刻转 PDF 上传 |

四条链路里只有「笔记答题」是全自动的：模型只写 Markdown 草稿，渲染、校验、发布都由脚本按同一套规则执行，
不过就重写，再不过就发一页说明——所以每条笔记一定留一个 HTML，不会静默漏掉。
如果希望人工复核后再发，加 `/no-upload` 只出 HTML，看完再让 watcher 处理。

自动答题还需要工作区里有一份 `AGENTS.md`（`codex-wake.ps1` 的提示词要求 Codex「按工作区 AGENTS.md 的流程」执行，Codex 每次会话也会自动加载它）。发布版自带的是 `pipeline/AGENTS.md`；如果你的流水线目录在别处，把它复制过去并改掉里面的命令前缀。

四类的 8088 服务是同一个：先开网页再启动链路（或反过来）都不会重复起进程，脚本会打印 `[skip ] 8088 already listening`。只想看网页却开了链路，会多留一个 watch 进程在后台轮询；反之只看网页不开链路，自动上传和云笔记同步就不会发生。各脚本都支持 `/dry`（例如 `仅网页-打开Toolbox.bat /dry`），只打印动作不启动。

旧版 Windows 脚本默认使用仓库内的 `pipeline/`，与当前工作目录和盘符无关。已有独立流水线时，可设置 `ZY_WB_PIPELINE_DIR` 指向包含 `html2note.js` 的目录。`ZY_WB_SCAN_ROOT` 可选，用来扫描存放多个流水线的父目录。Codex 优先从 PATH 查找，可用 `ZY_CODEX_CMD`、`ZY_CODEX_PROFILE` 覆盖；WorkBuddy 可用 `ZY_WORKBUDDY_EXE` 指定安装位置。

脚本路径全部从自身所在目录（`%~dp0`）推导，所以**必须放在仓库根目录**（放桌面会找不到 `web-toolbox\serve.js` 和 `pipeline\html2note.js`，脚本会明确提示而不是报「系统找不到指定的路径」）。

脚本内容刻意保持**纯 ASCII**：cmd 按系统代码页解析批处理，UTF-8 中文注释会被读成乱码并当成命令执行，`rem` 注释里的尖括号还会被当成输入/输出重定向。

打开页面、用你自己的账号登录后，各模块按页签使用。`pipeline/html2note.js` 也是连这个 9222 + 8088 页面来复用登录态。

## 这套东西解决过什么

`docs/pdf-upload-fixes.md` 记录了 PDF 上传链路上 8 个真实故障，每个都有复现与验证数据，例如：

- 卡在 15%：页面在后台被 Chrome 降频，`page.render()` 永不返回 → 60 秒超时 + 明确提示；
- 上传 403 `Access denied by authorizer's policy.`：客户端用 **UTC 日期**拼 OSS key，服务端策略按**北京时间**，每天 00:00–08:00 差一天；
- 手机打开提示「获取文件位置失败」：`fileUrl` 主机写死、模板文件没放进页目录、缓存对象被 `delete` 导致第二次上传缺 `page_router.bin`；
- 下载回来的 PDF 18 页全是第 1 页：导出取了 `resourceType == 2` 的整篇截图当每页图。

## 已知限制

- 网页工具箱依赖校内平台的接口与网页结构，平台改版即可能失效；
- PDF 上传**默认本地渲染**（pdf.js 2880×1800），服务端 `<pdf2img-host>` 仅作兜底；
- 自动朝向判定只覆盖有文字层的页面，纯图片页需要人工逐页旋转；
- 调试 Chrome **必须带 `--no-proxy-server` 启动**：系统里残留的代理配置（如 Clash 的 `127.0.0.1:7890`）一旦不在运行，页面内所有外网请求都会 `Failed to fetch`，而 `127.*` 在代理绕过名单里，本地页面看起来完全正常，极易误判成"只有浏览器坏了"。`仅同步-云笔记.bat` 已内置该参数，手动启动请照抄上面的命令；
- 没有 UI 自动化回归测试，验证靠脚本探测（见 `docs/pdf-upload-fixes.md` 的验证方法）。

## 免责声明

本项目仅用于个人学习、自动化与接口兼容性研究，与任何学校/公司无关。请只在你有权访问的账号与数据上使用；不要用它批量抓取或传播他人内容。

## 其他

本项目在DeepSeek的辅助下制作
