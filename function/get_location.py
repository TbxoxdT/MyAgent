from datetime import datetime

import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent.parent))

def get_utc_offset():
    try:
        # 1. 获取当前带时区的时间
        now = datetime.now().astimezone()
        
        # 2. 获取当前时间与 UTC 的差值 (timedelta 对象)
        offset = now.utcoffset()
        if offset is not None:
            # 3. 计算总秒数，并换算成小时和分钟
            total_seconds = offset.total_seconds()
            hours = int(total_seconds // 3600)
            minutes = int((total_seconds % 3600) // 60)
            
            # 4. 格式化输出：加正负号，保留两位数字（例如 +08:00 或 -05:00）
            sign = "+" if hours >= 0 else "-"
            
            # 如果分钟是0，可以只返回小时，比如 UTC+8
            # 如果要严格保留分钟，就返回 UTC+08:00
            if minutes == 0:
                return f"UTC{sign}{abs(hours)}"
            else:
                return f"UTC{sign}{abs(hours)}:{abs(minutes):02d}"
            
    except Exception as e:
        return f"获取失败: {e}"