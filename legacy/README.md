# 已废弃的 Windows 答题启动器

归档保存 `答题-Codex.bat`、`答题-DeepSeek.bat`、`答题-WorkBuddy-图片唤醒.bat`、`答题-WorkBuddy-笔记唤醒.bat`。日常使用仓库根目录的 `答题-混合版.bat` 或 `答题-WorkBuddy.bat`。当前入口见 [仓库 README](../README.md)。下文保存旧版用法，供查阅历史配置。

### 答题-DeepSeek.bat 会做什么

**DeepSeek harness 的常驻入口**：双击就是一条常驻流水线，全程不碰界面、不需要人守着。当前入口与配置见仓库根目录的 README。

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
| 笔记答题（DeepSeek）（历史） | `input/` 下出现新目录且 `resources.json` 可解析；`cloud-seen` / `wake_note_seen` / `uploaded` / `answer-ledger` 任一有记录就跳过 | `note_answer.py` 调 DSH 或 HTTP 接口 |

**③ 答案落到哪、谁来上传**

| 链路 | 产物 | 会不会自动上云 |
| --- | --- | --- |
| Codex 自动答题 | `output/<编号> <概述>.html`（已过 `render --check`） | 会：html2note 立刻转 PDF 上传 |
| 两个唤醒脚本 | 同上，由被唤醒的助手按 `AGENTS.md` 走完 publish | 会 |
| 笔记答题（DeepSeek）（历史） | `output/<编号> <概述>.html`（已过 `render --check`；3 次仍不过则发「无法作答」页） | 会：watcher 立刻转 PDF 上传 |

四条链路里只有「笔记答题」是全自动的：模型只写 Markdown 草稿，渲染、校验、发布都由脚本按同一套规则执行，
不过就重写，再不过就发一页说明——所以每条笔记一定留一个 HTML，不会静默漏掉。
如果希望人工复核后再发，加 `/no-upload` 只出 HTML，看完再让 watcher 处理。

自动答题还需要工作区里有一份 `AGENTS.md`（`codex-wake.ps1` 的提示词要求 Codex「按工作区 AGENTS.md 的流程」执行，Codex 每次会话也会自动加载它）。发布版自带的是 `pipeline/AGENTS.md`；如果你的流水线目录在别处，把它复制过去并改掉里面的命令前缀。

四类的 8088 服务是同一个：先开网页再启动链路（或反过来）都不会重复起进程，脚本会打印 `[skip ] 8088 already listening`。只想看网页却开了链路，会多留一个 watch 进程在后台轮询；反之只看网页不开链路，自动上传和云笔记同步就不会发生。各脚本都支持 `/dry`（例如 `仅网页-打开Toolbox.bat /dry`），只打印动作不启动。

旧版 Windows 脚本默认使用仓库内的 `pipeline/`，与当前工作目录和盘符无关。已有独立流水线时，可设置 `ZY_WB_PIPELINE_DIR` 指向包含 `html2note.js` 的目录。`ZY_WB_SCAN_ROOT` 可选，用来扫描存放多个流水线的父目录。Codex 优先从 PATH 查找，可用 `ZY_CODEX_CMD`、`ZY_CODEX_PROFILE` 覆盖；WorkBuddy 可用 `ZY_WORKBUDDY_EXE` 指定安装位置。

归档脚本从 `legacy/` 的上一级定位仓库。

脚本内容刻意保持**纯 ASCII**：cmd 按系统代码页解析批处理，UTF-8 中文注释会被读成乱码并当成命令执行，`rem` 注释里的尖括号还会被当成输入/输出重定向。

打开页面、用你自己的账号登录后，各模块按页签使用。`pipeline/html2note.js` 也是连这个 9222 + 8088 页面来复用登录态。

