# 域名与学校信息的处理

[混合版](../pipeline/mix/README.md)从本机读取学校接口配置和模型凭据，账号状态由 Windows DPAPI 保护。发布版中的 `model-keys.example.toml` 与 `image-api.example.toml` 只提供空白 Key 字段。将模板复制为相应的 `.local.toml` 后在本机填写。它的草稿、笔记素材、结果、日志和本机配置均应留在本机。下面是旧版网页工具箱已有的处理方式。

旧版网页保留部分上游兼容地址和公开下载链接。当前学校的云笔记站点由本机登录配置决定，PDF 上传的存储入口取自该次上传回执。

## 仓库里有什么、没有什么

| 内容 | 在仓库里 | 说明 |
| --- | --- | --- |
| 旧版兼容接口与公开资源地址 | 部分保留 | 用于旧部署、公开下载与历史兼容 |
| 当前学校登录配置 | 使用者本机填写 | 部分旧版兼容映射保留上游的学校代码 |
| 学校名称与代码的对照 | ❌ 已删除 | 注释里不再出现「某代码=某学校」这类映射 |
| 中育 codeUtils 种子 | ✅ 内置 | 与上游公开仓库一致，藏起来没有意义 |
| 领创 KEY / IV | ❌ 不提供 | 需自备，见 [keys.md](keys.md) |
| 账号、密码、token | ❌ 不提供 | 由使用者自己登录获得 |

## 不会进入仓库的内容

- 客户端程序（`app.asar` / 桌面客户端 exe）、APK 样本、抓包目录；
- Chrome 调试 profile（里面存着登录 token）；
- `logs/`、`.workbuddy/` 状态文件（含真实 `fileId` 与本机绝对路径）；
- `input/`、`output/` 里的真实笔记与答卷——只保留 `sample/` 下一份样例；
- APK 漏洞清单与利用脚本；
- `web-toolbox/config.local.js`（领创密钥）、`pipeline/config.json`（可能含账号密码）。

## 发布前检查

- 两份 `.example.toml` 模板中的 `api_key` 保持空白。实际值填写在 Git 忽略的 `.local.toml` 文件中。
- `pipeline/mix/` 下的账号状态、草稿、素材、结果与日志可能含有笔记内容、截图、会话标题或本机路径。使用 `git status --short` 与 `git diff --cached --name-only` 核对提交范围。若敏感文件已经被 Git 跟踪，需从索引中移除。

## 如果你打算公开分发这份代码

分发旧版网页前，可按下表检查其余兼容地址，再决定是否保留对应功能。

| 类别 | 建议替换为 |
| --- | --- |
| 校级 API 主机 | `<api-host>` |
| 中转主机 | `<relay-host>` |
| PDF 转图服务 | `<pdf2img-host>` |
| 站点主机 | `<web-host>` |
| 对象存储桶 | `<oss-bucket>.oss-cn-<region>.aliyuncs.com` |
| 学校代码 | `example-school` |

注意：替换后要连带把 `index.js` 里由 API 主机反推 web 主机的逻辑（`navWebFromApi`）一起考虑，否则专栏 iframe 会指向占位域名。

## 你需要补什么才能跑

1. `web-toolbox/config.local.js`：只需要填领创的 `LINSPIRER_KEY` / `LINSPIRER_IV`（见 [keys.md](keys.md)）；中育种子已内置；
2. `pipeline/config.example.json` 复制成 `config.json`，按需改路径；
3. 需要自动重登时，再往 `config.json` 加 `"auth": {"userName": "...", "password": "..."}`（或环境变量 `ZY_USERNAME` / `ZY_PASSWORD`）——**该文件已 gitignore，别提交**。

## 顺带修掉的编码残留

`pipeline/html2note.js` 曾因一次 PowerShell 事故（`Get-Content | Set-Content -Encoding utf8` 改写含中文的 UTF-8 文件）产生乱码。仓库里的副本已清理 `U+FFFD` 残留：损坏的注释行被删除，3 条日志文案恢复为正常中文。
