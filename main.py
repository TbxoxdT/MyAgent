#===== 第三方库 =====
import sys
import os
from dotenv import load_dotenv
import json
from pathlib import Path

#===== UI =====
from The_UI.UI_main import GUI

#===== global variable =====
func_name = "main"

#===== 路径 =====
# 根目录统一从 function/get_path.py 取, 这样打包成 exe 之后也取得对
from function.get_path import get_data_path

#===== global constant =====
SETTING_FILE = get_data_path("setting.json")
SYSTEM_PROMPT_FILE_PATH = get_data_path("total_system_prompt.json")
POWER_UP_JOURNAL_FILE = get_data_path("use_journal.txt")
MAIN_MEMORY_FILE_PATH = get_data_path("memory") / "main_memory.json"
TOOL_CALL_JSON_FILE_PATH = get_data_path("tool_calling.json")

#===== function =====
from function.show_error import show_error_msg
from function.get_api_key import get_user_api_key
from function.power_on_self_test import self_test
from function.boot_video import start_boot_video
from function.popup_window import show_text
from function.write_use_journal import power_up_journal

#===== user_setting =====
from user_setting.user_setting_main import user_setting

#===== mian_function_code =====
def main():
    global func_name

    # 开机自检
    power_up_status = self_test(
        func_name=func_name,
        setting_file_path=SETTING_FILE,
        system_prompt_file_path=SYSTEM_PROMPT_FILE_PATH,
        memory_file_path=MAIN_MEMORY_FILE_PATH,
        journal_file_path=POWER_UP_JOURNAL_FILE
    )
    if not power_up_status:
        return False

    # 自检完成: 后台开个线程全屏播开机视频(强制置顶, 按 ESC 退出),
    # 不阻塞后面的启动, 下面的界面照常加载
    start_boot_video()

    # 获取 API Key
    api_key = get_user_api_key(func_name=func_name)

    # 读取设置
    with open(SETTING_FILE, "r", encoding="utf-8") as setting_file:
        setting_data = json.load(setting_file)
    
    if not setting_data.get("had_setting"): 
        user_setting()
        #设置完后读取设置文件
        with open(SETTING_FILE, "r", encoding="utf-8") as setting_file:
            setting_data = json.load(setting_file)
            
        # 防呆设计：如果用户关掉了弹窗没保存，仍然没有配置，就直接退出
        if not setting_data.get("had_setting"):
            show_text("设置未完成")
            return False

    #提取用户设置参数
    base_url = setting_data.get("base_url")
    model = setting_data.get("model")

    if not base_url or not model:
        error_msg = "配置文件缺少 base_url 或 model, 请检查 setting.json"
        show_text(error_msg)
        return False

    # 启动 GUI 界面
    GUI(
        func_name=func_name,
        api_key=api_key,
        base_url=base_url,
        model=model,
        system_prompt_file_path=SYSTEM_PROMPT_FILE_PATH,
        memory_file_path=MAIN_MEMORY_FILE_PATH,
        tool_call_file_path=TOOL_CALL_JSON_FILE_PATH,
        setting_file_path=SETTING_FILE
    )
    return True

if __name__ == "__main__":
    # 打包成 exe 之后, 子进程会重新执行本程序, 这一行负责把子进程接住
    # (Gradio 内部可能起子进程, 没有它会反复启动自己)
    import multiprocessing
    multiprocessing.freeze_support()

    try:
        if not main():
            show_text("have unkown error")
            sys.exit(1)
        sys.exit(0)
    except Exception as e:
        func_name = "main"
        error_text = show_error_msg(func_name=func_name, error_msg=e)
        show_text(error_text)
        sys.exit(1)