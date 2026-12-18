# 更新日志

## v1.0.3 — 2026-12-18

**工具更多了，底线也更硬了**

### 新增

- **`find_path`** —— 把原来的 `find_file_path` 和 `find_dir_path` 合并成一个工具，查找逻辑重写：路径不完整时也能找、支持通配符、会跳过 `windows` / `program files` 这类目录，避免扫全盘卡死
- **`run_powershell`** —— 执行 PowerShell 命令（15 秒超时，输出截断到 1500 字）。带危险关键词黑名单（`remove-item`、`format`、`shutdown`、`stop-process`、`set-executionpolicy` 等），命中就直接拒绝
- **`creat_docker_env`** —— 把 AI 写的 Python 代码放进 Docker 沙箱跑：断网、只读根文件系统、512MB 内存、1 核 CPU、`--cap-drop ALL`、15 秒超时，跑完自动删容器

### 移除

- `find_file_path`、`find_dir_path` —— 已被 `find_path` 取代

### 安全

- 安全提示词新增 `run_powershell` 使用规范：用前先问用户、说明要干什么和潜在危险；只允许无副作用的查询命令；黑名单只在高权限下可以放行
- 新增 Docker 隔离规范：未知或危险的代码必须用 `creat_docker_env` 放进沙箱，不许用 `run_powershell` 直接跑

### 变更

- 记忆上限 `MAX_MEMORY_LEN`：200 → 300（能多留几十轮对话）
- `creat_file` 的 `encoding` 参数加了默认值 `utf-8`
- 人设提示词：工作模式遇到有歧义的任务先问用户；聊天模式回答可以尽量长一些
- 工作流提示词：路径不完整时用 `find_path` 查找；`run_file` 只跑系统文件，不是系统文件的用 `run_powershell`

### 修复

- `resources/tool_calling.json` 模板之前停在 8 个工具，全新安装会拿到缺工具的表——已同步成 11 个

### 升级提示

`tool_calling.json` 是运行时文件，**不在 zip 里**。你本地已经有一份的话，覆盖升级不会更新它。想让新工具生效，先删掉它再启动：

```powershell
Remove-Item '你的目录\MyAgent\tool_calling.json'
```

另外 `find_file_path` / `find_dir_path` 已经删了，旧配置里如果还写着它们，会被当成未知工具。
