from datetime import datetime

import os

import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent.parent))

from function.show_error import show_error_msg

def get_now_time():
    func_name = "get_now_time"
    try:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        weekday = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"][datetime.now().weekday()]
        return f"当前真实时间是：{now},{weekday}"
    except Exception as e:
        error_text = show_error_msg(func_name=func_name, error_msg=e)
        return f"查询时间失败,{error_text}"