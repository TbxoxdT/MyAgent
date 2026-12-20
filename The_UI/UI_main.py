import gradio
import queue
import threading
import time
import os
import sys
from pathlib import Path
import json
import re
import mimetypes
from gradio import themes

sys.path.append(str(Path(__file__).resolve().parent.parent))

from agent_function_main import function_main
from function.show_error import show_error_msg
from function.get_balance import get_balance
from function.sum_message import MAX_MEMORY_LEN

# ===================== 可调配置 =====================

# 聊天区高度 = 窗口高度减去 输入行 + 边距 大约占的 110px
# 用 100vh 动态算: 换屏幕/缩放都不会出现整页滚动条, 也不会留大块空白
CHAT_HEIGHT = "calc(100vh - 110px)"
CHAT_HEIGHT_CSS = CHAT_HEIGHT

# 左侧信息栏高度: 比原来长 25px 左右, 底边更靠下一点
INFO_HEIGHT_CSS = "calc(100vh - 65px)"

# 空闲多久后 AI 主动发话（秒）。测试时可改成 20~30 秒方便观察
DEFAULT_IDLE_TIMEOUT = 120

# 最多主动发话次数：达到这个次数后，用户如果仍然不说话，
# 再等一个 IDLE_TIMEOUT 就自动关闭程序
DEFAULT_MAX_IDLE_TRIGGERS = 3

# 主动发话时，发给模型的"用户消息"内容（用户看不到，但模型会看到）
# 它会被 function_main 当作一条 user 消息存进 memory，从而触发模型回复
IDLE_PROMPT = (
    "（系统提示：用户已空闲一段时间，请主动和用户打个招呼，"
    "回顾之前的话题，或提醒用户是否还有任务需要继续。）"
)

# 页面样式：
# 1. 页面左右铺满
# 2. 左栏信息堆左上角、按钮贴左下角
# 3. 左栏高度与聊天区一致，这样按钮才能真的"贴底"
# 4. 太空科技风：深空渐变紫 + 幽蓝边框 + 霓虹光晕
PAGE_CSS = (
    ".gradio-container { max-width: 100% !important; }"
    # ---- 左栏信息框 ----
    ".info_box { display: flex; flex-direction: column; justify-content: space-between;"
    " font-size: 13px; height: " + INFO_HEIGHT_CSS + "; box-sizing: border-box;"
    " padding: 16px 14px; border-radius: 16px;"
    " background: rgba(12, 12, 42, 0.55) !important;"
    " border: 1px solid rgba(110, 150, 255, 0.40) !important;"
    " box-shadow: 0 0 18px rgba(80, 120, 255, 0.25), inset 0 0 14px rgba(80, 120, 255, 0.08) !important; }"
    ".info_box .prose { font-size: 13px; }"
    ".info_top, .info_bottom { flex-grow: 0 !important; }"
    ".info_top { gap: 4px !important; }"
    ".info_top > * { flex-grow: 0 !important; }"
    # 标题：紫 -> 蓝 -> 青 渐变字
    ".info_top h3 { margin: 0 0 6px 0 !important; font-size: 17px !important; letter-spacing: 2px;"
    " background: linear-gradient(90deg, #c9a7ff, #7ea6ff, #a4f0ff);"
    " -webkit-background-clip: text; background-clip: text; -webkit-text-fill-color: transparent; }"
    ".info_top h4 { margin: 0 0 2px 0 !important; color: #9fb4ff !important; letter-spacing: 1px; }"
    # ---- 输入框 ----
    ".gradio-container textarea, .gradio-container input[type='text'] {"
    " background: rgba(8, 10, 32, 0.80) !important; color: #e6ecff !important;"
    " border: 1px solid rgba(110, 150, 255, 0.35) !important;"
    " border-radius: 10px !important;"
    " box-shadow: 0 0 10px rgba(80, 120, 255, 0.18) !important; }"
    ".gradio-container textarea:focus, .gradio-container input[type='text']:focus {"
    " border-color: #7ea6ff !important;"
    " box-shadow: 0 0 14px rgba(120, 150, 255, 0.45) !important; }"
    ".gradio-container textarea::placeholder { color: rgba(180, 195, 255, 0.55) !important; }"
    # ---- 按钮 ----
    ".gradio-container button.primary {"
    " background: linear-gradient(135deg, #6a3df5, #2f7bff) !important;"
    " border: 1px solid rgba(160, 190, 255, 0.60) !important; color: #ffffff !important;"
    " box-shadow: 0 0 14px rgba(110, 120, 255, 0.45) !important; }"
    ".gradio-container button.primary:hover {"
    " box-shadow: 0 0 22px rgba(140, 150, 255, 0.75) !important; }"
    ".gradio-container button.secondary {"
    " background: rgba(40, 40, 90, 0.80) !important; color: #dfe6ff !important;"
    " border: 1px solid rgba(110, 150, 255, 0.40) !important; }"
    # 上传按钮: 收成一个小图标按钮
    ".upload_btn, .upload_btn button {"
    " padding: 4px 8px !important; min-width: 0 !important; min-height: 0 !important;"
    " font-size: 15px !important; line-height: 1 !important; }"
    # ---- 滚动条 ----
    ".gradio-container ::-webkit-scrollbar { width: 8px; height: 8px; }"
    ".gradio-container ::-webkit-scrollbar-thumb {"
    " background: rgba(110, 140, 255, 0.35) !important; border-radius: 8px; }"
    ".gradio-container ::-webkit-scrollbar-track { background: transparent !important; }"
)

