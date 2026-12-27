# ===== 界面启动入口 =====
# 网页版界面: 前端是纯 HTML/CSS/JS(在 The_UI/web/ 里), 后端用标准库 http.server
# 这里只负责: 建 WebApp -> 起服务器 -> 用系统浏览器打开
# 和原来 Gradio 版的 GUI() 参数完全一样, 所以 main.py 不用改

import sys
import threading
import webbrowser
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent))

from function.show_error import show_error_msg
from function.boot_video import wait_until_ready
from The_UI.web_server import WebApp, UIServer, UIHandler


def _open_browser(url):
    """等开机视频窗口出来之后再打开主界面(视频没装/没播就直接开)"""
    wait_until_ready()
    webbrowser.open(url)


def GUI(func_name, api_key, base_url, model, system_prompt_file_path, memory_file_path, tool_call_file_path, setting_file_path):
    """启动界面. 服务器只监听本机 127.0.0.1, 端口自动选一个空闲的"""
    func_name = "GUI"
    try:
        app = WebApp(
            api_key=api_key,
            base_url=base_url,
            model=model,
            system_prompt_file_path=system_prompt_file_path,
            memory_file_path=memory_file_path,
            tool_call_file_path=tool_call_file_path,
            setting_file_path=setting_file_path,
        )
        server = UIServer(("127.0.0.1", 0), UIHandler)
        server.app = app
        port = server.server_address[1]
        url = "http://127.0.0.1:%d/" % port
        print("[*] 界面地址: " + url, flush=True)
        # 等一会儿再开浏览器(确保服务器已经进入监听状态);
        # 同时等开机视频窗口先出来, 保证 视频 → 主界面 的启动顺序
        threading.Timer(0.3, lambda: _open_browser(url)).start()
        server.serve_forever()
    except Exception as e:
        show_error_msg(func_name=func_name, error_msg=e)
