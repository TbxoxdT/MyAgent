import json
import re
import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent.parent))

from function.send_data import send_data
from function.add_memory import add_memory
from function.show_error import show_error_msg

from tool.thinking_tool import thinking
from tool.creat_file_tool import creat_file
from tool.delete_file_tool import delete_file
from tool.find_path_tool import find_path
from tool.go_internet_tool import go_internet
from tool.read_file_tool import read_file
from tool.write_file_tool import write_file
from tool.run_file_tool import run_file
from tool.get_now_time_tool import get_now_time
from tool.run_powershell import run_powershell
from tool.creat_docker_env import creat_docker_env
from tool.creat_image_tool import creat_image
from tool.look_image_tool import look_image
from tool.get_desktop import take_screenshot
from tool.read_skill_tool import read_skill

# 工具名 -> 界面上显示的"正在干什么"
TOOL_STATUS_TEXT = {    
    "thinking": "正在整理思路",
    "creat_file": "正在创建文件",
    "write_file": "正在写入文件",
    "read_file": "正在读取文件",
    "delete_file": "正在删除文件",
    "find_path": "正在查找路径",
    "go_internet": "正在浏览网页",
    "run_file": "正在执行文件",
    "get_now_time": "正在获取当前时间",
    "run_powershell": "正在运行powershell",
    "creat_docker_env": "正在创建docker容器环境",
    "creat_image": "正在生成图片",
    "look_image": "正在识别图片",
    "take_screenshot": "正在截图",
    "read_skill": "正在加载skill"
}


def build_status_text(tool_name, args):
    """把一次工具调用翻成一句人话, 给界面显示用, 例如: 正在创建文件[D:\\a.txt]"""
    base = TOOL_STATUS_TEXT.get(tool_name)
    if base is None:
        return "正在使用工具[" + str(tool_name) + "]"

    detail = ""
    if isinstance(args, dict):
        # 挑一个最有代表性参数放进方括号
        for key in ("file_path", "url", "keyword", "directory", "use_mod"):
            value = args.get(key)
            if not value:
                continue
            if isinstance(value, list):          # go_internet 支持一次传多个网址
                value = value[0] if value else ""
            detail = str(value)
            break

    if detail:
        if len(detail) > 60:                     # 太长的路径截一下, 免得刷屏
            detail = detail[:57] + "..."
        return base + "[" + detail + "]"
    return base


THINKING_TAG_RE = re.compile(r"<thinking>.*?</thinking>", re.S)


def _max_step_text(max_use_tool_step):
    return ("达到单轮最大工具调用次数上限(%d)，任务被迫终止。"
            "可以在设置 → 权限与用途 里调大「单轮工具调用上限」。" % int(max_use_tool_step))


def collect_thinking(content):
    """把一条回复里的 <thinking>...</thinking> 段原样取出来"""
    return THINKING_TAG_RE.findall(content or "")


def work(func_name, res, total_msg, api_key, base_url, model, tool_call_json, memory_file_path,
         max_use_tool_step, use_step, status_callback=None, error_callback=None, stream_callback=None):
    func_name = "work"

    def report_error(error_text):
        if error_callback is not None:
            try:
                error_callback(str(error_text))
            except Exception:
                pass

    tools_map = {
        "thinking": thinking,
        "find_path": find_path,
        "creat_file": creat_file,
        "delete_file": delete_file,
        "go_internet": go_internet,
        "write_file": write_file,
        "read_file": read_file,
        "run_file": run_file,
        "get_now_time": get_now_time,
        "run_powershell": run_powershell,
        "creat_docker_env": creat_docker_env,
        "creat_image": creat_image,
        "look_image": look_image,
        "take_screenshot": take_screenshot,
        "read_skill": read_skill
    }

    thinking_history = []          # 工具调用过程中各段的思考, 最后一起给界面显示
    while use_step < max_use_tool_step:
        use_step += 1
        
        # 1. 检查当前 res 里有没有工具调用
        if res is None:
            report_error("API 请求失败，请检查网络或 Key。")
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
            # 把前面几轮的思考接回最终回复前面, 不然界面只看得到最后一段思考
            return "".join(thinking_history) + final_content
            
        # 2. 有工具调用，先把 AI 的思考/调用请求存入总上下文
        thinking_history.extend(collect_thinking(answer_message.get("content")))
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

            # 通知界面"现在在干什么"(比如 正在创建文件[D:\a.txt])
            if status_callback is not None:
                try:
                    status_callback(build_status_text(tool_name, args))
                except Exception:
                    pass          # 界面那边出错不该影响干活


            # 执行对应的函数
            if tool_name in tools_map:
                try:
                    result_msg = tools_map[tool_name](**args)
                except Exception as e:
                    result_msg = f"工具 {tool_name} 执行失败，原因：{e}"
            else:
                result_msg = f"未知工具：{tool_name}"

            # 工具执行出错的话也报给界面(调用链的"报错"那一栏)
            result_text = str(result_msg)
            if "[!]" in result_text or "执行失败" in result_text \
                    or "执行出错" in result_text or result_text.startswith("未知工具"):
                report_error(result_text)
                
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
            post_msg=total_msg,
            stream_callback=stream_callback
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
        return "".join(thinking_history) + (last_message.get("content") or _max_step_text(max_use_tool_step))
    report_error(_max_step_text(max_use_tool_step))
    return _max_step_text(max_use_tool_step)