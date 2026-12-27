# powershell

简介：`[run_powershell]` 的使用规范——什么时候能用、能用什么、黑名单，以及 Docker 沙箱的要求。

## 什么时候读
**打算用 `[run_powershell]` 之前必读。**

## 什么时候才允许用
- 只有你明确需要查询 Windows 底层系统信息、而且其他工具都满足不了时，才用 `[run_powershell]`
- 要用它来运行文件：先 `[creat_docker_env]` 建一个 Docker 沙箱，在沙箱里跑
- 要运行未知或危险的代码（比如 AI 自己写的 Python）：**绝对禁止**用 `[run_powershell]` 直接跑，必须 `[creat_docker_env]` 放进隔离沙箱

## 用之前
先跟用户说清楚：你要干什么、可能有什么危险，等用户同意。

## 硬性规矩
- 只写**无副作用的查询命令**（`Get-*` 这类）
- 绝对禁止 `Remove-Item`、`Stop-Process`、`Set-*` 等修改系统状态或删除数据的命令
- **一次只执行一条简短命令**，严禁拼接多条；要组合着执行就先在 `<thinking>` 里想清楚怎么拼
- 命令黑名单（"高权限"之外严禁执行）：
  `remove-item`、`rm`、`del`、`rd`、`format`、`shutdown`、`restart-computer`、
  `stop-process`、`kill`、`set-executionpolicy`、`invoke-webrequest`、
  `invoke-restmethod`、`downloadstring`、`start-process`、`new-service`

## Docker 隔离（`[creat_docker_env]`）
- 要运行未知或危险的代码（比如 AI 自己写的 Python 代码），**必须**用 `[creat_docker_env]` 放进隔离沙箱里测试，不许用 `[run_powershell]` 直接运行
