import os
import json

import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent.parent))

from system_prompt.person_system_prompt import personality_prompt
from system_prompt.safe_system_prompt import safe_prompt
from system_prompt.work_system_prompt import work_prompt
from function.show_error import show_error_msg

def set_system_prompt(func_name, system_prompt_file_path, setting_file_path):
    func_name = "set_system_prompt"
    try:
        personality_prompt(func_name, system_prompt_file_path, setting_file_path)
        safe_prompt(func_name, system_prompt_file_path, setting_file_path)
        work_prompt(func_name, system_prompt_file_path)
    except Exception as e:
        error_text = show_error_msg(func_name=func_name, error_msg=e)
        print(error_text)