# 太空渐变背景：紫色星云 + 深空底色 + 几个小星点
SPACE_BG = (
    "radial-gradient(1.5px 1.5px at 12% 18%, rgba(255, 255, 255, 0.75), transparent 60%),"
    "radial-gradient(1px 1px at 27% 34%, rgba(255, 255, 255, 0.60), transparent 60%),"
    "radial-gradient(1.5px 1.5px at 38% 72%, rgba(255, 255, 255, 0.55), transparent 60%),"
    "radial-gradient(1px 1px at 52% 22%, rgba(255, 255, 255, 0.65), transparent 60%),"
    "radial-gradient(1.5px 1.5px at 66% 58%, rgba(255, 255, 255, 0.50), transparent 60%),"
    "radial-gradient(1px 1px at 78% 15%, rgba(255, 255, 255, 0.70), transparent 60%),"
    "radial-gradient(1px 1px at 88% 82%, rgba(255, 255, 255, 0.55), transparent 60%),"
    "radial-gradient(1.5px 1.5px at 8% 85%, rgba(255, 255, 255, 0.50), transparent 60%),"
    "radial-gradient(1100px 700px at 15% 10%, rgba(120, 70, 230, 0.42), transparent 60%),"
    "radial-gradient(900px 600px at 85% 0%, rgba(40, 90, 220, 0.38), transparent 60%),"
    "radial-gradient(1000px 800px at 50% 110%, rgba(80, 40, 170, 0.32), transparent 60%),"
    "linear-gradient(160deg, #070a1f 0%, #0b0a22 45%, #05060f 100%)"
)

# 太空科技风主题：深空底 + 紫色星云 + 幽蓝边框 + 霓虹光晕
SPACE_THEME = themes.Base(
    primary_hue="violet",
    secondary_hue="blue",
    neutral_hue="slate",
).set(
    body_background_fill=SPACE_BG,
    body_background_fill_dark=SPACE_BG,
    body_text_color="#e6ecff",
    body_text_color_dark="#e6ecff",
    body_text_color_subdued="#9aa5d6",
    body_text_color_subdued_dark="#9aa5d6",
    layout_gap="8px",
    block_background_fill="rgba(15, 14, 46, 0.72)",
    block_background_fill_dark="rgba(15, 14, 46, 0.72)",
    block_border_color="rgba(110, 150, 255, 0.42)",
    block_border_color_dark="rgba(110, 150, 255, 0.42)",
    block_border_width="1px",
    block_radius="14px",
    block_shadow="0 0 14px rgba(80, 120, 255, 0.22)",
    block_shadow_dark="0 0 14px rgba(80, 120, 255, 0.22)",
    block_label_background_fill="transparent",
    block_label_background_fill_dark="transparent",
    block_label_text_color="#c7d4ff",
    block_label_text_color_dark="#c7d4ff",
    input_background_fill="rgba(8, 10, 32, 0.80)",
    input_background_fill_dark="rgba(8, 10, 32, 0.80)",
    input_border_color="rgba(110, 150, 255, 0.40)",
    input_border_color_dark="rgba(110, 150, 255, 0.40)",
    input_border_color_focus="#7ea6ff",
    input_border_color_focus_dark="#7ea6ff",
    input_border_width="1px",
    input_border_width_dark="1px",
    button_primary_background_fill="linear-gradient(135deg, #6a3df5, #2f7bff)",
    button_primary_background_fill_dark="linear-gradient(135deg, #6a3df5, #2f7bff)",
    button_primary_background_fill_hover="linear-gradient(135deg, #7f57ff, #4b92ff)",
    button_primary_background_fill_hover_dark="linear-gradient(135deg, #7f57ff, #4b92ff)",
    button_primary_text_color="#ffffff",
    button_primary_text_color_dark="#ffffff",
    button_primary_border_color="rgba(160, 190, 255, 0.60)",
    button_primary_border_color_dark="rgba(160, 190, 255, 0.60)",
    button_secondary_background_fill="rgba(40, 40, 90, 0.80)",
    button_secondary_background_fill_dark="rgba(40, 40, 90, 0.80)",
    button_secondary_text_color="#dfe6ff",
    button_secondary_text_color_dark="#dfe6ff",
    background_fill_primary="rgba(10, 12, 36, 0.70)",
    background_fill_primary_dark="rgba(10, 12, 36, 0.70)",
    background_fill_secondary="rgba(16, 16, 48, 0.72)",
    background_fill_secondary_dark="rgba(16, 16, 48, 0.72)",
    border_color_primary="rgba(110, 150, 255, 0.35)",
    border_color_primary_dark="rgba(110, 150, 255, 0.35)",
    border_color_accent="#7ea6ff",
    border_color_accent_dark="#7ea6ff",
    color_accent="#8f7bff",
    color_accent_soft="rgba(120, 100, 255, 0.28)",
    color_accent_soft_dark="rgba(120, 100, 255, 0.28)",
)

