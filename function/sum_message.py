import json

import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent.parent))

from function.show_error import show_error_msg

MAX_MEMORY_LEN = 200

def requests_total_message(message, system_prompt_file_path, memory_file_path, tool_call_file_path, insulation_cmd, insulation_cmd_end):
    total_msg = []
    try:
        # 1. 获取系统提示词
        with open(system_prompt_file_path, "r", encoding="utf-8") as f:
            system_prompt = json.load(f)
        safe_prompt = system_prompt["safe_system_prompt"]
        personality_prompt = system_prompt["personality_system_prompt"]
        work_flow_prompt = system_prompt["work_system_prompt"]
        end_system_prompt = safe_prompt + personality_prompt + work_flow_prompt

        # 2. 获取历史记忆
        with open(memory_file_path, "r", encoding="utf-8") as f:
            history_memory = json.load(f)

        # ================= 核心处理逻辑：先截断 =================
        if len(history_memory) > MAX_MEMORY_LEN:
            # 找最后一次的隔离结束标记
            cut_index = -1
            for i in range(len(history_memory) - 1, -1, -1):
                if history_memory[i] == insulation_cmd_end:
                    cut_index = i
                    break
            
            # 如果找到了，切一刀，只保留标记之后的
            if cut_index != -1:
                history_memory = history_memory[cut_index + 1:] 
            else:
                # 没找到，暴力截断保留最后 MAX_MEMORY_LEN 条
                history_memory = history_memory[-MAX_MEMORY_LEN:]
                
            # 防断头排雷：确保第一条不是 tool
            while history_memory and history_memory[0].get("role") not in ["user", "system"]:
                history_memory.pop(0)

        # ================= 核心处理逻辑：后过滤 =================
        memory_real_msg = []
        for memory_element in history_memory:
            # 过滤掉隔离标记
            if memory_element != insulation_cmd and memory_element != insulation_cmd_end:
                memory_real_msg.append(memory_element)

        # 3. 获取工具说明的特定json
        with open(tool_call_file_path, "r", encoding="utf-8") as f:
            tool_call_json = json.load(f)

        # 4. 将系统提示词、截断过滤后的历史记忆汇总
        total_msg.append({"role": "system", "content": end_system_prompt})
        total_msg.extend(memory_real_msg)
        
        # ================= 关键：处理当前用户的输入 =================
        # 【注意】如果你在 function_main 里已经调用 add_memory 把 message 存进文件了，
        # 那么上面读出来的 memory_real_msg 已经包含了这句话，这里就不需要再 append。
        # 如果你没存，那就必须在这里拼进去：
        # total_msg.append({"role": "user", "content": message}) 
        
        # 为了保险起见，如果你发现 memory_real_msg 最后一条不是当前用户的话，补一下：
        if not memory_real_msg or memory_real_msg[-1].get("content") != message:
             total_msg.append({"role": "user", "content": message})

        # 返回要发送的东西
        return total_msg, tool_call_json
        
    except Exception as e:
        error_text = f"<error>获取历史记忆,tool_call_json,system_prompt是发生错误,error:{e}</error>"
        total_msg.append({"role": "system", "content": "用户使用的程序报错了,现在帮用户解决"})
        total_msg.append({"role": "user", "content": error_text})
        return total_msg, None