# 更新日志

## v1.0.4 — 2026-12-19

**会画图了**

### 新增

- **生图工具 `creat_image`**：调用图像生成 API，按提示词画图并保存到指定路径
  - 参数：`save_file_path`（保存的完整路径）、`prompt`（提示词）、`size`（尺寸，默认 `1024x1024`）
  - 独立配置：可以在设置向导里单独填一个生图 API（厂商 / 模型 / key），和主对话模型分开
  - key 存在系统凭据库的 `image_agent` → `image_api_key`，不写明文文件
- **设置向导新增视觉模型 / 生图 API 配置**：
  - 先问「你有没有视觉模型 api key」，选「无」就跳过后续问题
  - 选「有」则依次选服务商（17 家，含 agnes）、模型、填 key
  - `setting.json` 新增 `image_api` 配置块：`have_image_api` / `image_api_key_base_url` / `image_api_model`

### 完善

- `work.py` 注册 `creat_image`，界面进度会显示「正在生成图片」
- `tool_calling.json` 及其 `resources/` 模板同步为 **12 个工具**
- `resources/setting.json` 模板加入 `image_api` 骨架

### 修复

- 修复 `creat_image` 里 `response_format` 传了两遍的问题（参数一次 + `extra_body` 一次），现在只传一次
- 修复设置向导里「无视觉模型 api」分支的变量未初始化问题（含选项文案与判断条件不一致，已改成用 `CHOOSE_IMAGE_API[0]` 判断）
- 修复 `save_image_api_key` 在旧版 `setting.json` 上没有 `image_api` 键时会 `KeyError` 的问题
- 修复向导汇总里下载文件夹拼接 `Path` 对象报错的问题
- 修复视觉模型下拉列表错用了主模型服务商的问题

### 升级提示

旧版本的 `setting.json` 里没有 `image_api` 这一块，程序会自动补上。想配置生图功能，需要重新跑一次设置向导（`had_setting` 为 `true` 时不会自动弹）：

- 把 `setting.json` 里的 `had_setting` 改成 `false`，再启动程序，就会重新弹向导
- 或者直接用源码运行 `user_setting/user_setting_main.py`

不想用生图的话，向导里选「无视觉模型api_key」即可。
