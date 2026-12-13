# 云笔记混合版（推荐）

Windows 上自动处理云笔记推荐使用仓库根目录的 [混合批处理](../../答题-混合版.bat)。双击时会申请管理员权限，带命令行参数启动时沿用当前终端权限。只需单独启动某个模型时，可运行本目录下的 Codex 或 DeepSeek Harness 批处理。

混合版、WorkBuddy 和两个单线路入口共用 ASCII 批处理引导和 Python 中文菜单。监测时按 Ctrl+C，Windows 只需确认一次即可停止。

## 首次运行

1. 安装 Python 3.10 或以上（需包含 `venv` 和 `pip`）、Node.js、Chrome 或 Edge，以及你打算用的模型 CLI（`codex` 或 `dsh`）。DeepSeek 兼容 API 模式不需要安装 `dsh`。本项目不替你安装系统软件，也不要求两套 CLI 都在。首次安装 Python 依赖需要访问你本机配置的 pip 源，仓库目录需可写。
2. 在云笔记根目录建好要使用的私有文件夹：`Codex`、`DeepSeek Harness`，按完整名称匹配（不区分大小写）。双击混合批处理，选择 `5`。批处理自动创建 `pipeline/mix/.venv` 并安装缺失的 Python 依赖；后续直接复用。只需化学结构图功能时，可另行安装 RDKit：`& .\pipeline\mix\.venv\Scripts\python.exe -m pip install rdkit`（PowerShell）。
3. 选择 Codex、DeepSeek 或双线路。默认复用本机模型配置；DeepSeek 可选 Harness 或兼容 API。设置会启动所选 CLI 的 `--version` 或检查 API 环境变量，但不调用模型、不产生推理费用。
4. 输入学校代码，核对显示的 HTTPS 入口后再确认。随后输入**适用于你获授权环境的云笔记编码参数**、账号与密码；密码及编码参数不回显。已设置 `MIX_CLOUD_CODEC_ALPHABET` 时可跳过编码参数输入；学校发现服务没有返回可信 HTTPS 入口时，可设置 `MIX_CLOUD_API_ORIGIN` 手动指定。发布版不自带此参数、账号或学校私有配置；仅有学校代码时不能完成联网设置。
5. 登录后程序只读取笔记列表；核对所选文件夹成功后才保存到 `pipeline/mix/state/account.dpapi`（Windows 用户级 DPAPI，包含账号、密码、会话、编码参数和线路选择）。验证失败不覆盖已有设置。下次打开无需在浏览器登录，失效会话可自动刷新。不要把此文件复制给别人或提交。
6. 用菜单 `1` 复查本机工具和云笔记数量，再用 `2` 生成本地答案确认模型权限和实际渲染效果。检查本地输出后才用 `3` 生成并回传、`4` 回传已有结果，或主动选择 `6` 开启每 10 秒监测和自动回传。

打开菜单、设置和只读自检均不生成答案。持续监测会在发现需要作答的任务时调用模型。

两个单线路批处理共用账号状态，但只运行指定的线路。用单线路批处理进行首次设置时，混合版也会采用这次保存的线路；要更换线路请在混合版重新设置。无菜单的脚本调用示例（PowerShell）：`& '.\答题-混合版.bat' --check`。

从仓库根目录执行以下 PowerShell 命令可以复查安装和账号状态。

```powershell
& '.\答题-混合版.bat' --help
& '.\答题-混合版.bat' --route dual --ds-engine harness --check
```

第二条命令需要已配置的学校账号和两条模型线路。它检查本地工具和云笔记列表。实际模型权限和渲染可用菜单 `2` 或指定 `--note-id ID` 的单次本地运行验证。

## 原生文字读题

混合版及其单线路入口优先从云笔记的原生页面数据读取键盘输入的文字。确认整页只有文字时，跳过该页缩略图。含手写、题图、几何图或无法完整解析的页面沿用图片链路。模型仍需检查提供的全部图片。处理记录包含文字页、纯文字页与解析失败的页数。

