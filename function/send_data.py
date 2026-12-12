from openai import OpenAI
import json

import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent.parent))

from function.show_error import show_error_msg
from function.get_path import get_data_path

SETTING_FILE = get_data_path("setting.json")
DEFAULT_TEMPERATURE = 0.7

def send_data(func_name, api_key, base_url, model, tool_call_msg, post_msg):
    func_name = "send_data"
    try:
        # 读取温度
        temperature = DEFAULT_TEMPERATURE
        if SETTING_FILE.exists():
            with open(SETTING_FILE, "r", encoding="utf-8") as f:
                setting_data = json.load(f)
            if setting_data.get("temperature") is not None:
                temperature = setting_data["temperature"]

        # 初始化客户端
        client = OpenAI(
            api_key=api_key,
            base_url=base_url
        )

        # 准备请求参数
        kwargs = {
            "model": model,
            "messages": post_msg,
            "temperature": temperature,
            "max_tokens": 8000
        }
        
        if tool_call_msg is not None:
            kwargs["tools"] = tool_call_msg

        response = client.chat.completions.create(**kwargs)
        
        return response.model_dump() 
        
    except Exception as e:
        show_error_msg(func_name=func_name, error_msg=e)
        return None