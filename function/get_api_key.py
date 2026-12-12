import keyring

import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent.parent))

from function.show_error import show_error_msg

def get_user_api_key(func_name):
    func_name = "get_user_api_key"
    try:
        api_key = keyring.get_password("my_agent", "api_key")
        return api_key
    except Exception as e:
        show_error_msg(func_name=func_name, error_msg=e)
        return None