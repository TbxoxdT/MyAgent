from openai import OpenAI
import json

import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent.parent))

from function.show_error import show_error_msg
from function.get_path import get_data_path

SETTING_FILE = get_data_path("setting.json")
DEFAULT_TEMPERATURE = 0.7


def _merge_tool_call_delta(tool_calls, delta_tool_call):
    """流式里 tool_calls 是一小段一小段来的, 这里按 index 拼成完整的"""
    index = delta_tool_call.index if delta_tool_call.index is not None else 0
    item = tool_calls.get(index)
    if item is None:
        item = {"id": "", "type": "function", "function": {"name": "", "arguments": ""}}
        tool_calls[index] = item
    if delta_tool_call.id:
        item["id"] = delta_tool_call.id
    function = delta_tool_call.function
    if function is not None:
        if function.name:
            item["function"]["name"] += function.name
        if function.arguments:
            item["function"]["arguments"] += function.arguments


def _stream_chat(client, kwargs, stream_callback):
    """流式请求: 边收边回调内容, 最后拼成和普通请求一样的返回结构"""
    stream_kwargs = dict(kwargs)
    stream_kwargs["stream"] = True
    stream = client.chat.completions.create(**stream_kwargs)

    def report(text):
        if stream_callback is None:
            return
        try:
            stream_callback(text)
        except Exception:
            pass

    # None 表示"新一轮回复开始", 页面收到后把上一轮临时显示的内容清掉
    report(None)

    content_parts = []
    tool_calls = {}
    role = "assistant"
    for chunk in stream:
        if not chunk.choices:
            continue
        delta = chunk.choices[0].delta
        if delta.role:
            role = delta.role
        if delta.content:
            content_parts.append(delta.content)
            report(delta.content)
        if delta.tool_calls:
            for delta_tool_call in delta.tool_calls:
                _merge_tool_call_delta(tool_calls, delta_tool_call)

    message = {"role": role, "content": "".join(content_parts)}
    if tool_calls:
        message["tool_calls"] = [tool_calls[i] for i in sorted(tool_calls)]
    return {"choices": [{"message": message}]}


def send_data(func_name, api_key, base_url, model, tool_call_msg, post_msg, stream_callback=None):
    func_name = "send_data"
    try:
        # 读取温度
        temperature = DEFAULT_TEMPERATURE
        if SETTING_FILE.exists():
            with open(SETTING_FILE, "r", encoding="utf-8") as f:
                setting_data = json.load(f)
            if setting_data.get("temperature") is not None:
                temperature = setting_data["temperature"]

        # 初始化客户端
        client = OpenAI(
            api_key=api_key,
            base_url=base_url
        )

        # 准备请求参数
        kwargs = {
            "model": model,
            "messages": post_msg,
            "temperature": temperature,
            "max_tokens": 8000
        }
        if tool_call_msg is not None:
            kwargs["tools"] = tool_call_msg

        if stream_callback is None:
            # 没传回调就还是原来的非流式请求(其它地方调用不受影响)
            response = client.chat.completions.create(**kwargs)
            return response.model_dump()

        try:
            return _stream_chat(client, kwargs, stream_callback)
        except Exception:
            # 个别兼容接口不支持流式, 或流到一半断了: 退回普通请求再来一次
            response = client.chat.completions.create(**kwargs)
            return response.model_dump()

    except Exception as e:
        show_error_msg(func_name=func_name, error_msg=e)
        return None