文字读取参考 Loshop Studio 的 [EzyBoardViewer-Vue 页面格式说明](https://github.com/Loshop-Studio/EzyBoardViewer-Vue/blob/main/NOTE_VIEWER.md)。

## 模型和代理

| 设置 | 用法 |
| --- | --- |
| Codex | 默认使用本机 Codex 配置。`MIX_CODEX_PROFILE`、`MIX_CODEX_MODEL` 或 `--codex-profile`、`--codex-model` 可选本机配置的模型和中转，例如 GPT 6.2 Sol。模型 ID 按服务商配置填写。 |
| DeepSeek Harness | 默认使用已配置的 `headless` profile。可通过 `MIX_DS_PROFILE` 或 `--ds-profile` 选择 profile。指定模型时同时提供 `MIX_DS_PROVIDER` 和 `MIX_DS_MODEL`，或使用对应的命令行选项。 |
| DeepSeek 兼容 API | 设置时选择兼容 API（或传 `--ds-engine api`），使用本机的 `MIX_DS_API_BASE`、`MIX_DS_API_KEY` 和 `MIX_DS_MODEL`。 |
| 代理 | `MIX_MODEL_PROXY` 用于模型请求。使用本机 7890 端口时，将它设为 `http://127.0.0.1:7890`。`MIX_HTTP_PROXY` 单独用于学校 API 和学校对象存储。 |
| Codex 生图 | 使用 Kedaya 的独立生图配置。默认模型为 `gpt-image-2.5-flare`，可在本机生图配置或通过 `--image-model` 选择模型。 |

把 [文字模型模板](model-keys.example.toml) 复制为 `model-keys.local.toml`。在 `[codex]` 和 `[deepseek]` 分别填写 Key、对应的 API 基址与模型 ID。Codex 线路使用 Responses API，DeepSeek Harness 线路使用兼容 Chat Completions 的 provider。该线路留空时沿用它的客户端配置。已填写的 Key 被拒绝时保留失败记录，由使用者修正配置。

把 [生图模板](image-api.example.toml) 复制为 `image-api.local.toml`。生图先读取该文件，Key 留空时读取 `MIX_KEDAYA_IMAGE_API_KEY`。生图不会沿用文字模型 Key。可以给 `Codex` 文件夹里的笔记标题加 `[生图调试]` 明确请求生图，或由 Codex 在启用生图时按请求产生生图指令。图片按原始尺寸保存，不再追加任务号水印。附有文字说明时，云笔记先显示图片，再附文字页。两个 `.local.toml` 都被 Git 忽略。

## Toolbox 任务状态

混合版每 10 秒扫描云笔记根目录下唯一的私有「任务中心」文件夹。首次扫描记录已有笔记，此后任意标题的新增私有笔记均会触发一份「（时间）任务状态」报告，回传到同一文件夹。每条来源笔记按 ID 去重，排除程序生成的报告。重试沿用原始快照和固定结果 ID。已有 PDF 时直接复用。如果待回传的快照包含后来手动标记失败的任务，先移除这些记录并重新生成 PDF。回传后会回读确认。

Toolbox 的「本地任务中心」页每 10 秒显示一次最新状态。发布版本地服务默认读取仓库中的 `pipeline/mix`；外置流水线或源码版可在启动服务前将 `MIX_PIPELINE_ROOT` 设为混合版目录。状态 API 仅允许本机访问，只返回任务摘要。

在「操作」列点击「标记失败」并确认后，任务会停止自动重试，在本地显示为「失败」，并从后续云端状态报告的列表和计数中排除。正在处理或已回传的任务不提供此操作。已回传的状态报告保留原样。

## WorkBuddy 会话

在云笔记根目录建立私有文件夹 `WorkBuddy`。将 [长期任务规范](prompts/WorkBuddy-Initial.md) 中尚未记录的内容保存到 WorkBuddy 每轮加载的 memory；要用 `diagram` 时，也把 [二维绘图规范](prompts/Diagram.md) 保存进去。打开左侧置顶的专用会话。程序使用 [每轮任务模板](prompts/WorkBuddy.md) 发送标题、素材目录、图片清单和草稿路径，有原生正文时随消息附上。若 memory 中仍有旧的读图规则，请按长期任务规范更新该段。已绑定的会话无需重新绑定。

打开仓库根目录的 [`答题-WorkBuddy.bat`](../../答题-WorkBuddy.bat)，共用已保存的学校账号，首次使用可选 `5` 配置。用独立版菜单 `9` 绑定该会话。菜单 `6` 开始监测，每 10 秒扫描并将通过校验的结果回传到 `WorkBuddy` 文件夹。自动查找优先选择 WorkBuddy AI，也可以手动输入 `WorkBuddyAI.exe` 或 `WorkBuddy.exe` 的完整路径。任务到达时会唤起已验证的窗口。若 Windows 窗口标题只显示 `WorkBuddy AI`，菜单 `9` 还会要求输入应用内顶部的专用会话标题。程序用 Windows OCR 核验该标题。旧绑定需补录一次标题。以后重启应用，再打开原置顶会话即可继续处理队列。核验失败时任务留在队列，可检查标题、窗口是否最小化及 Windows OCR 语言包。旧版 `WorkBuddy.exe` 使用通用窗口标题绑定时，应用重启后仍需重新绑定。独立版按顺序派发任务，校验草稿并回传原目录。

WorkBuddy 的回答概述取自草稿的 `<!-- summary: … -->`，缺失时用草稿主题。程序保留原编号，生成「编号 概述」；无编号则用「原笔记标题 概述」。新回传不再显示 `[答题结果 …]` 前缀，旧结果仍按原 ID 去重，不自动改名。

WorkBuddy 提交到会话后，默认最多等草稿 25 分钟，重启不会重新计时。超时任务标记为「已跳过（超时）」，队列可继续处理后续任务，不会强制关闭 WorkBuddy。可用菜单 `R` 恢复或用 `--task-timeout SECONDS` 调整等待时间。

## 处理方式

- Codex、DeepSeek Harness 和 WorkBuddy 读取各自文件夹的直属笔记，按云端笔记 ID 与完整标题的组合去重。标题变化时创建新任务并重新下载，只修改正文或附件时沿用原任务。三条答题线路的编号笔记使用「编号 + 空格 + 回答概述」作为结果标题。概述取自草稿的 `<!-- summary: … -->`，缺失时使用草稿主题。同一文件夹的 `4`、`4.1`、`FA 4.2` 等笔记共享已校验的题组答复，通用问答也会纳入。混合版启动 Harness 时禁用 `rea-mcp`。
- Codex 的图片附件由 Toolbox 依照云端资源清单下载和校验，按顺序逐张传入模型，不依赖 shell 列目录。图片缺失、损坏或附件数不符时，调用前停止；可在任务日志检查 `attachment_check`。
- 持续监测每 10 秒扫描目录。单条笔记连续失败时，依次等待 60、120、240、480、900 秒，之后维持 900 秒。结果上传后会回读核对。DeepSeek Harness 的 FA 分支在执行前按结果 ID 排除已回传的结果笔记。
- 三条线路均记录资源查询、下载、校验与跳过情况。Codex 另记录传给客户端的附件数量。排查缺图时，可对照任务目录的 `resources.json` 与日志中的 `resource_summary`（或缓存命中时的 `resource_cache`）、`resource_skip` 和 `attachment_count`。单条任务出现意外异常时，监测器记录故障并继续调度。
- Codex 和 DeepSeek 各可同时处理两条任务，WorkBuddy 使用单路队列。同一文件夹、同一主编号下的子题按数字顺序逐条处理，退避中的任务释放工作位。
- Codex 或 DeepSeek Harness 草稿出现可修复的格式或校验错误时，程序把诊断和草稿交给原模型，以只读权限修订。同一份原稿最多自动修订两次，修订稿通过本地校验后才替换原稿。
- 混合版 `6` 同时监测 Codex、DeepSeek Harness 和 WorkBuddy，默认启用 DeepSeek FA、主屏截屏和 Codex 生图。WorkBuddy 使用独立版菜单 `9` 已绑定的会话。`7` 使用已配置的线路，可分别开关 FA、截屏和生图。菜单 `D` 固定使用 DeepSeek Harness 和 Codex，每 10 秒扫描两者的文件夹并回传。`D` 独立于菜单 `5` 保存的线路和 DeepSeek 兼容 API 选项。
- 截屏需要云笔记根目录下的 `截屏` 私有文件夹。首次扫描记住已有笔记，此后新笔记触发主屏截图，以 `（12-04 18:30:05）截屏` 的格式回传到同一文件夹。混合版 `6`、`S` 会启用截屏。也可在 `7` 选择启用，或显式传入 `--screenshot`。
- `--codex-live-search` 开启 Codex 实时搜索。混合版 `6`、`I` 会启用 Codex 生图，也可在 `7` 自选。`6` 默认允许标题含 `[FA]` 或以独立的 `FA` 开头（如 `FA 查询`，均不区分大小写）的 DeepSeek Harness 笔记使用完全访问。兼容 API 模式按原权限运行。流水线调用 DeepSeek Harness 时会为本次调用禁用 `rea-mcp`。FA 仍需遵守 DeepSeek 提示词中的主机操作限制。
- `prompts/Codex.md` 和 `prompts/DeepSeek.md` 是可编辑提示词，`prompts/Schoolwork.md` 是两条线路共用的学科规范。`chem` 围栏块支持单分子、异构体对照、多步反应及聚合物。程序先生成结构图，再校验 HTML 中的图片。

- Codex、DeepSeek Harness 和 WorkBuddy 草稿可用 `plot` 围栏嵌入函数图。程序用已有的 Pillow 依赖生成 PNG，支持多曲线、分段定义域、空心和实心端点。语法示例见各线路的提示词。
- 需要平面几何、切线、阴影或带单位的坐标图时，用 [JSXGraph 二维绘图规范](prompts/Diagram.md) 的 `diagram` 围栏。混合版已随附固定版本的 JSXGraph，利用现有 Node.js 和无头 Chrome/Edge 离线生成高清 PNG，三条模型线路共用同一入口。云笔记只接收静态结果。旧 `plot` 不受影响。
- 任务总时限由第一次开始处理计时，包含重试等待。Codex 和 DeepSeek 普通答题默认 15 分钟，DeepSeek FA 和 Codex 生图 25 分钟，截屏 3 分钟。`--task-timeout 秒数` 可覆盖新任务的时限。到期的版本显示「已跳过（超时）」，可从菜单 `R` 手动恢复并复用已有产物。
- 生图任务以当前结果版本的云端回读为完成依据。混合版的本地和云端任务中心都显示为「已回传」。带编号的结果使用「编号 概述」，无编号时使用「原笔记标题 概述」。允许回传时，有本地说明草稿的旧结果可沿用原结果 ID 更新标题。

## 排查与恢复

菜单 `L` 列出最近的失败及没有结束记录的阶段。停止当前监测后，可用菜单 `R` 查看待处理任务并输入任务号。恢复会复用现有草稿、HTML 或 PDF。恢复生图任务时会先询问是否继续，并复用已有图片。请使用菜单 `R` 列出的原笔记任务号。生图日志的短编号用于查找 `logs/codex-image/` 下的日志。若任务中心只显示 `CloudError`，请对照控制台和日志。若生图日志记录了 `input` 后立即报错且未出现 `kedaya_http`，可先检查生图凭据及端点配置。WorkBuddy 的恢复入口在独立版菜单 `R`。投递待确认时，先核对专用会话，确认未收到后输入 `RETRY`。`logs/runs/launcher.log` 记录启动入口和 Python 环境检查，`logs/runs/*.jsonl` 记录运行编号、版本、退出码与每次扫描。新任务的 `queue_wait` 记录从首次扫描到开始处理的耗时。按日志里的任务号查看模型退出码、WorkBuddy 投递与回执、渲染排队、上传 HTTP 状态和回读。日志不保存 Key、Cookie、签名下载地址或笔记正文。

混合版的无头 Chromium 服务为公式渲染和 PDF 转换分配独立队列。持续监测时，PDF 交给后台队列转换，调度器在后续扫描中上传已生成的结果。单次运行会等待本次转换完成。文字末页较短时，程序会尝试紧凑版式。只有页数减少且文字和插图内容校验一致时才采用。

混合版的默认存储根目录是仓库内的 `pipeline/mix/`。素材位于 `input/<线路>/<任务号>/`，草稿位于 `drafts/<线路>/`，HTML 与 PDF 位于 `output/<线路>/`，生图位于 `output/codex/image-debug/`。账号与去重账本位于 `state/`，诊断日志位于 `logs/`。
