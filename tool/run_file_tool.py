import os
import subprocess

import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent.parent))

from function.show_error import show_error_msg

def run_file(file_path, file_args=None, encoding="utf-8"):
    func_name = "run_file"
    try:
        if not os.path.exists(file_path):
            return f"文件[{file_path}]不存在"

        if file_args is None:
            file_args = []
        
        cmd = [file_path] + list(file_args)
        
        use_result = subprocess.run(
            cmd, 
            capture_output=True, 
            text=True, 
            timeout=20,
            encoding=f"{encoding}", 
            errors="replace"
        )

        if use_result.returncode == 0:
            print(f"文件[{file_path}]执行完毕")
            out_msg = f"执行成功，标准输出: {use_result.stdout[:1000]}"
            return out_msg
        else:
            print(f"执行出错，退出码：{use_result.returncode}")
            err_msg = f"执行出错，退出码：{use_result.returncode}, 错误信息: {use_result.stderr[:1000]}"
            return err_msg

    except subprocess.TimeoutExpired:
        return f"执行文件[{file_path}]超时,可能卡死了,已强制终止"
    except Exception as e:
        error_text = show_error_msg(func_name=func_name, error_msg=e)
        return f"执行文件[{file_path}]错误,{error_text}"