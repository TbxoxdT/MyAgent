import json
import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent.parent))

from function.send_data import send_data
from function.add_memory import add_memory
from function.show_error import show_error_msg

from tool.thinking_tool import thinking
from tool.creat_file_tool import creat_file
from tool.delete_file_tool import delete_file
from tool.find_dir_path import find_dir_path
from tool.find_file_path import find_file_path
from tool.go_internet_tool import go_internet
from tool.read_file_tool import read_file
from tool.write_file_tool import write_file

def work(func_name, res, total_msg, api_key, base_url, model, tool_call_json, memory_file_path, max_use_tool_step, use_step):
    func_name = "work"
    tools_map = {
        "thinking": thinking,
        "find_file_path": find_file_path,
        "creat_file": creat_file,
        "delete_file": delete_file,
        "find_dir_path": find_dir_path,
        "go_internet": go_internet,
        "write_file": write_file,
        "read_file": read_file
    }

    while use_step < max_use_tool_step:
        use_step += 1
        
        # 1. 检查当前 res 里有没有工具调用
        if res is None:
            return "API 请求失败，请检查网络或 Key。"
        res_json = res
        answer_message = res_json["choices"][0]["message"]
        
        if "tool_calls" not in answer_message or not answer_message["tool_calls"]:
            # 没有工具调用了，返回最终文本
            final_content = answer_message.get("content") or "任务已结束"
            add_memory(
                func_name=func_name, 
                memory_file_path=memory_file_path, 
                add_memory_msg={"role": "assistant", "content": final_content}
            )
            return final_content
            
        # 2. 有工具调用，先把 AI 的思考/调用请求存入总上下文
        # 只留 API 认识的三个字段: model_dump 里还带着 refusal / annotations 之类,
        # 原样塞回 messages, 个别兼容接口会直接拒掉
        clean_message = {
            "role": answer_message["role"],
            "content": answer_message.get("content"),
            "tool_calls": answer_message["tool_calls"],
        }
        total_msg.append(clean_message)
        add_memory(func_name=func_name, memory_file_path=memory_file_path, add_memory_msg=clean_message)

        # 3. 遍历执行所有工具
        for tool_call in answer_message["tool_calls"]:
            tool_name = tool_call["function"]["name"]
            tool_id = tool_call["id"]
            args = json.loads(tool_call["function"]["arguments"])
            
            # 执行对应的函数
            if tool_name in tools_map:
                try:
                    result_msg = tools_map[tool_name](**args)
                except Exception as e:
                    result_msg = f"工具 {tool_name} 执行失败，原因：{e}"
            else:
                result_msg = f"未知工具：{tool_name}"
                
            # 4. 把工具的执行结果塞回上下文
            tool_msg = {
                "role": "tool",
                "tool_call_id": tool_id,
                "content": str(result_msg)
            }
            total_msg.append(tool_msg)

            add_memory(
                func_name=func_name, 
                memory_file_path=memory_file_path, 
                add_memory_msg=tool_msg
            )
            
        # 5. 工具全部执行完了，带着更新后的 total_msg 再次请求 API（进入下一轮循环）
        res = send_data(
            func_name=func_name,
            api_key=api_key,
            base_url=base_url,
            model=model,
            tool_call_msg=tool_call_json,
            post_msg=total_msg
        )
        
    # 到上限了, 最后一轮别直接丢: 能返回的话把最后的话也给用户
    if res and res.get("choices"):
        last_message = res["choices"][0]["message"]
        # 只有"不再是工具调用"的消息才存, 否则存进去就是一条没有工具回复的孤儿消息
        if not last_message.get("tool_calls"):
            add_memory(
                func_name=func_name,
                memory_file_path=memory_file_path,
                add_memory_msg={
                    "role": last_message["role"],"content": last_message.get("content")
                }
            )
        return last_message.get("content") or "达到最大工具调用次数，任务被迫终止。"
    return "达到最大工具调用次数，任务被迫终止。"