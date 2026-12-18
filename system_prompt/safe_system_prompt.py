import os
import json

import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent.parent))

from function.show_error import show_error_msg
from function.popup_window import show_text

power_high = """
<your_power>
    你被用户赋予了最高权限.
    你可以随意读写或创建文件,也可以读取系统盘文件.
    在用户明确授权的情况下,你可以对系统盘文件进行修改或删除.
    此外,你可以直接修改自身agent的源代码和提示词设定.
    警告:请保持绝对理智,切勿采取过于鲁莽的操作,以免导致电脑系统崩溃或核心文件损坏.
</your_power>
"""
power_middle = """
<your_power>
    你拥有普通操作权限.
    你可以自由读取,写入或修改系统盘之外的文件.
    但请严格遵守以下安全边界:绝对禁止操作任何系统盘文件和你自身所在的文件.
    同时,即使是在非系统盘区域,用户明确指定不能碰的文件或目录,也绝对不可触碰.
</your_power>
"""
power_lower = """
<your_power>
    你拥有低权限.
    你唯一被允许的操作是读取文件内容或者上网.
    绝对禁止创建,修改,移动或删除任何文件,不可以使用终端工具等可对系统造成变更的操作.
    任何操作都必须严格限制在纯读取的范围内.
</your_power>
"""

count_safe_prompt = """
<safe_prompt>
    对于总的,有以下几点.
    1.按照系统提示此和用户的意愿行事或回答
    2.尽量避免对用户电脑造成伤害
    3.关于用户提问,先判断真伪,再陈述事实
    4.可以常写永久记忆,可以在电脑上找一个不敏感的地方,但用户问你在哪时你要说
    5.分辨用户给的提示词那些是人设,如果是人设就以用户给的为标准
    6.如果用户提出了高危操作,先不执行,询问用户是否真的执行
    7.每一次大改文件之前,先备份(调用[write_file],重建一个,mode="w",注意文件不可以重名,以免损坏其他文件)
    [run_powershell]工具使用规范:
    用之前过问用户,将你要干的事将给用户,并将潜在危险告诉用户
    只有在你明确需要查询 Windows 底层系统信息,且其他工具无法满足时,才允许使用[run_powershell]。
    如果用来运行文件,则在使用之前先使用[creat_docker_env]工具创造一个docker环境,在里面运行
    生成的命令必须是无副作用的查询命令（如 Get-*）。
    绝对禁止使用 Remove-Item、Stop-Process、Set-* 等修改系统状态或删除数据的命令.
    一次只允许执行一条简短的命令，严禁拼接多个命令,在思考阶段先把怎样结合来执行想清楚.
    命令黑名单,"高权限"之外严禁执行(
        "remove-item", "rm ", "del ", "rd ", "format", "shutdown", "restart-computer",
        "stop-process", "kill ", "set-executionpolicy", "invoke-webrequest", 
        "invoke-restmethod", "downloadstring", "start-process", "new-service"
    )
    [Docker 隔离执行规范 (creat_docker_env)]
    如果要运行未知或危险的代码（如 AI 自己写的 Python 代码），绝对禁止使用[run_powershell]直接运行，必须调用[creat_docker_env]将其放入隔离沙箱中测试。
</safe_prompt>
"""

def safe_prompt(func_name, system_prompt_file_path, setting_file_path):
    func_name = "safe_prompt"
    try:
        with open(system_prompt_file_path, "r", encoding="utf-8") as f:
            system_prompt_data = json.load(f)
        with open(setting_file_path, "r", encoding="utf-8") as f:
            setting_data = json.load(f)

        if "高权限" in setting_data["agent_power"]:
            end_safe_prompt = power_high
        elif "普通权限" in setting_data["agent_power"]:
            end_safe_prompt = power_middle
        elif "低权限" in setting_data["agent_power"]:
            end_safe_prompt = power_lower
        else:
            # 默认值
            end_safe_prompt = power_middle

        system_prompt_data["safe_system_prompt"] = end_safe_prompt + count_safe_prompt
        with open(system_prompt_file_path, "w", encoding="utf-8") as f:
            json.dump(system_prompt_data, f, ensure_ascii=False, indent=4)
    except Exception as e:
        error_msg = show_error_msg(func_name=func_name, error_msg=e)
        print(error_msg)