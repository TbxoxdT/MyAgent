import gradio
import queue
import threading
import time
import os
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent))

from agent_function_main import function_main
from function.show_error import show_error_msg
from function.get_balance import get_balance

# ===================== 可调配置 =====================

# 聊天区高度 = 浏览器高度 - "输入框 + 各种边距"大约占的 120px
# 觉得没占满(底下还有空白)就调小, 出现滚动条/超出屏幕就调大, 只改这一处
CHAT_HEIGHT = "calc(100vh - 100px)"

# 空闲多久后 AI 主动发话（秒）。测试时可改成 20~30 秒方便观察
IDLE_TIMEOUT = 120

# 最多主动发话次数：达到这个次数后，用户如果仍然不说话，
# 再等一个 IDLE_TIMEOUT 就自动关闭程序
MAX_IDLE_TRIGGERS = 5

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
PAGE_CSS = (
    ".gradio-container { max-width: 100% !important; }"
    ".info_box { display: flex; flex-direction: column; justify-content: space-between;"
    " font-size: 13px; height: " + CHAT_HEIGHT + "; }"
    ".info_box .prose { font-size: 13px; }"
    ".info_top, .info_bottom { flex-grow: 0 !important; }"
    ".info_top { gap: 2px !important; }"
    ".info_top > * { flex-grow: 0 !important; }"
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


def GUI(func_name, api_key, base_url, model, system_prompt_file_path, memory_file_path, tool_call_file_path):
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

    def on_user_submit(message, history):
        """用户提交消息时的生成器回调：追加 user + assistant 占位，然后流式更新 assistant 内容"""
        # 空白消息直接忽略
        if not message or not message.strip():
            yield "", history
            return

        # 用户说话了，重置空闲计时、触发标志、主动发话次数
        _mark_active()

        history = list(history or [])
        history_snapshot = list(history)      # 提交前的 history，传给 function_main

        # 在 UI 上先占位，让用户立刻看到"自己说的话"和"AI 思考中"
        history.append({"role": "user", "content": message})
        history.append({"role": "assistant", "content": "（思考中…）"})
        yield "", list(history)               # 清空输入框，更新聊天区

        # 流式调用模型：每收到一段进度就更新最后一条 assistant 消息
        for partial_text in stream_with_status(
            lambda report: call_function_main(message, history_snapshot, report)
        ):
            new_history = list(history[:-1])
            new_history.append({"role": "assistant", "content": partial_text})
            yield "", new_history

    def on_timer(history):
        """Timer 每 1 秒触发一次：空闲超时就主动让模型发话；超过上限则关闭程序"""
        history = history or []

        # 已经在关闭流程中，不再做任何事
        if _shutting_down["flag"]:
            yield history
            return

        now = time.time()
        with _idle_lock:
            triggered = _idle_state["triggered"]
            count = _idle_state["idle_count"]
            last_active = _idle_state["last_active"]

        # 关闭检测：已经主动发满上限，并且又沉默了一个 IDLE_TIMEOUT
        if count >= MAX_IDLE_TRIGGERS and (now - last_active) >= IDLE_TIMEOUT:
            _shutting_down["flag"] = True
            history = list(history)
            history.append({
                "role": "assistant",
                "content": (
                    f"（用户长时间未响应，已达到 {MAX_IDLE_TRIGGERS} 次主动提醒上限，"
                    "程序将在 2 秒后自动关闭。）"
                )
            })
            yield history
            # 延迟 2 秒让 UI 把最后一句刷出来，然后直接退出进程
            threading.Timer(2.0, lambda: os._exit(0)).start()
            return

        # 同一段空闲只触发一次主动发话
        if triggered:
            yield history
            return

        # 已达到次数上限，等待关闭检测
        if count >= MAX_IDLE_TRIGGERS:
            yield history
            return

        # 还没到空闲时间
        if now - last_active < IDLE_TIMEOUT:
            yield history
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
            "content": f"（正在思考… 第 {current_count}/{MAX_IDLE_TRIGGERS} 次主动提醒）"
        })
        yield history

        # 流式调用模型，把 IDLE_PROMPT 当作一条"用户消息"喂给模型
        for partial_text in stream_with_status(
            lambda report: call_function_main(IDLE_PROMPT, history_snapshot, report)
        ):
            new_history = list(history[:-1])
            new_history.append({"role": "assistant", "content": partial_text})
            yield new_history

        # 这一轮主动发话结束了，把"已触发"复位；
        # 不然之后每次 tick 都会在 triggered 那里提前返回，idle_count 停在 1，
        # 永远凑不够 MAX_IDLE_TRIGGERS，也就永远不会自动关闭
        with _idle_lock:
            _idle_state["triggered"] = False

    def show_balance():
        """查一次余额；查不到就把原因当文字显示出来，不让整个界面报错"""
        try:
            balance_text = get_balance(API_KEY=api_key, base_url=base_url)
            return "**余额**：" + balance_text
        except Exception as e:
            return "**余额**：查询失败: " + str(e)

    try:
        with gradio.Blocks(title="Small Agent", fill_width=True) as demo:
            with gradio.Row(equal_height=True):
                # ============ 左栏：信息栏（窄） ============
                with gradio.Column(scale=1, min_width=200, elem_classes="info_box"):
                    # 上面一小堆信息
                    with gradio.Column(elem_classes="info_top"):
                        gradio.Markdown("### 账户")
                        gradio.Markdown("**模型**：" + model)
                        balance_box = gradio.Markdown("**余额**：查询中…")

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
                        reasoning_tags=[("<thinking>", "</thinking>")]
                    )

                    # 输入框。注意：这里没用 ChatInterface，
                    # 因为 ChatInterface 内部管理 history，外部 Timer 无法直接往里追加消息。
                    # 用 Chatbot + Textbox 手动管理，Timer 才能主动发话。
                    msg_input = gradio.Textbox(
                        show_label=False,
                        placeholder="输入消息后回车…"
                    )

                    # 用户提交消息
                    msg_input.submit(
                        fn=on_user_submit,
                        inputs=[msg_input, chat_box],
                        outputs=[msg_input, chat_box]
                    )

                    # 每 1 秒检查一次空闲 / 关闭条件
                    idle_timer = gradio.Timer(value=1.0, active=True)
                    idle_timer.tick(
                        fn=on_timer,
                        inputs=chat_box,
                        outputs=chat_box
                    )

            # 页面打开时自动查一次余额
            demo.load(fn=show_balance, outputs=balance_box)

        # Gradio 6：css 传给 launch()，footer_links=[] 关掉底部那行
        demo.launch(inbrowser=True, css=PAGE_CSS, footer_links=[])

    except Exception as e:
        show_error_msg(func_name=func_name, error_msg=e)