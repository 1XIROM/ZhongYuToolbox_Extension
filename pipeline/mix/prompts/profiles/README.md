# 线路专属提示词

每个线路可在 `model-keys.local.toml` 中设置 `prompt_profile = "名称"`，对应本目录下的 `名称.md`。

专属文件只允许修改写作风格、详细程度、上下文偏好和绘图偏好。程序始终在其前面注入 `FixedSafety.md` 与 `FixedAttachments.md`，这两部分不可覆盖。
