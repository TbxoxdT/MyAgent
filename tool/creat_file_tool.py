import os

import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent.parent))

from function.show_error import show_error_msg

def creat_file(file_path: str, encoding: str = "utf-8"):
    func_name = "creat_file"
    try:
        if os.path.exists(file_path):
            return f"该文件路径[{file_path}]上已存在文件"
        with open(file_path, "x", encoding=f"{encoding}") as f:
            f.write("")
        return f"文件创建成功, 路径[{file_path}]"
    except Exception as e:
        error_text = show_error_msg(func_name=func_name, error_msg=e)
        return f"error:{error_text}"