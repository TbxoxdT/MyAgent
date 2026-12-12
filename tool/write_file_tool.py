import os

import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent.parent))

from function.show_error import show_error_msg

def write_file(file_path, write_message, mode="a", encoding="utf-8"):
    """mode分为a和w"""
    func_name = "write_file"
    try:
        if not os.path.exists(file_path):
            return f"文件[{file_path}]不存在"
        with open(file_path, f"{mode}", encoding=f"{encoding}") as f:
            f.write(write_message)
        return f"成功向文件[{file_path}]写入内容"
    except Exception as e:
        error_text = show_error_msg(func_name=func_name, error_msg=e)
        return f"error:{error_text}"