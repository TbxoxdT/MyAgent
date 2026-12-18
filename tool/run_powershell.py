import subprocess

import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent.parent))

from function.show_error import show_error_msg

def run_powershell(command: str):
    """执行 PowerShell 命令并返回结果"""
    func_name = "run_powershell"
    
    try:
        # 强行拦截所有具有破坏性或提权性质的指令
        command_lower = command.lower()
        forbidden_keywords = [
            "remove-item", "rm ", "del ", "rd ", "format", "shutdown", "restart-computer",
            "stop-process", "kill ", "set-executionpolicy", "invoke-webrequest", 
            "invoke-restmethod", "downloadstring", "start-process", "new-service"
        ]
        
        for keyword in forbidden_keywords:
            if keyword in command_lower:
                return f"【权限拒绝】出于系统安全考虑，拦截包含高危关键词 [{keyword}] 的 PowerShell 指令！"

        # 使用 -NoProfile 和 -NonInteractive 加快启动并防止卡死
        result = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", command],
            capture_output=True,
            text=True,
            timeout=15,  # 15秒超时限制
            encoding="gbk",  # Windows 中文环境 PowerShell 输出通常是 gbk
            errors="replace"
        )

        # 截断输出，防止 Token 爆炸
        stdout = result.stdout.strip()[:1500]
        stderr = result.stderr.strip()[:1500]

        if result.returncode == 0:
            if not stdout:
                return "PowerShell 命令执行成功，但没有任何输出结果。"
            return f"执行成功，输出如下:\n{stdout}"
        else:
            return f"执行出错，错误码:{result.returncode}\n错误信息:\n{stderr}"

    except subprocess.TimeoutExpired:
        return "【执行超时】PowerShell 命令执行超过 15 秒，已强制终止（可能陷入了死循环或等待用户输入）。"
    except Exception as e:
        error_text = show_error_msg(func_name=func_name, error_msg=e)
        return f"执行PowerShell命令[{command}]发生异常,{error_text}"