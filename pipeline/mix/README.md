# 云笔记混合版（推荐）

Windows 上自动处理云笔记推荐使用仓库根目录的 [混合批处理](../../启动云笔记工具-笔记答题-混合.bat)。双击时会申请管理员权限，带命令行参数启动时沿用当前终端权限。只需单独启动某个模型时，可运行本目录下的 Codex 或 DeepSeek Harness 批处理。

## 首次运行

1. 安装 Python 3.10 或以上（需包含 `venv` 和 `pip`）、Node.js、Chrome 或 Edge，以及你打算用的模型 CLI（`codex` 或 `dsh`）。DeepSeek 兼容 API 模式不需要安装 `dsh`。本项目不替你安装系统软件，也不要求两套 CLI 都在。首次安装 Python 依赖需要访问你本机配置的 pip 源，仓库目录需可写。
2. 在云笔记根目录建好要使用的私有文件夹：`Codex`、`DeepSeek Harness`，按完整名称匹配（不区分大小写）。双击混合批处理，选择 `5`。批处理自动创建 `pipeline/mix/.venv` 并安装缺失的 Python 依赖；后续直接复用。只需化学结构图功能时，可另行安装 RDKit：`& .\pipeline\mix\.venv\Scripts\python.exe -m pip install rdkit`（PowerShell）。
3. 选择 Codex、DeepSeek 或两条线路。默认复用本机模型配置；DeepSeek 可选 Harness 或兼容 API。设置会启动所选 CLI 的 `--version` 或检查 API 环境变量，但不调用模型、不产生推理费用。
4. 输入学校代码，核对显示的 HTTPS 入口后再确认。随后输入**适用于你获授权环境的云笔记编码参数**、账号与密码；密码及编码参数不回显。已设置 `MIX_CLOUD_CODEC_ALPHABET` 时可跳过编码参数输入；学校发现服务没有返回可信 HTTPS 入口时，可设置 `MIX_CLOUD_API_ORIGIN` 手动指定。发布版不自带此参数、账号或学校私有配置；仅有学校代码时不能完成联网设置。
5. 登录后程序只读取笔记列表；核对所选文件夹成功后才保存到 `pipeline/mix/state/account.dpapi`（Windows 用户级 DPAPI，包含账号、密码、会话、编码参数和线路选择）。验证失败不覆盖已有设置。下次打开无需在浏览器登录，失效会话可自动刷新。不要把此文件复制给别人或提交。
6. 用菜单 `1` 复查本机工具和云笔记数量，再用 `2` 生成本地答案确认模型权限和实际渲染效果。检查本地输出后才用 `3` 生成并回传、`4` 回传已有结果，或主动选择 `6` 开启每 10 秒监测和自动回传。

两个单线路批处理共用账号状态，但只运行指定的线路。用单线路批处理进行首次设置时，混合版也会采用这次保存的线路；要更换线路请在混合版重新设置。无菜单的脚本调用示例（PowerShell）：`& '.\启动云笔记工具-笔记答题-混合.bat' --check`。

## 模型和代理

| 设置 | 用法 |
| --- | --- |
| Codex | 默认使用本机 Codex 配置。`MIX_CODEX_PROFILE`、`MIX_CODEX_MODEL` 或 `--codex-profile`、`--codex-model` 可选本机配置的模型和中转。 |
| DeepSeek Harness | 默认使用已配置的 `headless` profile。可通过 `MIX_DS_PROFILE` 或 `--ds-profile` 选择 profile。指定模型时同时提供 `MIX_DS_PROVIDER` 和 `MIX_DS_MODEL`，或使用对应的命令行选项。 |
| DeepSeek 兼容 API | 设置时选择兼容 API（或传 `--ds-engine api`），使用本机的 `MIX_DS_API_BASE`、`MIX_DS_API_KEY` 和 `MIX_DS_MODEL`。 |
| 代理 | `MIX_MODEL_PROXY` 用于模型请求。使用本机 7890 端口时，将它设为 `http://127.0.0.1:7890`。`MIX_HTTP_PROXY` 单独用于学校 API 和学校对象存储。 |
| Codex 生图 | 支持的中转为 Kedaya。设置自己有权使用的 `MIX_KEDAYA_IMAGE_API_KEY`。可用 `--image-model` 选择模型。 |

## 处理方式

- Codex 和 DeepSeek Harness 读取各自文件夹的直属笔记，按来源笔记 ID 去重。标题使用「原笔记标题 + 空格 + 回答概述」。同一线路的 `4`、`4.1`、`4.2` 等笔记共享题组上下文。
- 持续监测每 10 秒扫描目录。单条笔记连续失败时，依次等待 60、120、240、480、900 秒，之后维持 900 秒。结果上传后会回读核对。
- 混合版 `6` 只运行已配置的模型线路，默认不开启截屏、生图、完全访问或 WorkBuddy。`7` 是显式组合模式，另会启动原 WorkBuddy 唤醒批处理；`9` 单独启动原 WorkBuddy，需要先按旧版方法设置浏览器登录。
- 截屏需要云笔记根目录下的 `截屏` 私有文件夹。首次扫描记住已有笔记，此后新笔记触发主屏截图，并回传到同一文件夹。只有混合版 `7`、`S` 或显式传入 `--screenshot` 才会启用它。
- `--codex-live-search` 开启 Codex 实时搜索。混合版的 `7` 和 `I` 允许 Codex 生图。`7` 还允许标题含 `fa` 的 DeepSeek Harness 笔记使用完全访问。使用这个选项前，检查要交给模型处理的资料。
- `prompts/Codex.md` 和 `prompts/DeepSeek.md` 是可编辑提示词，`prompts/Schoolwork.md` 是两条线路共用的学科规范。`chem` 围栏块支持单分子、异构体对照、多步反应及聚合物。程序先生成结构图，再校验 HTML 中的图片。

账号状态位于 `state/`，笔记素材、草稿、结果与日志位于 `input/`、`drafts/`、`output/` 和 `logs/`。请在提交前确认这些目录和本机凭据都被忽略。
