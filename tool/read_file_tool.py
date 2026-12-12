import os

import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent.parent))

from function.show_error import show_error_msg

def read_file(file_path, encoding):
    func_name = "read_file"
    try:
        if not os.path.exists(file_path):
            return f"文件[{file_path}]不存在"
        with open(file_path, "r", encoding=f"{encoding}") as f:
            file_msg = f.read()
        return f"文件读取成功,内容{file_msg}"
    except Exception as e:
        error_text = show_error_msg(func_name=func_name, error_msg=e)
        return f"error:{error_text}"