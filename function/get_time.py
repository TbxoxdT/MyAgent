from datetime import datetime

import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent.parent))

from function.show_error import show_error_msg
from function.popup_window import show_text

def get_time_now(func_name):
    func_name = "get_time_now"
    try:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        weekday = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"][datetime.now().weekday()]
        return f"{now},{weekday}"
    except Exception as e:
        error_text = show_error_msg(func_name=func_name, error_msg=e)
        show_text(error_text)
        return f"查询时间失败,错误{e}"