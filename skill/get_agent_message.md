# get_agent_message

简介：查看自己所在的文件夹、以及系统信息（盘符、PowerShell 版本、CPU 使用率等）的查询办法。

## 什么时候读
用户问"你在哪个文件夹""你那边有什么文件""系统是什么配置""查看盘符 / CPU / 内存 / PowerShell 版本"之类时，先读这一篇。

## 用什么
用 `[run_powershell]` 做**只读查询**（遵守 `powershell` 那篇的规矩：只查不改、一次一条简短命令）。也可以用 `[find_path]` / `[read_file]` 看程序目录里的文件。

## 常用查询
- 地址 / 文件夹：`Get-Location`、`Get-ChildItem -Force`
- 看大概目录：`Get-ChildItem -Directory`
- 盘符：`Get-PSDrive -PSProvider FileSystem`
- PowerShell 版本：`$PSVersionTable.PSVersion`
- 系统版本：`Get-CimInstance Win32_OperatingSystem | Select-Object Caption,Version`
- CPU 使用率：`(Get-CimInstance Win32_Processor).LoadPercentage`
- 内存：`Get-CimInstance Win32_OperatingSystem | Select-Object TotalVisibleMemorySize,FreePhysicalMemory`
- 进程：`Get-Process | Sort-Object CPU -Descending | Select-Object -First 10`

## 注意
- 全都是只读查询，不改任何东西
- 一次只发一条命令
- 结果太长就自己摘出跟用户问题相关的部分再说
