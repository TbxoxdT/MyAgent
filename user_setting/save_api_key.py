import keyring

import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent.parent))

from function.show_error import show_error_msg
from function.popup_window import show_text

def save_user_api_key_to_system(func_name, user_api_key):
    func_name = "save_user_api_key_to_system"
    try:
        keyring.set_password("my_agent", "api_key", user_api_key)
    except Exception as e:
        error_text = show_error_msg(func_name=func_name, error_msg=e)
        show_text(error_text)