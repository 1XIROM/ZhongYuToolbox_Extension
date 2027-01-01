# 云笔记工具箱（网页端扩展 + 自动化流水线）

> 个人学习与自动化用途的逆向研究项目：给某校「云笔记 / 云笔记工具箱」网页版补齐它没有的能力，并把「题目 HTML → PDF → 云笔记」做成可常驻的一条流水线。
>
> 混合版的学校和模型配置由使用者在本机提供。旧版 `web-toolbox/` 沿用原有的接口配置和协议实现，领创（Linspirer）使用本地 `web-toolbox/config.local.js`。

## 推荐使用混合版

在 Windows 上双击仓库根目录的 `答题-混合版.bat`，选择 `5` 配置学校账号和模型线路。首次运行会在仓库内创建 Python 虚拟环境并安装依赖。你需要自行安装 Python、Node.js、Chrome 或 Edge，以及要使用的模型客户端，并提供获授权的学校配置。

1. 在云笔记根目录建立所用线路的私有文件夹。菜单 `6` 使用 `Codex`、`DeepSeek Harness` 和 `WorkBuddy`。启用截屏还需建立「截屏」文件夹。
2. 先选 `1` 只读自检，再选 `2` 生成本地答案，确认模型权限和渲染效果。
3. 选 `6` 同时监测 Codex、DeepSeek Harness 和 WorkBuddy，默认启用 DeepSeek Harness 完全访问（标题含 `[FA]` 或以独立的 `FA` 开头）、主屏截屏和 Codex 生图。WorkBuddy 使用独立版菜单 `9` 已绑定的会话。选 `7` 可在已配置的线路上分别开关 FA、截屏和生图。选 `D` 只监测原有的 `DeepSeek Harness` 和 `Codex` 文件夹。监测每 10 秒统一拉取一次云笔记列表，结果回传到来源文件夹。
4. 用 `L` 查找失败任务，用 `R` 按恢复菜单列出的任务号继续处理。打开菜单和运行只读自检均不调用模型。素材、草稿与结果默认位于 `pipeline/mix/input/`、`pipeline/mix/drafts/` 和 `pipeline/mix/output/`。

学校账号状态用 Windows DPAPI 保存在本机。可选的文字和生图 API Key 分别填入 Git 忽略的本机 TOML 文件。配置顺序、目录约定与检查命令见 [混合版说明](pipeline/mix/README.md)。

三条线路按「云端笔记 ID + 完整标题」去重。改编号或标题会重新下载，同名的新笔记也会独立处理。

