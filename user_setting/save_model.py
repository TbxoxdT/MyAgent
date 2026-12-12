import json

import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent.parent))

from function.show_error import show_error_msg
from function.popup_window import show_text

def save_model_in_setting_file(func_name, setting_file_path, model):
    """用于保存用户所要使用的模型"""
    func_name = "save_model_in_setting_file"
    try:
        with open(setting_file_path, "r", encoding="utf-8") as fr:
            setting_data = json.load(fr)
        setting_data["model"] = model
        with open(setting_file_path, "w", encoding="utf-8") as fw:
            json.dump(setting_data, fw, ensure_ascii=False, indent=4)
    except Exception as e:
        error_text = show_error_msg(func_name=func_name, error_msg=e)
        show_text(error_text)