# ===================== 空闲检测状态 =====================
# Timer 和 submit 是同一个 Python 进程里的两个回调，用全局状态 + 锁通信
_idle_state = {
    "last_active": time.time(),   # 最近一次用户交互 / 主动发话时间
    "triggered": False,           # 本轮空闲是否已经主动发过话
    "idle_count": 0,              # 本轮用户沉默期间已经主动发话的次数
}
_idle_lock = threading.Lock()

# 串行化模型调用：防止 Timer 主动发话和用户消息同时写 main_memory.json
_model_lock = threading.Lock()

# 防止重复启动关闭流程
_shutting_down = {"flag": False}


def format_file_size(size):
    """把字节数说成好懂的大小"""
    if size >= 1024 * 1024:
        return "%.2f MB" % (size / (1024 * 1024))
    if size >= 1024:
        return "%.1f KB" % (size / 1024)
    return "%d B" % size


def describe_uploaded_files(file_paths):
    """把用户上传的文件拼成一段文字(路径、大小、类型、读写权限), 给模型看"""
    lines = []
    for index, raw_path in enumerate(file_paths or [], 1):
        path = Path(raw_path)
        try:
            size = path.stat().st_size
        except Exception:
            size = 0
        mime_type = mimetypes.guess_type(str(path))[0] or "未知"
        readable = os.access(path, os.R_OK)
        writable = os.access(path, os.W_OK)
        if readable and writable:
            power_text = "可读可写"
        elif readable:
            power_text = "只读"
        elif writable:
            power_text = "只写"
        else:
            power_text = "不可读写"
        lines.append(
            "%d. 文件名: %s\n   路径: %s\n   大小: %s\n   类型: %s\n   权限: %s"
            % (index, path.name, path, format_file_size(size), mime_type, power_text)
        )
    return (
        "用户上传了 %d 个文件（已保存到本机）：\n%s\n"
        "可以用 [read_file] / [look_image] 等工具直接读取这些路径。"
        % (len(lines), "\n".join(lines))
    )


def _mark_active():
    """用户交互后调用：重置空闲计时、触发标志和主动发话次数"""
    with _idle_lock:
        _idle_state["last_active"] = time.time()
        _idle_state["triggered"] = False
        _idle_state["idle_count"] = 0


