import os
import json
import requests

import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent.parent))

from function.show_error import show_error_msg
from function.get_api_key import get_user_api_key
from function.send_data import send_data
from function.popup_window import show_text
from function.write_use_journal import power_up_journal
from function.get_time import get_time_now
from function.first_run import ensure_data_files
from user_setting.user_setting_main import user_setting

def self_test(func_name, setting_file_path, system_prompt_file_path, memory_file_path, journal_file_path):
    func_name = "self_test"

    # 获取日期准备写日志
    now_time = get_time_now(func_name=func_name)
    start_test_msg = "\n"+now_time
    power_up_journal(func_name=func_name, use_journal_path=journal_file_path, log_msg=start_test_msg)

    # 0. 首次运行: 缺的数据文件先从出厂模板(resources/)补齐
    #    只在"不存在"或"是空文件"时才复制, 已经有内容的绝不动
    fixed_files = ensure_data_files(func_name=func_name)
    if fixed_files:
        fixed_msg = " 首次运行, 补齐文件: " + ", ".join(fixed_files)
        power_up_journal(func_name=func_name, use_journal_path=journal_file_path, log_msg=fixed_msg)
        
    # 1. 检查配置文件是否存在
    if not os.path.exists(setting_file_path):
        setting_data = {
            "had_setting": False
        }
        with open(setting_file_path, "w", encoding="utf-8") as f:
            json.dump(setting_data, f, ensure_ascii=False, indent=4)
        setting_file_msg = " "+"未发现setting_file,已重建"
        power_up_journal(func_name=func_name, use_journal_path=journal_file_path, log_msg=setting_file_msg)
    else:
        setting_file_msg = " "+"setting_file存在"
        power_up_journal(func_name=func_name, use_journal_path=journal_file_path, log_msg=setting_file_msg)
        
    # 2. 读取配置文件
    try:
        with open(setting_file_path, "r", encoding="utf-8") as f:
            setting_data = json.load(f)
    except Exception as e:
        show_text(f"配置文件读取失败，可能格式损坏：{e}")
        return False

    # 3. 检查配置状态是否完整
    # 只要不是纯正的 True，就强制重置为 False，防止字符串 "False" 骗过程序
    if setting_data.get("had_setting") is not True:
        setting_data["had_setting"] = False
        with open(setting_file_path, "w", encoding="utf-8") as f:
            json.dump(setting_data, f, ensure_ascii=False, indent=4)
        user_setting()
        return True #如果用户尚未配置, 直接返回 True 跳过连通测试, 让主程序去弹让用户设置的函数

    # 接第3步, 如果had_setting为False则让用户设置
    with open(setting_file_path, "r", encoding="utf-8") as f:
        setting_data = json.load(f)
    if setting_data["had_setting"] is False:
        user_setting()

    # 4. 检查 API Key
    api_key = get_user_api_key(func_name=func_name)
    if not api_key:
        api_key_msg = " "+"api_key缺失"
        show_text(api_key_msg)
        power_up_journal(func_name=func_name, use_journal_path=journal_file_path, log_msg=api_key_msg)
        return False
    else:
        api_key_msg = " "+"api_key存在"
        power_up_journal(func_name=func_name, use_journal_path=journal_file_path, log_msg=api_key_msg)

    # 5. 检查系统提示词文件
    if not os.path.exists(system_prompt_file_path):
        # 建一个三个字段都是 null 的空壳(向导会填满).
        # 不能写成空文件, 那样后面 json.load 会直接报错
        with open(system_prompt_file_path, "w", encoding="utf-8") as f:
            json.dump({
                "personality_system_prompt": None,
                "safe_system_prompt": None,
                "work_system_prompt": None
            }, f, ensure_ascii=False, indent=4)
        system_prompt_msg = " "+"系统提示词文件缺失,已补全,请重新设置"
        power_up_journal(func_name=func_name, use_journal_path=journal_file_path, log_msg=system_prompt_msg)
    else:
        system_prompt_msg = " "+"系统提示词文件存在"
        power_up_journal(func_name=func_name, use_journal_path=journal_file_path, log_msg=system_prompt_msg)

    # 6. 检查历史记忆文件(只检查常用记忆, 临时记忆和永久记忆不检查)
    if not os.path.exists(memory_file_path):
        # 记忆是"数组", 空文件同样会让 json.load 报错, 所以写 []
        with open(memory_file_path, "w", encoding="utf-8") as f:
            json.dump([], f, ensure_ascii=False, indent=4)
        memory_msg = " "+"常用记忆文件缺失,已补全"
        power_up_journal(func_name=func_name, use_journal_path=journal_file_path, log_msg=memory_msg)

    # 6. 连通性测试（只有 had_setting 是 True 才会走到这里）
    try:
        base_url = setting_data.get("base_url")
        model = setting_data.get("model")
        
        if not base_url or not model:
            baseurl_or_model = " "+"配置不完整,缺少base_url或model,请重新设置"
            power_up_journal(func_name=func_name, use_journal_path=journal_file_path, log_msg=baseurl_or_model)
            show_text(baseurl_or_model)
            return False
        else:
            baseurl_or_model = " "+"配置基本完整"
            power_up_journal(func_name=func_name, use_journal_path=journal_file_path, log_msg=baseurl_or_model)

        clean_base_url = base_url.rstrip("/") + "/models"
        response = requests.get(url=clean_base_url, timeout=10)

        if response.status_code in {200, 403, 401, 400, 302, 201}:
            requests_mag = " "+f"连通正常,状态码{response.status_code}"
            power_up_journal(func_name=func_name, use_journal_path=journal_file_path, log_msg=requests_mag)
            return True
        elif response.status_code == 404:
            error_msg = " "+"网址无效, 请确认base_url"
            power_up_journal(func_name=func_name, use_journal_path=journal_file_path, log_msg=error_msg)
            show_text(error_msg)
            return False
        else:
            error_msg = " "+"API连通性测试失败"
            power_up_journal(func_name=func_name, use_journal_path=journal_file_path, log_msg=error_msg)
            show_text(error_msg)
            return False
    except requests.Timeout as e:
        error_msg = " "+f"连接超时{e}"
        power_up_journal(func_name=func_name, use_journal_path=journal_file_path, log_msg=error_msg)
        show_text(error_msg)
        return False
    except Exception as e:
        error_msg = " "+f"连通性测试失败,error:{e}"
        power_up_journal(func_name=func_name, use_journal_path=journal_file_path, log_msg=error_msg)
        show_text(error_msg)
        return False