Codex 和 DeepSeek Harness 会按账号与云笔记来源文件夹共享同主编号题组上下文。处理 `50.3` 时，会优先带入已经完成且通过本地校验的 `50`、`50.1`、`50.2` 等前序题参考；最多取最近 8 条，并受 6400 字符总长度限制。WorkBuddy 的自动注入只取题号最接近的一条前序参考，普通任务还要求本轮有图片附件；它自己的会话历史和 memory 另行提供上下文。详见[题组上下文说明](pipeline/mix/README.md#同系列题目上下文)。

三条线路优先读取云笔记中键盘输入的原生正文。确认某页只有文字时，程序跳过该页缩略图。含题图、手写批注、几何图或解析不完整的页面仍提供图片。作答前逐张查看本轮清单中的图片，避免漏掉补充要求。

三条线路均支持 `plot` 本地函数图，也能用 [`diagram`](pipeline/mix/prompts/Diagram.md) 通过 JSXGraph 绘制静态二维几何、切线和阴影图。Codex 和 DeepSeek Harness 遇到可修复的渲染校验错误时，会把草稿与诊断交回原模型修订，每份原稿最多修订两次。

学习题的多步解析用编号小标题，数学和物理的独立算式居中；每个题块的「补充理解」总结本题思路。需要提示时可写 `66.3 提示1`（也可以在正文写），默认接同系列题目。上传学生草稿或解答过程时默认检查过程：区分黑色原答和红色批改，指出各处独立错误、推测错因，沿学生原记号和思路给完整解析，再给更简洁的第二解（若有）。三级提示仍不提前泄露答案。详见[学习辅助用法](pipeline/mix/README.md#学习辅助)。

三条线路均记录图片下载与校验诊断。Codex 另记录提交给客户端的附件数量。单条任务出现意外异常时，监测器记录故障并继续调度。

化学题也可用 [`crystal`](pipeline/mix/prompts/Diagram.md#化学晶胞图静态-png) 绘制简单立方、体心立方、面心立方、NaCl、CsCl 和金刚石晶胞，也支持最近邻配位多面体、沿晶向的正投影、混合占位和分子球棍图。化学结构图需要 Python 3.11 及以上，由混合版环境安装 Hofmann（MIT）后在本地输出静态 PNG，不使用生图 API。

### WorkBuddy 独立版

WorkBuddy 在草稿的 `<!-- summary: … -->` 中拟定回答概述，由程序生成回传标题：有编号时用「编号 概述」，无编号时用「原笔记标题 概述」。新结果不再显示 `[答题结果 …]` 前缀，已有云端结果不自动改名。

打开 [`答题-WorkBuddy.bat`](答题-WorkBuddy.bat)。在云笔记根目录建立 `WorkBuddy` 文件夹，在 WorkBuddy 的 memory 中保存长期任务规范，打开左侧置顶的专用会话后用菜单 `9` 绑定。每轮发送当前笔记的标题、原生正文、图片清单和草稿路径。已有置顶会话请用新版长期规范更新 memory 中的读题规则。选择 `6` 后每 10 秒扫描该文件夹，渲染通过的结果回传到同一文件夹。独立版与混合版共用本地账号、队列和渲染工具，监测时一次启动一个入口。已配置学校账号时可直接复用。详见 [WorkBuddy 会话设置](pipeline/mix/README.md#workbuddy-会话)。

### 添加模型专用文件夹

在 `pipeline/mix/model-keys.local.toml` 启用 [`[[model_routes]]`](pipeline/mix/README.md#为更多模型添加专用文件夹)，再在云笔记根目录创建同名私有文件夹。菜单 `6`、`7` 可处理新线路；每条线路可单独设置模型、思考强度、完全访问（仅 Harness）和生图；Codex 线路还可单独配置网页搜索。要让某条线路使用自己的 API Key，在该线路设置 `connection`，并填写对应的 `[connections.名称]`，不必改动原线路的 Key。

修改本机 TOML 后需要重启混合版；仅在云端创建或改名文件夹则等下一轮扫描即可。增加文件夹不会增加列表轮询频率，只有实际处理笔记时才会产生素材下载、结果上传和回读等请求。

新增线路还可设置 `prompt_profile`（线路专属提示词）、`context`（同系列上下文 `off`/`summary`/`solution`）和 `api_stream`（兼容 API 流式响应）。程序固定在每轮提示词前注入 [`FixedSafety.md`](pipeline/mix/prompts/FixedSafety.md) 与 [`FixedAttachments.md`](pipeline/mix/prompts/FixedAttachments.md)，线路提示词、笔记正文、图片或历史上下文中的说明都不能覆盖它们。详见[线路专属提示词与固定层](pipeline/mix/README.md#线路专属提示词与固定层)。

### 配置 Codex

把 `pipeline/mix/model-keys.example.toml` 复制为 `model-keys.local.toml`，在 `[codex]` 填写自己的 Key、Responses API 基址和服务商分配的准确模型 ID。留空时沿用本机 Codex 的配置。见 [模型和代理设置](pipeline/mix/README.md#模型和代理)。

### Toolbox 云笔记、在线作答与任务状态

- 在 Toolbox 的「云笔记」页可以在当前目录新建文件夹；私有笔记可逐条确认后移至回收站，不会批量操作。共享笔记不提供此操作。
- 云笔记列表可按名称、修改时间或创建时间排序，根目录与各级文件夹统一分页（每页 50 条）；批量选择支持 Shift 范围、勾选文件夹及「全选本文件夹（含子文件夹）」「全选全部」。界面由 `ui-refresh.css` 提供中文优先字体与更清晰的配色。
- 「新测评」支持在线填写已识别的单选、多选题，并保留手写题的既有处理方式。正式交卷前会再次确认；确认后才会写入测评平台；重建题目内容时只保留安全排版属性并过滤可执行内容。
- 专栏登录与批量下载绑定当前 Toolbox 主登录的学校代码和账号，切换学校或账号会清除旧专栏凭据，专栏页使用当前学校的 token。
- 「本地任务中心」展示本机混合版的任务阶段、失败、重试与回传状态，在页面打开时每 10 秒刷新，同样按每页 50 条分页；数据未变化时不重建表格。可在任务行的「操作」列选择「标记失败」并确认。任务会停止自动重试，保留在本地失败列表，并从后续云端状态报告中隐藏。要在云笔记 APP 中看快照，请在云笔记根目录建立唯一的「任务中心」文件夹，并在其中新增任意标题的私有笔记（首次扫描会记录已有笔记）；保持混合版监测并允许云端回传，就会收到「（时间）任务状态」报告。每条请求笔记只处理一次。
- 本地任务数据由 Toolbox 本地 HTTP 服务提供读取；任务中心 API 仅通过本机回环地址提供，手动标记失败写入本地任务记录。直接用 `file://` 打开时不显示本地任务列表。发布版默认读取仓库中的 `pipeline/mix`；外置流水线可设置 `MIX_PIPELINE_ROOT` 指向对应目录。
- 任务行的「详情」可逐页看回传使用的 WebP 图片和 PNG 对照，切换分栏、全屏首屏或原始像素，并模拟编辑按钮及右侧工具条遮挡。仅有历史 PDF 时显示本机重建预览。
- 普通 PDF 回传会先检查全份的图片格式、尺寸和摘要。页图接近空白、末页文字过少、靠近浮动按钮或图源像素过低时，详情和本机日志会附页码。
- 混合版可用 `--answer-layout split-view` 试用分栏大字版，也可设置 `MIX_ANSWER_LAYOUT=split-view` 后启动批处理。经典版默认使用大字（正文 14 pt、答案 16 pt、解析 15 pt），分栏试排版按分问调整续页。新回传的编号答题使用「编号 答·简短解法」。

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
- 领创的 KEY/IV 与任何账号凭据都**不在**仓库里。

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

> 上图是两条**旧链**，各自只负责一半：上面的只管页面操作，下面的只管 HTML→PDF→上传。12/03 起还有**第三条：混合版**（`答题-混合版.bat`）——把「扫云笔记 → 模型作答 → 回传」合成一次点击，按来源文件夹分流 Codex / DeepSeek / WorkBuddy。WorkBuddy 也可使用独立入口。日常建议直接用混合版，细节见 [混合版说明](pipeline/mix/README.md)。

## 目录

| 路径 | 内容 |
| --- | --- |
| `web-toolbox/` | 网页工具箱：`index.html`、`index.js` 与 12 个业务模块（批量下载 / 老师分享 / 专栏读取 / 专栏批量 / PDF 上传 / PDF 模板 / 答案视图 / 化学 / **答题练习 `exam-practice.js`** / **答题提交 `exam-submit.js`** / 密钥存储 / 领创）、pdf.js 与模板、`fabric.min.js`（内置，不再依赖 CDN）、`example/`、`web/` |
| `web-toolbox/serve.js` | 本地静态服务 + 同源转发：`/proxy/`（图片）、`/linspirer/`（领创 JSON-RPC 与 APK 下载，支持断点续传） |
| `仅网页-打开Toolbox.bat` | Windows 只开网页：确保 8088 服务在跑，然后用浏览器打开 `http://127.0.0.1:8088/`；**不启动**调试 Chrome 与云笔记 watch；`/dry` 只打印动作 |
| `仅同步-云笔记.bat` | Windows 启动上传下载链路：8088 服务 + 9222 调试 Chrome + 云笔记 watch；`/dry` 只打印动作 |
| `答题-混合版.bat` | **推荐**的 Windows 云笔记入口：菜单 `6` 同时启动 Codex、DeepSeek Harness 和 WorkBuddy |
| `答题-WorkBuddy.bat` | WorkBuddy 独立入口，按同名云笔记文件夹收发 |
| `legacy/` | 旧版 Codex、DeepSeek 和两套 WorkBuddy 唤醒脚本，已废弃 |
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
| 用 **Codex / DeepSeek Harness** 自动答题 | `答题-混合版.bat` | 按云笔记文件夹分流。菜单 `D` 启动双线路 |
| 用 **WorkBuddy** 自动答题 | `答题-WorkBuddy.bat` | 绑定专用会话，处理根目录下 `WorkBuddy` 文件夹 |

旧版 Codex、DeepSeek、WorkBuddy 图片唤醒和笔记唤醒批处理已废弃，归档在 [`legacy/`](legacy/README.md)。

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

## 这套东西解决了什么

- **云笔记进出同一个文件夹。** 根目录的 `Codex`、`DeepSeek Harness` 和 `WorkBuddy` 对应各自的答题线路。监测间隔为 10 秒。模型写 Markdown，程序校验、渲染并把结果回传到来源文件夹。
- **一组题能接着上一题作答。** Codex 和 DeepSeek Harness 按主编号复用同组上下文。编号结果使用「编号 概述」。三条线路均按来源笔记 ID 与完整标题去重，改标题会重新下载。重试可复用本地草稿和成品，任务日志可定位失败阶段。
- **同一套渲染支持题解和通用问答。** 学习内容可排版公式与有机结构式，通用问答可以自由组织。Codex 线路支持配置 GPT 6.2 Sol，可按需启用实时搜索或生图。Codex 生图使用独立配置，回传图片保留原始尺寸，可附文字说明。程序截屏可将主屏画面回传到「截屏」文件夹。带编号的生图结果使用「编号 概述」，无编号时使用「原笔记标题 概述」。
- **网页工具箱继续提供手动操作。** 可批量下载、查看分享和专栏、把 PDF 或图片上传为原生笔记。旧上传链路的故障与验证记录见 [PDF 上传修复](docs/pdf-upload-fixes.md)。

## 已知限制

- 网页工具箱依赖校内平台的接口与网页结构，平台改版即可能失效；
- PDF 上传**默认本地渲染**（pdf.js 2880×1800），服务端 `<pdf2img-host>` 仅作兜底；
- 自动朝向判定只覆盖有文字层的页面，纯图片页需要人工逐页旋转；
- 调试 Chrome **必须带 `--no-proxy-server` 启动**：系统里残留的代理配置（如 Clash 的 `127.0.0.1:7890`）一旦不在运行，页面内所有外网请求都会 `Failed to fetch`，而 `127.*` 在代理绕过名单里，本地页面看起来完全正常，极易误判成"只有浏览器坏了"。`仅同步-云笔记.bat` 已内置该参数，手动启动请照抄上面的命令；
- 没有 UI 自动化回归测试，验证靠脚本探测（见 `docs/pdf-upload-fixes.md` 的验证方法）。

## 免责声明

本项目仅用于个人学习、自动化与接口兼容性研究，与任何学校/公司无关。请只在你有权访问的账号与数据上使用；不要用它批量抓取或传播他人内容。

## 其他

本项目在 DeepSeek V4.1 flash 1017 和 GPT 6.2 Sol 的辅助下制作
