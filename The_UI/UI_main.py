import gradio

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


def GUI(func_name, api_key, base_url, model, system_prompt_file_path, memory_file_path, tool_call_file_path):
    func_name = "GUI"

    def chat_wrapper(message, history):
        res = function_main(
            message=message,
            history=history,
            func_name=func_name,
            api_key=api_key,
            base_url=base_url,
            model=model,
            system_prompt_file_path=system_prompt_file_path,
            memory_file_path=memory_file_path,
            tool_call_file_path=tool_call_file_path
        )
        return res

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
                    chat_box = gradio.Chatbot(height=CHAT_HEIGHT, show_label=False)
                    gradio.ChatInterface(fn=chat_wrapper, chatbot=chat_box)

            # 页面打开时自动查一次
            demo.load(fn=show_balance, outputs=balance_box)

        # footer_links=[] 把底部那行(Gradio/Gradio API/设置)关掉
        # Gradio 6 里 css 也要传给 launch()
        demo.launch(inbrowser=True, css=PAGE_CSS, footer_links=[])

    except Exception as e:
        show_error_msg(func_name=func_name, error_msg=e)
