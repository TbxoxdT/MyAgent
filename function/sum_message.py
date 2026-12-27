import json

import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent.parent))

from function.show_error import show_error_msg

MAX_MEMORY_LEN = 300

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
        # 思路: 超上限就从【最早的一轮】开始整轮删掉, 删到不超为止.
        # 整轮删(连标记一起)保证不会把"某轮的中间"切开,
        # 否则会留下"assistant 有 tool_calls、后面却没有 tool 回复"的残局, API 会直接 400.
        while len(history_memory) > MAX_MEMORY_LEN:
            # 从前往后找第一个"一轮结束"标记
            cut_index = -1
            for i in range(len(history_memory)):
                if history_memory[i] == insulation_cmd_end:
                    cut_index = i
                    break

            if cut_index == -1:
                # 找不到轮尾(数据不完整), 退化成"只留最后 MAX 条"
                history_memory = history_memory[-MAX_MEMORY_LEN:]
                break

            # 把这最早的一整轮(轮首到轮尾, 含两个标记)扔掉
            history_memory = history_memory[cut_index + 1:]

        # 防断头排雷: 万一开头是某轮的半截(比如孤立的 tool 回复), 往后挪到用户消息为止
        # 轮次标记本身算合法开头, 不要误删
        while history_memory and history_memory[0] != insulation_cmd \
                and history_memory[0] != insulation_cmd_end \
                and history_memory[0].get("role") not in ["user", "system"]:
            history_memory.pop(0)

        # ================= 核心处理逻辑：后过滤 =================
        # 记忆分"对话记忆"和"工具记忆"两部分(都还在同一个记忆文件里存着):
        #   对话记忆 = user 和 assistant 的正文        -> 发给模型
        #   工具记忆 = 工具调用(assistant.tool_calls)
        #              和工具结果(role=tool)           -> 只存着不发送, 省 token
        conversation_memory = []
        for memory_element in history_memory:
            # 过滤掉隔离标记
            if memory_element == insulation_cmd or memory_element == insulation_cmd_end:
                continue
            # 工具记忆(工具调用 / 工具结果)不发给模型
            if memory_element.get("role") == "tool":
                continue
            if memory_element.get("tool_calls"):
                continue
            # 只发 role + content, 别的字段(比如界面用的 time)不要发给模型
            conversation_memory.append({
                "role": memory_element.get("role"),
                "content": memory_element.get("content") or "",
            })

        # 3. 获取工具说明的特定json
        with open(tool_call_file_path, "r", encoding="utf-8") as f:
            tool_call_json = json.load(f)

        # 4. 将系统提示词、截断过滤后的对话记忆汇总
        total_msg.append({"role": "system", "content": end_system_prompt})
        total_msg.extend(conversation_memory)
        
        # ================= 关键：处理当前用户的输入 =================
        # 【注意】如果你在 function_main 里已经调用 add_memory 把 message 存进文件了，
        # 那么上面读出来的 conversation_memory 已经包含了这句话，这里就不需要再 append。
        # 如果你没存，那就必须在这里拼进去：
        # total_msg.append({"role": "user", "content": message}) 
        
        # 为了保险起见，如果你发现 conversation_memory 最后一条不是当前用户的话，补一下：
        if not conversation_memory or conversation_memory[-1].get("content") != message:
             total_msg.append({"role": "user", "content": message})

        # ================= 关键：给模型补一条格式提醒 =================
        # 原因: 记忆里如果全是"不回 <thinking>"的旧回复, 模型会学着省略思考过程(实测会一直丢).
        # 在最后一条用户消息前插一条 system 提醒, 能把格式拉回来.
        if "<thinking>" in end_system_prompt:
            for i in range(len(total_msg) - 1, -1, -1):
                if total_msg[i].get("role") == "user":
                    total_msg.insert(i, {
                        "role": "system",
                        "content": "记住输出格式: 每条 assistant 回复都必须以 <thinking>...</thinking> 开头, 而且整条回复里只写这一对标签(不要写第二对); 即使这一步只是调用工具."
                    })
                    break

        # 返回要发送的东西
        return total_msg, tool_call_json
        
    except Exception as e:
        error_text = f"<error>获取历史记忆,tool_call_json,system_prompt是发生错误,error:{e}</error>"
        total_msg.append({"role": "system", "content": "用户使用的程序报错了,现在帮用户解决"})
        total_msg.append({"role": "user", "content": error_text})
        return total_msg, None