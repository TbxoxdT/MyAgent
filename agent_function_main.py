#===== 第三方库 =====
import json
import os
import time

#===== function =====
from function.show_error import show_error_msg
from function.send_data import send_data
from function.sum_message import requests_total_message
from function.work import work
from function.add_memory import add_memory
from function.get_path import get_data_path

#===== global variable =====
use_tool_step = 0
wait_loop = 0

#===== global constant =====
MAX_USE_TOOL_STEP = 15
MAX_WAIT_LOOP = 5
INSULATION_CMD = {"INSULATION_CMD": "以此条信息至结束提示为一轮对话"}
INSULATION_CMD_END = {"INSULATION_CMD_END": "一轮结束"}


def read_max_use_tool_step():
    """单轮对话最多用多少次工具: 读 setting.json 里的 max_use_tool_step, 没有/写错就用默认 15"""
    try:
        with open(get_data_path("setting.json"), "r", encoding="utf-8") as f:
            setting_data = json.load(f)
        value = int(setting_data.get("max_use_tool_step", MAX_USE_TOOL_STEP))
        if value >= 1:
            return value
    except Exception:
        pass
    return MAX_USE_TOOL_STEP


def function_main(message, history, func_name, api_key, base_url, model, system_prompt_file_path, memory_file_path, tool_call_file_path, status_callback=None, error_callback=None, stream_callback=None, max_use_tool_step=None):
    func_name = "function_main"

    # 单轮对话最大工具调用次数: 没传就读设置(用户在设置里可以改)
    if max_use_tool_step is None:
        max_use_tool_step = read_max_use_tool_step()
    else:
        try:
            max_use_tool_step = max(1, int(max_use_tool_step))
        except Exception:
            max_use_tool_step = MAX_USE_TOOL_STEP

    def report_error(error_text):
        if error_callback is not None:
            try:
                error_callback(str(error_text))
            except Exception:
                pass

    try:
        # 加轮首提示
        add_memory(
            func_name=func_name, 
            memory_file_path=memory_file_path, 
            add_memory_msg=INSULATION_CMD
        )

        # 将用户发来的信息存进历史记录里面(顺便记一下时间, 界面在用户气泡右下角显示)
        add_memory(
            func_name=func_name, 
            memory_file_path=memory_file_path, 
            add_memory_msg={"role": "user", "content": message, "time": time.strftime("%Y-%m-%d %H:%M:%S")}
        )

        # 获得历史记忆和tool_call
        total_msg, tool_call_json = requests_total_message(
            message=message,
            system_prompt_file_path=system_prompt_file_path,
            memory_file_path=memory_file_path,
            tool_call_file_path=tool_call_file_path,
            insulation_cmd=INSULATION_CMD,
            insulation_cmd_end=INSULATION_CMD_END
        )

        # 通知界面: 开始想了
        if status_callback is not None:
            try:
                status_callback("正在思考…")
            except Exception:
                pass

        # 发送第一次请求
        res = send_data(
            func_name=func_name,
            api_key=api_key,
            base_url=base_url,
            model=model,
            tool_call_msg=tool_call_json,
            post_msg=total_msg,
            stream_callback=stream_callback
        )
        
        if res is None:
            report_error("API 请求失败，请检查网络或 Key。")
            return "API 请求失败，请检查网络或 Key。"

        # 直接进 work 循环，里面会自动判断是否需要使用工具
        final_answer = work(
            func_name=func_name, 
            res=res, 
            total_msg=total_msg, 
            api_key=api_key,
            base_url=base_url,
            model=model,
            tool_call_json=tool_call_json,
            memory_file_path=memory_file_path,
            max_use_tool_step=max_use_tool_step,
            use_step=use_tool_step,
            status_callback=status_callback,
            error_callback=error_callback,
            stream_callback=stream_callback
        )

        # 加结尾提示
        add_memory(
            func_name=func_name, 
            memory_file_path=memory_file_path, 
            add_memory_msg=INSULATION_CMD_END
        )
        
        return final_answer

    except Exception as e:
        error_text = show_error_msg(func_name=func_name, error_msg=e)
        report_error(error_text)
        return error_text