def stream_with_status(runner):
    """把"后台线程跑活 + 队列回报进度"封装成生成器

    runner 是一个只接收一个参数的函数: runner(报告函数)
    它干活时调用"报告函数(一句话)"来上报进度，最后返回给用户看的正式回复。
    这个生成器会先把进度一条条 yield 出去，最后用打字机效果 yield 正式回复。
    """
    status_queue = queue.Queue()

    def worker():
        try:
            final_text = runner(status_queue.put)
        except Exception as error:
            final_text = "出错了: " + str(error)
        # 用元组区分"干完了"和普通进度文字
        status_queue.put(("完成", final_text))

    threading.Thread(target=worker, daemon=True).start()

    progress_lines = []
    while True:
        item = status_queue.get()
        if isinstance(item, tuple):
            # 最后一步：用"打字机"效果分多次吐出来，别一整段砸出来
            final_text = item[1] or "（没有返回内容）"
            # 最多分 30 次，长文本也不会拖太久
            step = max(1, len(final_text) // 30)
            for start in range(0, len(final_text), step):
                yield final_text[:start + step]
                time.sleep(0.015)
            return
        # 普通进度：前面加个小圆点，逐条累积显示
        progress_lines.append("· " + item)
        yield "\n".join(progress_lines)


def GUI(func_name, api_key, base_url, model, system_prompt_file_path, memory_file_path, tool_call_file_path, setting_file_path):
    func_name = "GUI"

    def call_function_main(message, history_snapshot, report):
        """串行化调用 function_main，防止并发写 memory 文件"""
        with _model_lock:
            return function_main(
                message=message,
                history=history_snapshot,
                func_name=func_name,
                api_key=api_key,
                base_url=base_url,
                model=model,
                system_prompt_file_path=system_prompt_file_path,
                memory_file_path=memory_file_path,
                tool_call_file_path=tool_call_file_path,
                status_callback=report
            )

    # 最近一次成功查到的余额, 用来算"这次对话消耗了多少"
    balance_cache = {"value": None, "unit": ""}

    def read_memory_count():
        """读记忆文件, 返回条数; 读不了就返回 0"""
        try:
            with open(memory_file_path, "r", encoding="utf-8") as f:
                memory_list = json.load(f)
            if isinstance(memory_list, list):
                return len(memory_list)
            return 0
        except Exception:
            return 0

    def memory_text():
        return "**记忆**：%d / %d 条" % (read_memory_count(), MAX_MEMORY_LEN)

    def parse_balance(balance_text):
        """从余额文字里抠出 (数值, 单位); 抠不出来返回 (None, "")"""
        match = re.search(r"当前余额:\s*(-?[0-9][0-9,]*(?:\.[0-9]+)?)\s*(\S*)", balance_text or "")
        if not match:
            return None, ""
        try:
            return float(match.group(1).replace(",", "")), match.group(2)
        except ValueError:
            return None, ""

    def after_conversation():
        """一轮对话结束后: 再查一次余额, 和上一次的相减, 就是这轮消耗"""
        before = balance_cache["value"]
        before_unit = balance_cache["unit"]
        cost_line = "**上次消耗**：—"
        try:
            balance_text = get_balance(API_KEY=api_key, base_url=base_url)
            after, after_unit = parse_balance(balance_text)
            if after is not None:
                if before is not None and before_unit == after_unit:
                    cost_line = "**上次消耗**：%.2f %s" % (before - after, after_unit)
                balance_cache["value"] = after
                balance_cache["unit"] = after_unit
        except Exception:
            pass
        return memory_text(), cost_line

    def on_user_submit(message, history, uploaded_files):
        """用户提交消息时的生成器回调：追加 user + assistant 占位，然后流式更新 assistant 内容"""
        message = message or ""
        uploaded_files = [p for p in (uploaded_files or []) if p]

        # 既没写字也没有文件：直接忽略
        if not message.strip() and not uploaded_files:
            yield "", history, gradio.skip(), gradio.skip(), gradio.skip()
            return

        # 给模型看的话: 有文件就把路径/权限拼进去; 界面上只显示文件名
        model_message = message
        display_message = message
        if uploaded_files:
            model_message = (message + "\n\n" + describe_uploaded_files(uploaded_files)).strip()
            short_list = "\n".join(
                "📎 %s（%s）" % (Path(p).name, format_file_size(Path(p).stat().st_size if Path(p).exists() else 0))
                for p in uploaded_files
            )
            display_message = (message + "\n\n" + short_list).strip()

        # 用户说话了，重置空闲计时、触发标志、主动发话次数
        _mark_active()

        history = list(history or [])
        history_snapshot = list(history)      # 提交前的 history，传给 function_main

        # 在 UI 上先占位，让用户立刻看到"自己说的话"和"AI 思考中"
        history.append({"role": "user", "content": display_message})
        history.append({"role": "assistant", "content": "（思考中…）"})
        # 清空输入框和上传框，更新聊天区
        yield "", list(history), None, gradio.skip(), gradio.skip()

        # 流式调用模型：每收到一段进度就更新最后一条 assistant 消息
        new_history = list(history)
        for partial_text in stream_with_status(
            lambda report: call_function_main(model_message, history_snapshot, report)
        ):
            new_history = list(history[:-1])
            new_history.append({"role": "assistant", "content": partial_text})
            yield "", new_history, gradio.skip(), gradio.skip(), gradio.skip()

        # 这一轮聊完了：更新左侧的记忆条数和这次消耗的余额
        memory_line, cost_line = after_conversation()
        yield "", new_history, gradio.skip(), memory_line, cost_line

    def on_timer(history):
        """Timer 每 1 秒触发一次：空闲超时就主动让模型发话；超过上限则关闭程序"""
        # 查找设置信息,缺失则用默认值(老版本 setting.json 里没有 auto_chat)
        try:
            with open(setting_file_path, "r", encoding="utf-8") as f:
                setting_data = json.load(f)
        except Exception:
            setting_data = {}
        auto_chat = setting_data.get("auto_chat") or {}
        wait_time = auto_chat.get("wait_time")
        if wait_time is None:
            wait_time = DEFAULT_IDLE_TIMEOUT
        max_chat_step = auto_chat.get("max_chat_step")
        if max_chat_step is None:
            max_chat_step = DEFAULT_MAX_IDLE_TRIGGERS

        # 文件里可能把数字写成字符串("120"), 统一转成整数; 转不了就用默认值
        try:
            wait_time = int(wait_time)
        except (TypeError, ValueError):
            wait_time = DEFAULT_IDLE_TIMEOUT
        try:
            max_chat_step = int(max_chat_step)
        except (TypeError, ValueError):
            max_chat_step = DEFAULT_MAX_IDLE_TRIGGERS

        # 存历史记忆
        history = history or []

        # 已经在关闭流程中，不再做任何事
        if _shutting_down["flag"]:
            yield gradio.skip(), gradio.skip(), gradio.skip()
            return

        # 模型正在忙（用户消息或上一轮主动发话还没结束）：这次心跳跳过，也不刷新界面
        if _model_lock.locked():
            yield gradio.skip(), gradio.skip(), gradio.skip()
            return

        now = time.time()
        with _idle_lock:
            triggered = _idle_state["triggered"]
            count = _idle_state["idle_count"]
            last_active = _idle_state["last_active"]

        # 关闭检测：已经主动发满上限，并且又沉默了一个 IDLE_TIMEOUT
        if count >= max_chat_step and (now - last_active) >= wait_time:
            _shutting_down["flag"] = True
            history = list(history)
            history.append({
                "role": "assistant",
                "content": (
                    f"（用户长时间未响应，已达到 {max_chat_step} 次主动提醒上限，"
                    "程序将在 2 秒后自动关闭。）"
                )
            })
            yield history, gradio.skip(), gradio.skip()
            # 延迟 2 秒让 UI 把最后一句刷出来，然后直接退出进程
            threading.Timer(2.0, lambda: os._exit(0)).start()
            return

        # 同一段空闲只触发一次主动发话
        if triggered:
            yield gradio.skip(), gradio.skip(), gradio.skip()
            return

        # 已达到次数上限，等待关闭检测
        if count >= max_chat_step:
            yield gradio.skip(), gradio.skip(), gradio.skip()
            return

        # 还没到空闲时间
        if now - last_active < wait_time:
            yield gradio.skip(), gradio.skip(), gradio.skip()
            return

        # 触发主动发话：标记状态、计数、并重置 last_active
        # 这样下一次倒计时从这次主动发话开始算
        with _idle_lock:
            _idle_state["triggered"] = True
            _idle_state["idle_count"] += 1
            _idle_state["last_active"] = now
            current_count = _idle_state["idle_count"]

        # 在聊天区追加一个"正在思考"的占位 assistant 消息
        history = list(history)
        history_snapshot = list(history)
        history.append({
            "role": "assistant",
            "content": f"（正在思考… 第 {current_count}/{max_chat_step} 次主动提醒）"
        })
        yield history, gradio.skip(), gradio.skip()

        # 流式调用模型，把 IDLE_PROMPT 当作一条"用户消息"喂给模型
        for partial_text in stream_with_status(
            lambda report: call_function_main(IDLE_PROMPT, history_snapshot, report)
        ):
            new_history = list(history[:-1])
            new_history.append({"role": "assistant", "content": partial_text})
            yield new_history, gradio.skip(), gradio.skip()

        # 这一轮主动发话结束了，把"已触发"复位；
        # 不然之后每次 tick 都会在 triggered 那里提前返回，idle_count 停在 1，
        # 永远凑不够 MAX_IDLE_TRIGGERS，也就永远不会自动关闭
        with _idle_lock:
            _idle_state["triggered"] = False

        # 更新左侧的记忆条数和这次消耗的余额
        memory_line, cost_line = after_conversation()
        yield new_history, memory_line, cost_line

    def show_balance():
        """查一次余额；查不到就把原因当文字显示出来，不让整个界面报错"""
        try:
            balance_text = get_balance(API_KEY=api_key, base_url=base_url)
            value, unit = parse_balance(balance_text)
            if value is not None:
                balance_cache["value"] = value
                balance_cache["unit"] = unit
            return "**余额**：" + balance_text
        except Exception as e:
            return "**余额**：查询失败: " + str(e)

    def show_all_info():
        """页面打开时把左侧信息都刷一遍"""
        return show_balance(), memory_text(), "**上次消耗**：—"

    try:
        with gradio.Blocks(title="Small Agent", fill_width=True) as demo:
            with gradio.Row(equal_height=True):
                # ============ 左栏：信息栏（窄） ============
                with gradio.Column(scale=1, min_width=200, elem_classes="info_box"):
                    # 上面一小堆信息
                    with gradio.Column(elem_classes="info_top"):
                        gradio.Markdown("### MyAgent")
                        gradio.Markdown("#### 账户")
                        gradio.Markdown("**模型**：" + model)
                        balance_box = gradio.Markdown("**余额**：查询中…")
                        memory_box = gradio.Markdown("**记忆**：读取中…")
                        cost_box = gradio.Markdown("**上次消耗**：—")

                    # 下面小按钮，贴着这一栏的底
                    with gradio.Column(elem_classes="info_bottom"):
                        refresh_button = gradio.Button("刷新余额", size="sm")
                        refresh_button.click(fn=show_balance, outputs=balance_box)

                # ============ 右栏：聊天区（宽） ============
                with gradio.Column(scale=5):
                    # reasoning_tags：模型输出里 <thinking>...</thinking> 之间的内容
                    # 会被单独抽成一条可折叠的 "Reasoning" 消息，显示在正式回复前面
                    chat_box = gradio.Chatbot(
                        height=CHAT_HEIGHT,
                        show_label=False,
                        buttons=["share", "copy", "copy_all"],
                        reasoning_tags=[("<thinking>", "</thinking>")]
                    )

                    # 上传文件：点按钮选文件，提交时把路径/权限一起发给模型
                    with gradio.Row():
                        upload_box = gradio.UploadButton(
                            label="📎",
                            file_count="multiple",
                            type="filepath",
                            size="sm",
                            scale=0,
                            min_width=56,
                            elem_classes="upload_btn"
                        )

                        # 输入框。注意：这里没用 ChatInterface，
                        # 因为 ChatInterface 内部管理 history，外部 Timer 无法直接往里追加消息。
                        # 用 Chatbot + Textbox 手动管理，Timer 才能主动发话。
                        msg_input = gradio.Textbox(
                            show_label=False,
                            placeholder="输入消息后回车…",
                            submit_btn=True
                        )

                    # 用户提交消息
                    msg_input.submit(
                        fn=on_user_submit,
                        inputs=[msg_input, chat_box, upload_box],
                        outputs=[msg_input, chat_box, upload_box, memory_box, cost_box]
                    )

                    # 每 1 秒检查一次空闲 / 关闭条件
                    idle_timer = gradio.Timer(value=1.0, active=True)
                    idle_timer.tick(
                        fn=on_timer,
                        inputs=chat_box,
                        outputs=[chat_box, memory_box, cost_box]
                    )

            # 页面打开时自动查一次余额和记忆条数
            demo.load(fn=show_all_info, outputs=[balance_box, memory_box, cost_box])

        # Gradio 6：css 和 theme 也传给 launch()
        demo.launch(inbrowser=True, css=PAGE_CSS, theme=SPACE_THEME, footer_links=[])

    except Exception as e:
        show_error_msg(func_name=func_name, error_msg=e)