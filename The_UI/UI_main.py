import gradio

import queue
import threading
import time

import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent.parent))

from agent_function_main import function_main
from function.show_error import show_error_msg
from function.get_balance import get_balance

# 聊天区高度 = 浏览器高度 - "输入框 + 各种边距"大约占的 120px
# 觉得没占满(底下还有空白)就调小, 出现滚动条/超出屏幕就调大, 只改这一处
# 一行字大约 21px, 差三行就是 60px 左右
CHAT_HEIGHT = "calc(100vh - 100px)"

# 1. 页面左右铺满(默认中间只占一条)
# 2. 左栏: 信息堆左上角, 按钮贴左下角, 字号小一点
# 3. 左栏高度和聊天区一样, 这样按钮才能真的"贴底"
PAGE_CSS = (
    ".gradio-container { max-width: 100% !important; }"
    ".info_box { display: flex; flex-direction: column; justify-content: space-between;"
    " font-size: 13px; height: " + CHAT_HEIGHT + "; }"
    ".info_box .prose { font-size: 13px; }"
    ".info_top, .info_bottom { flex-grow: 0 !important; }"
    ".info_top { gap: 2px !important; }"
    ".info_top > * { flex-grow: 0 !important; }"
)


def stream_with_status(runner):
    """把"后台线程跑活 + 队列回报进度"这套封装起来

    runner 是一个只接收一个参数的函数: runner(报告函数).
    它干活时调用"报告函数(一句话)", 最后返回要给用户看的正式回复.
    这个生成器会先把进度一条条 yield 出去, 最后 yield 正式回复.
    """
    status_queue = queue.Queue()

    def worker():
        try:
            final_text = runner(status_queue.put)
        except Exception as error:
            final_text = "出错了: " + str(error)
        # 用元组表示"干完了", 和普通进度文字区分开
        status_queue.put(("完成", final_text))

    threading.Thread(target=worker, daemon=True).start()

    progress_lines = []
    while True:
        item = status_queue.get()
        if isinstance(item, tuple):
            # 就是最终回复了. 用"打字机"效果分几次吐出来, 别一整段砸出来.
            # 刷新次数固定最多 60 次, 所以再长的回答也就拖 1 秒出头.
            final_text = item[1] or "（没有返回内容）"
            step = max(1, len(final_text) // 30)
            for start in range(0, len(final_text), step):
                yield final_text[:start + step]
                time.sleep(0.015)
            return
        progress_lines.append("· " + item)
        yield "\n".join(progress_lines)


def GUI(func_name, api_key, base_url, model, system_prompt_file_path, memory_file_path, tool_call_file_path):
    func_name = "GUI"

    def chat_wrapper(message, history):
        """Gradio 的回调: 是个生成器, 所以能边跑边刷新同一个气泡"""

        def runner(report):
            # 真正的活在这里, report 就是往界面推进度用的函数
            return function_main(
                message=message,
                history=history,
                func_name=func_name,
                api_key=api_key,
                base_url=base_url,
                model=model,
                system_prompt_file_path=system_prompt_file_path,
                memory_file_path=memory_file_path,
                tool_call_file_path=tool_call_file_path,
                status_callback=report
            )

        yield from stream_with_status(runner=runner)

    def show_balance():
        """查一次余额; 查不到就把原因当文字显示出来, 不让整个界面报错"""
        try:
            # base_url 直接传"聊天用的地址", get_balance 内部自己认出是哪家
            balance_text = get_balance(API_KEY=api_key, base_url=base_url)
            return "**余额**：" + balance_text
        except Exception as e:
            return "**余额**：查询失败: " + str(e)

    try:
        with gradio.Blocks(title="Small Agent", fill_width=True) as demo:
            with gradio.Row(equal_height=True):
                # ---------- 左边: 信息栏(窄) ----------
                with gradio.Column(scale=1, min_width=200, elem_classes="info_box"):
                    # 上面一小堆信息
                    with gradio.Column(elem_classes="info_top"):
                        gradio.Markdown("### 账户")
                        gradio.Markdown("**模型**：" + model)
                        balance_box = gradio.Markdown("**余额**：查询中…")

                    # 下面小按钮, 贴着这一栏的底
                    with gradio.Column(elem_classes="info_bottom"):
                        refresh_button = gradio.Button("刷新余额", size="sm")
                        refresh_button.click(fn=show_balance, outputs=balance_box)

                # ---------- 右边: 聊天(宽, 撑满到底) ----------
                with gradio.Column(scale=5):
                    # reasoning_tags: 模型输出里 <thinking>...</thinking> 之间的内容
                    # 会被单独抽成一条可折叠的 "Reasoning" 消息, 显示在正式回复前面
                    chat_box = gradio.Chatbot(height=CHAT_HEIGHT, show_label=False,
                                              reasoning_tags=[("<thinking>", "</thinking>")])
                    gradio.ChatInterface(fn=chat_wrapper, chatbot=chat_box)

            # 页面打开时自动查一次
            demo.load(fn=show_balance, outputs=balance_box)

        # footer_links=[] 把底部那行(Gradio/Gradio API/设置)关掉
        # Gradio 6 里 css 也要传给 launch()
        demo.launch(inbrowser=True, css=PAGE_CSS, footer_links=[])

    except Exception as e:
        show_error_msg(func_name=func_name, error_msg=e)
