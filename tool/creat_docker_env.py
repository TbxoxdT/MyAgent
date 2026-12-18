import subprocess
import tempfile
import os
import uuid

import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent.parent))

from function.show_error import show_error_msg

def creat_docker_env(code_string: str):
    func_name = "run_in_docker"
    container_name = f"agent_sandbox_{uuid.uuid4().hex[:8]}"
    
    # 1. 创建一个临时目录，把代码写进去
    with tempfile.TemporaryDirectory() as temp_dir:
        code_file_path = os.path.join(temp_dir, "main.py")
        with open(code_file_path, "w", encoding="utf-8") as f:
            f.write(code_string)

        # 2. 组装 Docker 命令（缩进已修复，安全限制已拉满）
        docker_cmd = [
            "docker", "run", "--rm",
            "--name", container_name,
            "--network", "none",                       # 🚫 彻底断网
            "--memory", "512m",
            "--cpus", "1.0",
            "--read-only",
            "--security-opt", "no-new-privileges",     # 🔒 防提权
            "--tmpfs", "/tmp:size=64m",
            "--tmpfs", "/app/__pycache__:size=16m",
            "--cap-drop", "ALL",
            "-v", f"{temp_dir}:/app:rw",
            "-w", "/app",
            "python:3.10-slim",
            "python", "main.py"
        ]

        try:
            # 3. 执行，并设置超时
            result = subprocess.run(
                docker_cmd,
                capture_output=True,
                text=True,
                timeout=15,
                encoding="utf-8"
            )
            
            output = result.stdout.strip()[:1000]
            error = result.stderr.strip()[:1000]
            
            if result.returncode == 0:
                return f"代码沙箱执行成功:\n{output}"
            else:
                return f"代码沙箱报错:\n{error}"
                
        except subprocess.TimeoutExpired:
            return "【超时】代码执行时间过长，已强制终止沙箱。"
        except Exception as e:
            error_text = show_error_msg(func_name=func_name, error_msg=e)
            return f"沙箱执行失败: {error_text}"
            
        finally:
            # 🔪 终极兜底：无论发生什么，强行清理可能残留的容器
            subprocess.run(["docker", "rm", "-f", container_name], capture_output=True)