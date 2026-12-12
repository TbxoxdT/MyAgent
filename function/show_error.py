import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent.parent))

def show_error_msg(func_name, error_msg):
        the_error = f"[!] 函数[{func_name}]出错, 原因: {error_msg}"
        return the_error