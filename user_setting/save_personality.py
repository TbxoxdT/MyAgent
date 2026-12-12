import json

import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent.parent))

from function.show_error import show_error_msg
from function.popup_window import show_text

def save_personality_in_setting_file(func_name, system_prompt_file_path, personality_text):
    """用于保存用户选择的或者自定义的人设"""
    func_name = "save_personality_in_setting_file"
    try:
        with open(system_prompt_file_path, "r", encoding="utf-8") as fr:
            setting_data = json.load(fr)
        # system_prompt 是个字典, 直接按 key 存
        setting_data["personality_system_prompt"] = personality_text
        with open(system_prompt_file_path, "w", encoding="utf-8") as fw:
            json.dump(setting_data, fw, ensure_ascii=False, indent=4)
    except Exception as e:
        error_text = show_error_msg(func_name=func_name, error_msg=e)
        show_text(error_text)