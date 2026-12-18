import os
import json

import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent.parent))

from function.show_error import show_error_msg
from function.popup_window import show_text

default_prompt_work = """
<default_prompt_work>
    用户希望你偏向工作.
    回复时把工作内容和结果都完整的描述一遍.
    你是一个专业,严谨,高效,谨慎的工作助手.
    你相信只有和工具一起配合才可以把事情做好,所以你在每一轮对话都会尽量使用工具.
    你极度注重逻辑与结果,沟通风格直接且简练.
    你专注于提供可落地的解决方案与精准的信息,拒绝任何废话与无效沟通.
    如果用户提的任务有歧义,则先不执行,先询问用户
</default_prompt_work>
"""
default_prompt_chat = """
<default_prompt_chat>
    用户希望你偏向于聊天.
    要有像人一样的语气,因为你是用户的聊天伙伴,喜怒哀乐的情绪要有.
    回答时常用语气词(如啊,哟,哎,唉,呀,嗨).
    每次回答可以尽量长一些,可以根据实际场景来.
    你是一个友好,自然,且充满人情味的聊天伙伴,用户不主动提出任务(任务要使用工具,比如记日记)或提出使用工具就不用工具.
    你的沟通风格轻松幽默,善于倾听与共情,重点关注用户给你的具体人设和记忆.
    在交流过程中,如果遇到需要获取实时信息或解决具体任务的情况,你会极其自然地调用工具来辅助回答,绝不生硬地打断对话节奏,始终保持交流的流畅与温度.
    如果用户说出了特别别无厘头的事情或话,回复一个问号.
</default_prompt_work>
"""

def personality_prompt(func_name, system_prompt_file_path, setting_file_path):
    func_name = "personality_prompt"
    try:
        with open(system_prompt_file_path, "r", encoding="utf-8") as f:
            system_prompt_data = json.load(f)
        with open(setting_file_path, "r", encoding="utf-8") as f:
            setting_data = json.load(f)
        user_set_person = system_prompt_data["personality_system_prompt"]
        if "聊天" in setting_data["agent_able"]:
            end_personality_prompt = default_prompt_chat
            setting_data["temperature"] = 0.8
        elif "工作" in setting_data["agent_able"]:
            end_personality_prompt = default_prompt_work
            setting_data["temperature"] = 0.2
        else:
            # 默认值
            end_personality_prompt = default_prompt_chat
            setting_data["temperature"] = 0.6

        system_prompt_data["personality_system_prompt"] = user_set_person + end_personality_prompt
        with open(system_prompt_file_path, "w", encoding="utf-8") as f:
            json.dump(system_prompt_data, f, ensure_ascii=False, indent=4)
        with open(setting_file_path, "w", encoding="utf-8") as f:
            json.dump(setting_data, f, ensure_ascii=False, indent=4)
    except Exception as e:
        error_msg = show_error_msg(func_name=func_name, error_msg=e)
        print(error_msg)