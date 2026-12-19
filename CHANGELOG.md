# 更新日志

## v1.0.5 — 2026-12-19

**会自己找你聊天了**

### 新增

- **识图工具 `look_image`**：调用视觉模型看图片
  - 参数：`image_path`（图片完整路径）、`prompt`（想问的问题，不传则默认描述图片）
  - 单张图片上限 20MB，超过会提示先压缩
  - 和生图共用 `image_api` 配置（厂商、模型、key）
  - 调用时界面进度显示「正在识别图片」
- **空闲自动发话**：
  - 用户 120 秒不说话，AI 会主动找用户聊天（`IDLE_TIMEOUT = 120`）
  - 最多主动发话 3 次（`MAX_IDLE_TRIGGERS = 3`）
  - 3 次之后继续安静 120 秒，界面提示「程序将在 2 秒后自动关闭」，然后自动退出
  - 用户一发消息，计数清零重新算
  - 主动发话同样带着完整的历史记忆（从 `main_memory.json` 读取）
  - 这几项都是 `UI_main.py` 顶部的常量，想改直接改

### 完善

- 界面从 `ChatInterface` 换成 `Chatbot + Textbox` 手动管理 —— 因为 Timer 需要往聊天框里追加消息
- 系统提示词补充了 `creat_image` 和 `look_image` 的说明与注意事项
- 设置向导的模型列表里，`agnes` 新增 `agnes-image-2.5-flash` 选项
- `tool_calling.json` 及其 `resources/` 模板同步为 **13 个工具**
- 打字机效果从 60 次刷新改成 30 次（每次 0.015 秒），感觉更利落

### 修复

- 自动发话的 `triggered` 标记发完一轮后不复位，导致只会主动发 1 次、永远不会走到自动关闭 —— 已修
- `look_image` 之前只写进了工具说明书、没在 `work.py` 注册，模型调用会得到「未知工具」—— 已注册
- 提示词里「关于识图工具」的名称误写成 `[creat_image]`，应为 `[look_image]` —— 已改

### 升级提示

`tool_calling.json` 不在 zip 里，覆盖升级不会更新它。想让新工具生效，先删掉旧的再启动：

```powershell
Remove-Item '你的目录\MyAgent\tool_calling.json'
```

然后重新跑一次设置向导（把 `setting.json` 的 `had_setting` 改成 `false` 再启动），才能选到新加的视觉模型。
