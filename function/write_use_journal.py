import os

import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent.parent))

from function.show_error import show_error_msg
from function.popup_window import show_text

def power_up_journal(func_name, use_journal_path, log_msg):
    func_name = "power_up_journal"
    try:
        with open(use_journal_path, "a", encoding="utf-8") as f:
            f.write(log_msg)
    except Exception as e:
        error_text =show_error_msg(func_name=func_name, error_msg=e)
        show_text(error_text)