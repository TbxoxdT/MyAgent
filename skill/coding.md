# coding

简介：写代码 / 写脚本的做法——先看项目结构，再动手，改完自己测。

## 什么时候读
需要写脚本、写代码，或者用户让你根据这个项目改点东西时，先读这一篇。

## 这个项目怎么组织的
- `main.py`：启动入口（自检 → 读设置 → 起界面）
- `agent_function_main.py`：一次对话的总调度（写记忆标记 + 调模型 + 进工具循环）
- `function/`：底层功能，一个文件一件事（`sum_message.py` 拼消息、`send_data.py` 调模型、`work.py` 工具循环…）
- `tool/`：模型能调用的工具，一个文件一个工具
- `system_prompt/`：系统提示词（人设 / 安全 / 工作流程）
- `The_UI/`：网页界面（后端 `web_server.py`，前端在 `The_UI/web/`：index.html / style.css / app.js）
- 数据在程序目录：`setting.json`、`total_system_prompt.json`、`tool_calling.json`、`memory/`、`workspaces.json` 等

## 写代码的习惯
- 动手前先把相关的文件读一遍，别凭印象改
- 一个函数一件事、名字起清楚、关键地方写中文注释
- 有异常要捕获，给用户一句人话，不要直接崩
- **新增一个工具要连起来**：`tool/新工具.py` 写函数 → `tool_calling.json` 加说明（名字、参数、作用）→ `function/work.py` 的 `tools_map` 注册 + `TOOL_STATUS_TEXT` 加界面状态
- 新增或修改设置项：`The_UI/web_server.py` 的 `settings_view` / `save_settings` + `The_UI/web/index.html` 的设置行 + `app.js` 的读写

## 跑脚本 / 测试
- 跑系统里已有的文件：`[run_file]`
- 跑自己写的 Python、或者不信任的代码：先 `[creat_docker_env]` 建 Docker 沙箱，在沙箱里跑（见 powershell 那篇的规矩）
- 需要用 PowerShell：`[run_powershell]`，用之前先读 `powershell` 这一篇
- 测试脚本可以放到临时目录，测完删掉；要测的东西一定要真的跑一遍
