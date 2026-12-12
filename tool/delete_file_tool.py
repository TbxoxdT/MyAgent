import os

import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent.parent))

from function.show_error import show_error_msg

def delete_file(file_path):
    func_name = "delete_file"
    try:
        if not os.path.exists(file_path):
            return f"该文件路径[{file_path}]上不存在文件"
        os.remove(file_path)
        return f"文件删除成功,路径[{file_path}]"
    except PermissionError:
        return f"没有权限删除该文件[{file_path}](可能文件正被占用或受保护)"
    except Exception as e:
        error_text = show_error_msg(func_name=func_name, error_msg=e)
        return f"删除失败,原因:{error_text}"
    