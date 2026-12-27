# ===== 网页版界面的后端 =====
# 只用 Python 标准库: http.server 提供页面和几个接口, 没有第三方依赖(不用 gradio)
# 前端文件在 The_UI/web/ 里: index.html / style.css / app.js / marked.min.js
#
# 接口一览:
#   GET  /                 页面
#   GET  /style.css 等     静态文件
#   GET  /api/info         左侧信息栏(余额/记忆条数/上次消耗)
#   GET  /api/events       SSE 推送: 进度/回复/信息更新/关闭提示
#   POST /api/chat         发送消息 -> 后台调用 function_main, 结果走 SSE
#   POST /api/timer        前端每秒调一次, 做空闲检测(到点自动发话/自动关闭)
#   POST /api/upload/pick  弹系统文件选择框选文件, 复制到上传文件夹并登记到《源文件信息.md》

import hashlib
import json
import mimetypes
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent))

from agent_function_main import function_main
from function.get_balance import get_balance
from function.get_path import get_app_dir
from function.sum_message import MAX_MEMORY_LEN
from The_UI import updater
from The_UI.workspace_store import WorkspaceStore

# ===================== 可调配置 =====================

# 空闲多久后 AI 主动发话（秒）。测试时可改成 20~30 秒方便观察
DEFAULT_IDLE_TIMEOUT = 120

# 最多主动发话次数：达到这个次数后，用户如果仍然不说话，
# 再等一个 IDLE_TIMEOUT 就自动关闭程序
DEFAULT_MAX_IDLE_TRIGGERS = 3

# 主动发话时，发给模型的"用户消息"内容（用户看不到，但模型会看到）
IDLE_PROMPT = (
    "（系统提示：用户已空闲一段时间，请主动和用户打个招呼，"
    "回顾之前的话题，或提醒用户是否还有任务需要继续。）"
)

# 背景图大小上限
MAX_BACKGROUND_BYTES = 20 * 1024 * 1024

# 启动时最多渲染多少条以往对话(防止记忆文件很大时页面卡)
MAX_HISTORY_MESSAGES = 200

# 调用链最多保留多少条(只放内存里, 关掉程序就没了)
MAX_LOG_ENTRIES = 500

THINK_OPEN = "<thinking>"
THINK_CLOSE = "</thinking>"
THINK_TAG_RE = re.compile(r"<thinking>.*?</thinking>", re.S)

# 头像种类: 模型 / 用户
AVATAR_KINDS = ("model", "user")

# 人设提示词里的"工作/聊天"默认段(旧版本聊天段的结束标签写错过, 所以这里不要求前后标签一致)
DEFAULT_BLOCK_RE = re.compile(r"<default_prompt_(?:work|chat)>.*?</default_prompt_(?:work|chat)>", re.S)


def strip_default_prompt_blocks(text):
    """去掉人设里 <default_prompt_work> / <default_prompt_chat> 的默认段"""
    return DEFAULT_BLOCK_RE.sub("", text or "")

# 设置页"说明"一栏里, 每个设置是干什么的 + 想改要怎么改
SETTINGS_HELP = [
    {"name": "模型", "desc": "对话用哪个模型，比如 deepseek-chat。想改：直接改「常规」里的这一栏，点右上角「保存」。"},
    {"name": "接口地址", "desc": "OpenAI 兼容的 base_url。想改：改这一栏 → 保存。"},
    {"name": "API Key", "desc": "存在 Windows 凭据管理器里（服务名 my_agent），不写进 setting.json。想换 Key：点这一栏的「设置」按钮直接填新的，存完立刻生效（也可以把 had_setting 改成 false 再重启、重新走设置向导）。"},
    {"name": "是否已完成初始化", "desc": "对应 setting.json 的 had_setting；为 false 时启动会弹设置向导。"},
    {"name": "用途", "desc": "「工作」偏执行任务，「聊天」偏闲聊。想改：改下拉框 → 保存（保存后会马上重新生成系统提示词）。"},
    {"name": "权限", "desc": "高权限 / 普通权限 / 低权限，影响给模型的安全规则。想改：改下拉框 → 保存（同样会重新生成系统提示词）。"},
    {"name": "单轮工具调用上限", "desc": "单轮对话里最多连续用多少次工具（默认 15）。想改：在「权限与用途」里改这个数字 → 保存；达到上限就会停下来提示你。"},
    {"name": "用户提示词（人设）", "desc": "系统提示词最前面你自己写的那段（「工作 / 聊天」默认段会自动接在后面）。想改：在「权限与用途」里改那个文本框 → 保存，立刻生效；留空就只用默认段。"},
    {"name": "程序目录", "desc": "固定是程序根目录（exe 所在文件夹），只显示不能改；想换位置：把整个程序文件夹搬到新地方再运行。"},
    {"name": "温度", "desc": "0~2，越大回复越发散。想改：改这一栏 → 保存。"},
    {"name": "时区", "desc": "当前时区，例如 UTC+8，给工具和提示词用。想改：改这一栏 → 保存。"},
    {"name": "视觉模型", "desc": "单独的识图模型（地址 / 模型名 / Key）。想启用：勾上「启用视觉模型」并填好地址、模型名 → 保存；视觉模型的 Key 存在凭据库里（image_agent），要换也是重新走设置向导。"},
    {"name": "自动发话", "desc": "空闲多少秒没说话 AI 会主动发一句，发满次数后再沉默同样时间就自动关闭。想改：改数字 → 保存。"},
    {"name": "外观", "desc": "背景图：点「选择图片」挑一张本地图（存到程序目录的 background/ 里），点「恢复默认」回到默认星空图；模型头像 / 用户头像：同样可以选图片（圆形显示），选完会弹裁剪框，拖动图片 / 滚轮缩放选好范围再点确定；默认是这个 logo。模型名字 / 用户名字：显示在各自头像上方（字号和「思考」一样 = 13px），名字和颜色都能改，颜色默认白色。"},
    {"name": "设置文件", "desc": "这些设置都存在程序目录的 setting.json 里；也可以直接改这个文件再重启程序。API Key 不在这里，在系统凭据管理器里。"},
]


def split_thinking(text):
    """把回复里的 <thinking>...</thinking> 拆出来, 返回 (思考块列表, 剩下的正文)"""
    text = text or ""
    blocks = []
    rest = ""
    index = 0
    while index < len(text):
        start = text.find(THINK_OPEN, index)
        if start == -1:
            rest += text[index:]
            break
        rest += text[index:start]
        content_start = start + len(THINK_OPEN)
        end = text.find(THINK_CLOSE, content_start)
        if end == -1:
            blocks.append(text[content_start:].strip())
            break
        blocks.append(text[content_start:end].strip())
        index = end + len(THINK_CLOSE)
    return blocks, rest


def get_web_dir():
    """前端静态文件(html/css/js)在哪

    源码运行: The_UI/web/
    打包后: PyInstaller 会把 The_UI/web 解压到 sys._MEIPASS/The_UI/web
    """
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent)) / "The_UI" / "web"
    return Path(__file__).resolve().parent / "web"


def exit_process():
    """自动关闭程序时调用(单独包一层, 方便测试时替换掉)"""
    os._exit(0)


def format_file_size(size):
    """把字节数说成好懂的大小"""
    if size >= 1024 * 1024:
        return "%.2f MB" % (size / (1024 * 1024))
    if size >= 1024:
        return "%.1f KB" % (size / 1024)
    return "%d B" % size


def _pick_files_dialog():
    """弹 Windows 文件选择框(可以多选), 返回选中的完整路径列表

    取消 -> []; 失败 -> None。
    用 PowerShell 的 WinForms 对话框: 不受线程限制, 而且能在打包的 exe 里直接用。
    """
    script = (
        "Add-Type -AssemblyName System.Windows.Forms | Out-Null; "
        "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
        "$form = New-Object System.Windows.Forms.Form; "
        "$form.TopMost = $true; $form.ShowInTaskbar = $false; $form.WindowState = 'Minimized'; "
        "$dialog = New-Object System.Windows.Forms.OpenFileDialog; "
        "$dialog.Multiselect = $true; $dialog.Title = '选择要上传的文件'; "
        "if ($dialog.ShowDialog($form) -eq [System.Windows.Forms.DialogResult]::OK) { $dialog.FileNames }; "
        "$form.Dispose()"
    )
    creation_flags = 0
    if hasattr(subprocess, "CREATE_NO_WINDOW"):
        creation_flags |= subprocess.CREATE_NO_WINDOW
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-STA", "-Command", script],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            creationflags=creation_flags, timeout=600,
        )
    except Exception:
        return None
    if result.returncode != 0:
        return None
    return [line.strip() for line in (result.stdout or "").splitlines() if line.strip()]


class WebApp:
    """整个程序的状态 + 逻辑(和原来 Gradio 版做的事一样, 只是换了个壳)"""

    def __init__(self, api_key, base_url, model, system_prompt_file_path,
                 memory_file_path, tool_call_file_path, setting_file_path):
        self.api_key = api_key
        self.base_url = base_url
        self.model = model
        self.system_prompt_file_path = system_prompt_file_path
        self.memory_file_path = memory_file_path
        self.tool_call_file_path = tool_call_file_path
        self.setting_file_path = setting_file_path

        # location 固定成程序根目录(就是 get_app_dir(), 可以理解成 BASE_PATH),
        # 用户改不了; 老配置里写错的(比如 Downloads)启动时自动修回来
        self.base_path = str(get_app_dir())
        try:
            with open(self.setting_file_path, "r", encoding="utf-8") as f:
                setting_data = json.load(f)
            if setting_data.get("location") != self.base_path:
                setting_data["location"] = self.base_path
                with open(self.setting_file_path, "w", encoding="utf-8") as f:
                    json.dump(setting_data, f, ensure_ascii=False, indent=4)
        except Exception:
            pass

        # 新版设置模板里多了新字段的话, 补进用户的 setting.json(已有的值一个字都不动)
        try:
            updater.ensure_setting_keys(self.setting_file_path)
        except Exception:
            pass

        # 工作区/对话存储: 记录在数据目录的 workspaces.json
        # 当前对话的记忆文件可能不是 main_memory.json, 所以 self.memory_file_path 跟着它走
        data_dir = Path(memory_file_path).parent.parent
        self.workspaces = WorkspaceStore(
            store_file=data_dir / "workspaces.json",
            default_memory_file=Path(memory_file_path),
        )
        self.memory_file_path = str(self.workspaces.current_memory_file())

        # 每次打开程序都是"新对话"界面(draft); 用户发了第一条消息 / 打开老对话才会离开
        self.draft = True

        # 空闲检测状态
        self.idle_state = {
            "last_active": time.time(),   # 最近一次用户交互 / 主动发话时间
            "triggered": False,           # 本轮空闲是否已经主动发过话
            "idle_count": 0,              # 本轮用户沉默期间已经主动发话的次数
        }
        self.idle_lock = threading.Lock()

        # 串行化模型调用：防止主动发话和用户消息同时写 main_memory.json
        self.model_lock = threading.Lock()

        # 防止重复启动关闭流程
        self.shutting_down = False

        # 最近一次成功查到的余额, 用来算"这次对话消耗了多少"
        self.balance_cache = {"value": None, "unit": ""}
        self.last_cost = "—"

        # 每个 SSE 连接对应一个队列; 要推送的内容就放进所有队列里
        self.clients = []
        self.clients_lock = threading.Lock()

        # 任务编号
        self.job_counter = 0
        self.job_lock = threading.Lock()

        # 上传文件的存放目录(临时目录)
        self.upload_dir = Path(tempfile.mkdtemp(prefix="myagent_uploads_"))
        # 上传记录: 每份上传的 副本路径 / 原文件路径 / 大小 / 类型 / 权限 / md5
        self.upload_records = []
        self.upload_info_file = self.upload_dir / "源文件信息.md"

        # 调用链日志: 只存在内存里, 关掉程序就没了(不写文件)
        self.logs = []
        self.logs_lock = threading.Lock()

        # 版本 / 更新状态: 启动时在后台去 GitHub 查最新 tag
        self.update_status = {
            "current": updater.APP_VERSION,
            "latest": "",
            "available": False,
            "error": "",
            "checked": False,
            "updating": False,
            "message": "",
        }
        self.update_lock = threading.Lock()
        threading.Thread(target=self.check_update, daemon=True).start()

    # ---------- SSE 推送 ----------
    def add_client(self, client_queue):
        with self.clients_lock:
            self.clients.append(client_queue)

    def remove_client(self, client_queue):
        with self.clients_lock:
            if client_queue in self.clients:
                self.clients.remove(client_queue)

    def broadcast(self, event):
        """把一条事件发给所有还连着的页面"""
        with self.clients_lock:
            clients = list(self.clients)
        for client_queue in clients:
            client_queue.put(event)

    # ---------- 调用链日志 ----------
    def add_log(self, kind, text):
        """记一条调用链日志(只放内存, 不写文件), 并推给页面

        kind: think(思考) / chat(对话) / tool(工具) / error(报错)
        """
        entry = {
            "time": time.strftime("%H:%M:%S"),
            "kind": kind,
            "text": str(text),
        }
        with self.logs_lock:
            self.logs.append(entry)
            if len(self.logs) > MAX_LOG_ENTRIES:
                self.logs = self.logs[-MAX_LOG_ENTRIES:]
        self.broadcast({"type": "log", "entry": entry})

    def logs_list(self):
        with self.logs_lock:
            return list(self.logs)

    # ---------- 记忆 / 余额 ----------
    def read_memory_count(self):
        """读记忆文件, 返回条数; 读不了就返回 0"""
        try:
            with open(self.memory_file_path, "r", encoding="utf-8") as f:
                memory_list = json.load(f)
            if isinstance(memory_list, list):
                return len(memory_list)
            return 0
        except Exception:
            return 0

    def memory_info(self):
        if self.draft:
            return {"count": 0, "max": MAX_MEMORY_LEN}
        return {"count": self.read_memory_count(), "max": MAX_MEMORY_LEN}

    def history(self):
        """把记忆里的以往对话拿出来, 给页面启动时渲染

        只要 user / assistant 且有文字的消息; 跳过轮次标记、tool 消息、
        只调工具没文字的 assistant、以及自动发话用的内部提示。
        新对话草稿(draft)状态下没有历史。
        """
        if self.draft:
            return []
        try:
            with open(self.memory_file_path, "r", encoding="utf-8") as f:
                entries = json.load(f)
        except Exception:
            return []
        if not isinstance(entries, list):
            return []

        messages = []
        pending_thinking = []      # 这轮里各段(工具调用前的)思考, 最后并到最终回复里, 别只剩最后一段
        for item in entries:
            if not isinstance(item, dict):
                continue
            role = item.get("role")
            content = item.get("content") or ""
            if role not in ("user", "assistant"):
                continue
            if item.get("tool_calls"):
                pending_thinking.extend(THINK_TAG_RE.findall(content))
                continue
            if role == "user" and content.strip() == IDLE_PROMPT.strip():
                pending_thinking = []
                continue
            if role == "user":
                pending_thinking = []
            if not content.strip():
                continue
            if role == "assistant" and pending_thinking:
                content = "".join(pending_thinking) + content
                pending_thinking = []
            message = {"role": role, "content": content}
            if role == "user" and item.get("time"):
                message["time"] = item.get("time")
            messages.append(message)
        return messages[-MAX_HISTORY_MESSAGES:]

    def parse_balance(self, balance_text):
        """从余额文字里抠出 (数值, 单位); 抠不出来返回 (None, "")"""
        match = re.search(r"当前余额:\s*(-?[0-9][0-9,]*(?:\.[0-9]+)?)\s*(\S*)", balance_text or "")
        if not match:
            return None, ""
        try:
            return float(match.group(1).replace(",", "")), match.group(2)
        except ValueError:
            return None, ""

    def info(self):
        """左侧信息栏: 查一次余额(同时更新缓存), 再返回记忆条数和上次消耗"""
        try:
            balance_text = get_balance(API_KEY=self.api_key, base_url=self.base_url)
        except Exception as e:
            balance_text = "查询失败: " + str(e)
        value, unit = self.parse_balance(balance_text)
        if value is not None:
            self.balance_cache["value"] = value
            self.balance_cache["unit"] = unit
        return {
            "model": self.model,
            "balance": balance_text,
            "memory": self.memory_info(),
            "cost": self.last_cost,
        }

    def after_conversation(self):
        """一轮对话结束后: 再查一次余额, 和上一次比, 算出这轮消耗"""
        before = self.balance_cache["value"]
        before_unit = self.balance_cache["unit"]
        cost_text = "—"
        balance_text = None
        try:
            text = get_balance(API_KEY=self.api_key, base_url=self.base_url)
            after, after_unit = self.parse_balance(text)
            if after is not None:
                balance_text = text
                if before is not None and before_unit == after_unit:
                    cost_text = "%.2f %s" % (before - after, after_unit)
                self.balance_cache["value"] = after
                self.balance_cache["unit"] = after_unit
        except Exception:
            pass
        self.last_cost = cost_text
        return {
            "memory": self.memory_info(),
            "cost": cost_text,
            "balance": balance_text,
        }

    # ---------- 工作区 / 对话 ----------
    def workspaces_view(self):
        data = self.workspaces.snapshot()
        data["draft"] = self.draft
        if self.draft:
            data["current_conversation"] = None
            for workspace in data.get("workspaces", []):
                for conversation in workspace.get("conversations", []):
                    conversation["current"] = False
        return data

    def switch_conversation(self, workspace_id, conversation_id):
        result = self.workspaces.switch(workspace_id, conversation_id)
        if result.get("ok"):
            self.memory_file_path = str(self.workspaces.current_memory_file())
            self.draft = False
            self.mark_active()
        return result

    def new_conversation(self, workspace_id=None):
        """进入"新对话"界面: 先不建对话, 等用户发第一条消息再建"""
        self.draft = True
        self.mark_active()
        return {"ok": True, "draft": True}

    def new_workspace(self, path, title=None):
        result = self.workspaces.create_workspace(path, title)
        if result.get("ok"):
            self.memory_file_path = str(self.workspaces.current_memory_file())
            self.mark_active()
        return result

    # ---------- 更新 ----------
    def update_snapshot(self):
        with self.update_lock:
            return dict(self.update_status)

    def check_update(self):
        """去 GitHub 查最新 tag(在后台线程里跑), 查完把状态推给页面"""
        info = updater.check_update()
        with self.update_lock:
            self.update_status.update(info)
            self.update_status["checked"] = True
            self.update_status["updating"] = False
            snapshot = dict(self.update_status)
        self.broadcast({"type": "update", "status": snapshot})

    def start_update(self):
        """点"更新"按钮: 后台下载 + 替换, 进度通过 SSE 推给页面"""
        status = self.update_snapshot()
        if status.get("updating"):
            return {"ok": False, "error": "正在更新中"}
        if not status.get("available"):
            return {"ok": False, "error": "当前已是最新版本"}
        with self.update_lock:
            self.update_status["updating"] = True
            self.update_status["message"] = "正在准备更新…"
            self.update_status["error"] = ""
            snapshot = dict(self.update_status)
        self.broadcast({"type": "update", "status": snapshot})

        def worker():
            def on_message(message):
                with self.update_lock:
                    self.update_status["message"] = message
                    snapshot = dict(self.update_status)
                self.broadcast({"type": "update", "status": snapshot})

            def on_percent(percent):
                with self.update_lock:
                    self.update_status["message"] = "正在下载… %d%%" % percent
                    snapshot = dict(self.update_status)
                self.broadcast({"type": "update", "status": snapshot})

            result = updater.apply_update(status.get("latest"), on_message=on_message, on_percent=on_percent)
            if result.get("ok"):
                with self.update_lock:
                    self.update_status["message"] = result.get("message", "更新完成")
                    snapshot = dict(self.update_status)
                self.broadcast({"type": "update", "status": snapshot})
                if result.get("needs_restart"):
                    # 给页面一点时间收到消息; 本进程退出后, 后台脚本会替换文件并重新启动
                    time.sleep(1.5)
                    exit_process()
            else:
                with self.update_lock:
                    self.update_status["updating"] = False
                    self.update_status["error"] = result.get("error", "更新失败")
                    self.update_status["message"] = ""
                    snapshot = dict(self.update_status)
                self.broadcast({"type": "update", "status": snapshot})

        threading.Thread(target=worker, daemon=True).start()
        return {"ok": True}

    # ---------- 说明页 ----------
    def help_view(self):
        """设置页"说明"那一栏的内容: 版本 / 设置说明 / 工具 / 当前版本的更新内容"""
        return {
            "version": updater.APP_VERSION,
            "settings": SETTINGS_HELP,
            "tools": self.tools_help(),
            "changelog": self.changelog_for_current(),
        }

    def tools_help(self):
        """从 tool_calling.json 里抠出 工具名 + 作用"""
        try:
            with open(self.tool_call_file_path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            return []
        tools = []
        for item in data or []:
            function = (item or {}).get("function") or {}
            name = function.get("name") or ""
            if not name:
                continue
            tools.append({
                "name": name,
                "description": function.get("description") or "",
            })
        return tools

    def changelog_for_current(self):
        """读 CHANGELOG.md, 取当前版本的那一段"""
        try:
            if getattr(sys, "frozen", False):
                base = Path(getattr(sys, "_MEIPASS", get_app_dir())) / "resources"
            else:
                base = Path(__file__).resolve().parent.parent
            text = (base / "CHANGELOG.md").read_text(encoding="utf-8")
        except Exception:
            return ""
        pattern = re.compile(r"^##\s*v?([0-9][0-9.]*)", re.M)
        sections = [(match.start(), match.group(1)) for match in pattern.finditer(text)]
        for index, (start, version) in enumerate(sections):
            if version == updater.APP_VERSION:
                end = sections[index + 1][0] if index + 1 < len(sections) else len(text)
                return text[start:end].strip()
        return ""

    # ---------- 设置页 ----------
    def ui_style(self):
        """聊天区要用的界面设置: 头像上方的名字 / 颜色"""
        try:
            with open(self.setting_file_path, "r", encoding="utf-8") as f:
                setting_data = json.load(f)
        except Exception:
            setting_data = {}
        return {
            "model_name": setting_data.get("chat_model_name") or "模型",
            "user_name": setting_data.get("chat_user_name") or "用户",
            "model_color": setting_data.get("chat_model_name_color") or "#ffffff",
            "user_color": setting_data.get("chat_user_name_color") or "#ffffff",
        }

    def save_api_key(self, api_key):
        """设置页"设置"按钮填的新 API Key: 存进系统凭据库, 立刻生效"""
        try:
            key = str(api_key or "").strip()
            if not key:
                return {"ok": False, "error": "API Key 不能为空"}
            import keyring
            keyring.set_password("my_agent", "api_key", key)
            self.api_key = key
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def settings_view(self):
        """设置页要的数据: setting.json 的内容 + 凭据库里有没有 key"""
        try:
            with open(self.setting_file_path, "r", encoding="utf-8") as f:
                setting_data = json.load(f)
        except Exception:
            setting_data = {}
        api_key_saved = False
        image_key_saved = False
        try:
            import keyring
            api_key_saved = bool(keyring.get_password("my_agent", "api_key"))
            image_key_saved = bool(keyring.get_password("image_agent", "image_api_key"))
        except Exception:
            pass
        # 用户提示词(人设): 去掉"工作/聊天"默认段之后, 剩下的就是用户自己写的那段
        personality = ""
        try:
            with open(self.system_prompt_file_path, "r", encoding="utf-8") as f:
                prompt_data = json.load(f)
            from system_prompt.person_system_prompt import default_prompt_work, default_prompt_chat
            personality = prompt_data.get("personality_system_prompt") or ""
            for block in (default_prompt_work, default_prompt_chat):
                personality = personality.replace(block, "")
            personality = strip_default_prompt_blocks(personality).strip()
        except Exception:
            personality = ""
        return {
            "settings": setting_data,
            "api_key_saved": api_key_saved,
            "image_key_saved": image_key_saved,
            "personality": personality,
        }

    def save_settings(self, payload):
        """设置页点了保存: 校验 -> 写 setting.json -> 立刻生效"""
        try:
            with open(self.setting_file_path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            data = {}

        try:
            model = str(payload.get("model", data.get("model") or "")).strip()
            base_url = str(payload.get("base_url", data.get("base_url") or "")).strip()
            if not model:
                raise ValueError("模型不能为空")
            if not base_url:
                raise ValueError("接口地址不能为空")

            agent_able = payload.get("agent_able", data.get("agent_able"))
            if agent_able not in ("工作", "聊天"):
                raise ValueError("用途只能是 工作 / 聊天")
            agent_power = payload.get("agent_power", data.get("agent_power"))
            if agent_power not in ("高权限", "普通权限", "低权限"):
                raise ValueError("权限只能是 高权限 / 普通权限 / 低权限")

            # 单轮对话最大工具调用次数(默认 15, 可以改成别的)
            try:
                max_use_tool_step = int(payload.get("max_use_tool_step", data.get("max_use_tool_step", 15)))
            except (TypeError, ValueError):
                raise ValueError("单轮工具调用上限要填整数")
            if max_use_tool_step < 1:
                raise ValueError("单轮工具调用上限要大于 0")

            try:
                temperature = float(payload.get("temperature", data.get("temperature", 0.7)))
            except (TypeError, ValueError):
                raise ValueError("温度要填数字")
            if not 0 <= temperature <= 2:
                raise ValueError("温度要在 0 到 2 之间")
            utc_offset = str(payload.get("utc_offset", data.get("utc_offset") or ""))

            image_api = dict(data.get("image_api") or {})
            new_image = payload.get("image_api") or {}
            image_api["have_image_api"] = bool(new_image.get("have_image_api", image_api.get("have_image_api", False)))
            image_api["image_api_key_base_url"] = new_image.get("image_api_key_base_url", image_api.get("image_api_key_base_url"))
            image_api["image_api_model"] = new_image.get("image_api_model", image_api.get("image_api_model"))

            auto_chat = dict(data.get("auto_chat") or {})
            new_auto = payload.get("auto_chat") or {}
            try:
                wait_time = int(new_auto.get("wait_time", auto_chat.get("wait_time", DEFAULT_IDLE_TIMEOUT)))
            except (TypeError, ValueError):
                raise ValueError("空闲等待要填整数")
            try:
                max_chat_step = int(new_auto.get("max_chat_step", auto_chat.get("max_chat_step", DEFAULT_MAX_IDLE_TRIGGERS)))
            except (TypeError, ValueError):
                raise ValueError("最多主动发话次数要填整数")
            if wait_time < 1 or max_chat_step < 1:
                raise ValueError("空闲等待和最多主动发话次数都要大于 0")
            auto_chat["wait_time"] = wait_time
            auto_chat["max_chat_step"] = max_chat_step
        except Exception as e:
            return {"ok": False, "error": str(e)}

        data["model"] = model
        data["base_url"] = base_url
        data["agent_able"] = agent_able
        data["agent_power"] = agent_power
        data["location"] = str(get_app_dir())   # 固定为程序目录, 设置页不让改
        data["temperature"] = temperature
        data["utc_offset"] = utc_offset
        data["image_api"] = image_api
        data["auto_chat"] = auto_chat
        data["max_use_tool_step"] = max_use_tool_step

        # 用户提示词(人设): 没传就不动; 传了(包括传空)就用新的
        personality = payload.get("personality")
        if personality is not None:
            personality = str(personality).strip()

        # 聊天区: 头像上方的名字和颜色(颜色必须是 #rrggbb, 不对就用白色)
        def _clean_color(value, default="#ffffff"):
            value = str(value or "").strip()
            return value if re.match(r"^#[0-9a-fA-F]{6}$", value) else default

        chat_model_name = str(payload.get("chat_model_name", data.get("chat_model_name", "模型")) or "模型").strip()[:20] or "模型"
        chat_user_name = str(payload.get("chat_user_name", data.get("chat_user_name", "用户")) or "用户").strip()[:20] or "用户"
        chat_model_color = _clean_color(payload.get("chat_model_name_color", data.get("chat_model_name_color")))
        chat_user_color = _clean_color(payload.get("chat_user_name_color", data.get("chat_user_name_color")))
        data["chat_model_name"] = chat_model_name
        data["chat_user_name"] = chat_user_name
        data["chat_model_name_color"] = chat_model_color
        data["chat_user_name_color"] = chat_user_color

        try:
            with open(self.setting_file_path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=4)
        except Exception as e:
            return {"ok": False, "error": "保存失败: " + str(e)}

        # 正在跑的程序也立刻用新设置
        self.model = model
        self.base_url = base_url
        self.update_prompts(agent_able, personality)
        return {"ok": True, "settings": data}

    def update_prompts(self, agent_able, personality=None):
        """改了"权限/用途"或"用户提示词"后, 把系统提示词也跟着重生成(保存就生效)"""
        try:
            from system_prompt.safe_system_prompt import safe_prompt
            from system_prompt.work_system_prompt import work_prompt
            from system_prompt.person_system_prompt import default_prompt_work, default_prompt_chat
        except Exception:
            return

        try:
            safe_prompt(func_name="settings", system_prompt_file_path=self.system_prompt_file_path, setting_file_path=self.setting_file_path)
            work_prompt(func_name="settings", system_prompt_file_path=self.system_prompt_file_path)
        except Exception:
            pass

        # 人设里那段"偏工作/偏聊天"换成新的, 用户自己写的人设保留
        # (personality 不为 None 时用传进来的新用户提示词)
        try:
            with open(self.system_prompt_file_path, "r", encoding="utf-8") as f:
                prompt_data = json.load(f)
            if personality is None:
                personality = prompt_data.get("personality_system_prompt") or ""
            for block in (default_prompt_work, default_prompt_chat):
                personality = personality.replace(block, "")
            personality = strip_default_prompt_blocks(personality)
            new_block = default_prompt_work if "工作" in agent_able else default_prompt_chat
            prompt_data["personality_system_prompt"] = personality.strip() + new_block
            with open(self.system_prompt_file_path, "w", encoding="utf-8") as f:
                json.dump(prompt_data, f, ensure_ascii=False, indent=4)
        except Exception:
            pass

    # ---------- 空闲状态 ----------
    def mark_active(self):
        """用户说话后调用: 重置空闲计时、触发标志和主动发话次数"""
        with self.idle_lock:
            self.idle_state["last_active"] = time.time()
            self.idle_state["triggered"] = False
            self.idle_state["idle_count"] = 0

    def read_auto_chat_setting(self):
        """读 setting.json 里的 auto_chat; 没有/写错就用默认值"""
        try:
            with open(self.setting_file_path, "r", encoding="utf-8") as f:
                setting_data = json.load(f)
        except Exception:
            setting_data = {}
        auto_chat = setting_data.get("auto_chat") or {}
        wait_time = auto_chat.get("wait_time")
        max_chat_step = auto_chat.get("max_chat_step")
        try:
            wait_time = int(wait_time) if wait_time is not None else DEFAULT_IDLE_TIMEOUT
        except (TypeError, ValueError):
            wait_time = DEFAULT_IDLE_TIMEOUT
        try:
            max_chat_step = int(max_chat_step) if max_chat_step is not None else DEFAULT_MAX_IDLE_TRIGGERS
        except (TypeError, ValueError):
            max_chat_step = DEFAULT_MAX_IDLE_TRIGGERS
        return wait_time, max_chat_step

    def timer_tick(self):
        """前端每秒调一次: 空闲够久就主动发话; 发满上限又沉默够久就关闭程序"""
        wait_time, max_chat_step = self.read_auto_chat_setting()

        # 还没开始聊(新对话界面)时: 不发话, 也不自动关闭
        if self.draft:
            return
        if self.shutting_down:
            return
        # 模型正在忙(用户消息或上一轮主动发话还没结束): 这次跳过
        if self.model_lock.locked():
            return

        now = time.time()
        with self.idle_lock:
            triggered = self.idle_state["triggered"]
            count = self.idle_state["idle_count"]
            last_active = self.idle_state["last_active"]

        # 关闭检测: 已经主动发满上限, 并且又沉默了一个等待时间
        if count >= max_chat_step and (now - last_active) >= wait_time:
            self.shutting_down = True
            text = (
                "（用户长时间未响应，已达到 %d 次主动提醒上限，"
                "程序将在 2 秒后自动关闭。）" % max_chat_step
            )
            self.broadcast({"type": "close", "text": text})
            threading.Timer(2.0, exit_process).start()
            return

        # 同一段空闲只触发一次主动发话
        if triggered:
            return
        # 已达到次数上限, 等关闭检测
        if count >= max_chat_step:
            return
        # 还没到空闲时间
        if now - last_active < wait_time:
            return

        # 触发主动发话: 标记状态、计数、并重置 last_active
        with self.idle_lock:
            self.idle_state["triggered"] = True
            self.idle_state["idle_count"] += 1
            self.idle_state["last_active"] = now
            current_count = self.idle_state["idle_count"]

        placeholder = "（正在思考… 第 %d/%d 次主动提醒）" % (current_count, max_chat_step)
        self.add_log("chat", "自动发话（第 %d/%d 次）" % (current_count, max_chat_step))
        self.start_job("auto", IDLE_PROMPT, placeholder)

    # ---------- 调模型 + 推送 ----------
    def new_job_id(self, kind):
        with self.job_lock:
            self.job_counter += 1
            return "%s-%d" % (kind, self.job_counter)

    def call_function_main(self, message, report, report_error, report_stream):
        """串行化调用 function_main, 防止并发写 memory 文件"""
        with self.model_lock:
            # 单轮最大工具调用次数: 用户在设置里可以改
            max_step = 15
            try:
                with open(self.setting_file_path, "r", encoding="utf-8") as f:
                    max_step = int(json.load(f).get("max_use_tool_step") or 15)
            except Exception:
                pass
            return function_main(
                message=message,
                history=[],
                func_name="web",
                api_key=self.api_key,
                base_url=self.base_url,
                model=self.model,
                system_prompt_file_path=self.system_prompt_file_path,
                memory_file_path=self.memory_file_path,
                tool_call_file_path=self.tool_call_file_path,
                status_callback=report,
                error_callback=report_error,
                stream_callback=report_stream,
                max_use_tool_step=max_step
            )

    def start_job(self, kind, message, placeholder):
        """后台跑一次对话, 进度和结果通过 SSE 推给页面"""
        job_id = self.new_job_id(kind)

        def worker():
            self.broadcast({"type": "start", "job": job_id, "kind": kind, "placeholder": placeholder})
            lines = []

            def report(text):
                lines.append("· " + str(text))
                self.broadcast({"type": "progress", "job": job_id, "lines": list(lines)})
                # 调用链分类: "正在思考…"这类算思考, 其余算工具
                text_text = str(text)
                if "正在思考" in text_text or "正在整理思路" in text_text:
                    self.add_log("think", text_text)
                else:
                    self.add_log("tool", text_text)

            def report_error(text):
                self.add_log("error", text)

            def report_stream(text):
                """流式回调: None=新一轮开始, 字符串=这一小段内容"""
                if text is None:
                    self.broadcast({"type": "stream_start", "job": job_id})
                else:
                    self.broadcast({"type": "delta", "job": job_id, "text": text})

            try:
                final_text = self.call_function_main(message, report, report_error, report_stream)
            except Exception as error:
                final_text = "出错了: " + str(error)
                report_error(final_text)
            self.broadcast({"type": "done", "job": job_id, "text": final_text or "（没有返回内容）"})

            # 调用链: 回复里的思考块 + 正文
            try:
                think_blocks, rest = split_thinking(final_text or "")
                for block in think_blocks:
                    if block:
                        self.add_log("think", block)
                if rest.strip():
                    self.add_log("chat", "助手：" + rest.strip())
            except Exception:
                pass

            # 当前对话最后更新时间(自动发话也会走到这里)
            try:
                self.workspaces.touch()
            except Exception:
                pass

            if kind == "auto":
                with self.idle_lock:
                    self.idle_state["triggered"] = False

            info = self.after_conversation()
            self.broadcast({
                "type": "info",
                "memory": info["memory"],
                "cost": info["cost"],
                "balance": info["balance"],
            })

        threading.Thread(target=worker, daemon=True).start()
        return job_id

    def submit_chat(self, text, files):
        """用户发了一条消息: 返回 job_id; 内容为空返回 None"""
        text = text or ""
        files = [p for p in (files or []) if p]
        if not text.strip() and not files:
            return None

        # 在新对话界面发了第一条消息: 这时才真正建一个新对话
        if self.draft:
            workspace = self.workspaces.current_workspace()
            workspace_id = workspace.get("id") if workspace else None
            result = self.workspaces.create_conversation(workspace_id)
            if result.get("ok"):
                self.draft = False
                self.memory_file_path = str(self.workspaces.current_memory_file())

        # 给模型看的话: 有文件就把路径/权限拼进去
        model_message = text
        if files:
            model_message = (text + "\n\n" + self.describe_uploaded_files(files)).strip()

        self.mark_active()
        # 当前对话: 第一条消息拿来当标题, 并更新时间
        try:
            self.workspaces.touch(text)
        except Exception:
            pass
        # 调用链: 记下用户这条消息
        if text.strip():
            self.add_log("chat", "用户：" + text.strip())
        else:
            self.add_log("chat", "用户：（上传了 %d 个文件）" % len(files))
        # 页面进程里已经调用过 mark_active; 之后任务在后台跑
        return self.start_job("chat", model_message, "（思考中…）")

    # ---------- 背景图 ----------
    def save_background(self, file_name, data):
        """把用户选的背景图存到 数据目录/background/background.xxx, 并记进 setting.json"""
        try:
            suffix = Path(file_name or "").suffix.lower()
            if suffix not in (".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"):
                suffix = ".jpg"
            data_dir = Path(self.setting_file_path).parent
            background_dir = data_dir / "background"
            background_dir.mkdir(parents=True, exist_ok=True)
            target = background_dir / ("background" + suffix)
            # 先删旧的(扩展名可能变了)
            for old in background_dir.glob("background.*"):
                try:
                    old.unlink()
                except Exception:
                    pass
            target.write_bytes(data)

            with open(self.setting_file_path, "r", encoding="utf-8") as f:
                setting_data = json.load(f)
            try:
                relative = target.resolve().relative_to(data_dir.resolve()).as_posix()
            except Exception:
                relative = str(target)
            setting_data["background_image"] = relative
            with open(self.setting_file_path, "w", encoding="utf-8") as f:
                json.dump(setting_data, f, ensure_ascii=False, indent=4)
            return {"ok": True, "name": Path(file_name or "background").name}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def reset_background(self):
        """恢复默认: 去掉背景图记录, 删掉存的那张图"""
        try:
            with open(self.setting_file_path, "r", encoding="utf-8") as f:
                setting_data = json.load(f)
            setting_data.pop("background_image", None)
            with open(self.setting_file_path, "w", encoding="utf-8") as f:
                json.dump(setting_data, f, ensure_ascii=False, indent=4)
            background_dir = Path(self.setting_file_path).parent / "background"
            if background_dir.exists():
                for old in background_dir.glob("background.*"):
                    try:
                        old.unlink()
                    except Exception:
                        pass
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    # ---------- 头像 ----------
    def save_avatar(self, kind, file_name, data):
        """保存头像: 数据目录/avatar/<model|user>.xxx, 记到 setting.json 的 avatar_model / avatar_user"""
        if kind not in AVATAR_KINDS:
            return {"ok": False, "error": "未知头像类型"}
        try:
            suffix = Path(file_name or "").suffix.lower()
            if suffix not in (".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"):
                suffix = ".jpg"
            data_dir = Path(self.setting_file_path).parent
            avatar_dir = data_dir / "avatar"
            avatar_dir.mkdir(parents=True, exist_ok=True)
            target = avatar_dir / (kind + suffix)
            # 先删旧的(扩展名可能变了)
            for old in avatar_dir.glob(kind + ".*"):
                try:
                    old.unlink()
                except Exception:
                    pass
            target.write_bytes(data)

            with open(self.setting_file_path, "r", encoding="utf-8") as f:
                setting_data = json.load(f)
            try:
                relative = target.resolve().relative_to(data_dir.resolve()).as_posix()
            except Exception:
                relative = str(target)
            setting_data["avatar_" + kind] = relative
            with open(self.setting_file_path, "w", encoding="utf-8") as f:
                json.dump(setting_data, f, ensure_ascii=False, indent=4)
            return {"ok": True, "name": Path(file_name or kind).name}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def reset_avatar(self, kind):
        """头像恢复默认(logo): 去掉记录, 删掉存的图"""
        if kind not in AVATAR_KINDS:
            return {"ok": False, "error": "未知头像类型"}
        try:
            with open(self.setting_file_path, "r", encoding="utf-8") as f:
                setting_data = json.load(f)
            setting_data.pop("avatar_" + kind, None)
            with open(self.setting_file_path, "w", encoding="utf-8") as f:
                json.dump(setting_data, f, ensure_ascii=False, indent=4)
            avatar_dir = Path(self.setting_file_path).parent / "avatar"
            if avatar_dir.exists():
                for old in avatar_dir.glob(kind + ".*"):
                    try:
                        old.unlink()
                    except Exception:
                        pass
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def avatar_file(self, kind):
        """当前头像文件(没设置过/文件没了返回 None)"""
        try:
            with open(self.setting_file_path, "r", encoding="utf-8") as f:
                setting_data = json.load(f)
            avatar = setting_data.get("avatar_" + kind) or ""
        except Exception:
            avatar = ""
        if not avatar:
            return None
        avatar_path = Path(avatar)
        if not avatar_path.is_absolute():
            avatar_path = Path(self.setting_file_path).parent / avatar_path
        if avatar_path.exists() and avatar_path.is_file():
            return avatar_path
        return None

    # ---------- 上传 ----------
    def _file_info(self, copy_path, source_path):
        """算一份文件的真实信息(大小 / 类型 / 权限 / md5)"""
        copy_path = Path(copy_path)
        try:
            size = copy_path.stat().st_size
        except Exception:
            size = 0
        mime_type = mimetypes.guess_type(str(copy_path))[0] or "未知"
        readable = os.access(copy_path, os.R_OK)
        writable = os.access(copy_path, os.W_OK)
        if readable and writable:
            power_text = "可读可写"
        elif readable:
            power_text = "只读"
        elif writable:
            power_text = "只写"
        else:
            power_text = "不可读写"
        try:
            digest = hashlib.md5(copy_path.read_bytes()).hexdigest()
        except Exception:
            digest = ""
        return {
            "ok": True,
            "name": copy_path.name,
            "path": str(copy_path),
            "source": str(source_path) if source_path else "",
            "size": size,
            "size_text": format_file_size(size),
            "type": mime_type,
            "permission": power_text,
            "md5": digest,
            "uploaded_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        }

    def save_upload_file(self, source_path):
        """用户选中的原文件: 复制一份到上传文件夹, 并登记到《源文件信息.md》"""
        try:
            source = Path(source_path)
            if not source.is_file():
                return None
            name = source.name or "file"
            target = self.upload_dir / name
            index = 1
            while target.exists():                            # 同名就加个序号
                target = self.upload_dir / ("%d_%s" % (index, name))
                index += 1
            shutil.copyfile(source, target)
            record = self._file_info(target, source)
            # 副本已经被删掉的旧记录顺手清掉
            self.upload_records = [r for r in self.upload_records if Path(r["path"]).exists()]
            self.upload_records.append(record)
            self._write_upload_info()
            return record
        except Exception:
            return None

    def _write_upload_info(self):
        """把《源文件信息.md》整个重写一遍(副本不见了的记录直接删掉)"""
        self.upload_records = [r for r in self.upload_records if Path(r["path"]).exists()]
        lines = [
            "# 源文件信息",
            "",
            "> 每次用户上传文件时由程序写入/更新。",
            "> 副本路径: 上传文件夹里的这份文件(读/看内容用这个);",
            "> 原文件路径: 用户电脑上真正的文件(要修改/删除/移动原文件用这个);",
            "> 如果信息和实际对不上(路径不存在 / 大小或 md5 变了), 按 [读]→[删]→[改]→[找]→[写] 纠正:",
            "> 读这里 → 删掉不对的记录 → 改正信息 → 用 [find_path] 找到真实文件 → 写回这个文件;",
            "> 文件确实不存在了, 就把那条记录删掉。",
            "",
        ]
        for index, record in enumerate(self.upload_records, 1):
            source = record.get("source") or ""
            source_exists = "是" if source and Path(source).exists() else "否"
            lines.append("## %d. %s" % (index, record["name"]))
            lines.append("- 副本路径: %s" % record["path"])
            lines.append("- 原文件路径: %s" % (source or "（未知）"))
            lines.append("- 大小: %s" % record["size_text"])
            lines.append("- 类型: %s" % record["type"])
            lines.append("- 权限: %s" % record["permission"])
            lines.append("- md5: %s" % record.get("md5", ""))
            lines.append("- 上传时间: %s" % record.get("uploaded_at", ""))
            lines.append("- 原文件还在: %s" % source_exists)
            lines.append("")
        try:
            self.upload_info_file.write_text("\n".join(lines), encoding="utf-8")
        except Exception:
            pass

    def describe_uploaded_files(self, file_paths):
        """把这次要发的上传文件拼成一段给模型看的话(含 副本路径 和 原文件路径)"""
        records_by_path = {str(Path(r["path"])): r for r in self.upload_records}
        lines = []
        for index, raw_path in enumerate(file_paths or [], 1):
            record = records_by_path.get(str(Path(raw_path)))
            if record is None:
                record = self._file_info(Path(raw_path), None)
            lines.append(
                "%d. 文件名: %s\n   副本路径(读/看内容用这个): %s\n   原文件路径(改/删原文件用这个): %s\n"
                "   大小: %s\n   类型: %s\n   权限: %s"
                % (index, record["name"], record["path"], record.get("source") or "（未知）",
                   record["size_text"], record["type"], record["permission"])
            )
        return (
            "用户上传了 %d 个文件（程序已复制一份到上传文件夹，并在里面生成了《源文件信息.md》）：\n%s\n"
            "上传文件夹: %s\n源文件信息: %s\n"
            "读取/查看内容 → 直接用“副本路径”；要修改、删除、移动用户的原文件 → 用“原文件路径”（改副本没用，原文件不会变）。\n"
            "这些信息可能过时：如果路径不存在或大小/md5 对不上，按 [读]→[删]→[改]→[找]→[写] 纠正"
            "（读源文件信息 → 删掉不对的记录 → 改 → 用 [find_path] 找真实文件 → 写回）；文件不存在就把那条记录删掉。"
            % (len(lines), "\n".join(lines), self.upload_dir, self.upload_info_file)
        )

    def pick_files(self):
        """点“📎”按钮: 弹系统文件选择框, 选好的文件复制到上传文件夹并登记"""
        try:
            paths = _pick_files_dialog()
        except Exception as e:
            return {"ok": False, "error": "打开文件对话框失败: " + str(e)}
        if paths is None:
            return {"ok": False, "error": "打开文件对话框失败"}
        files = []
        for source in paths:
            record = self.save_upload_file(source)
            if record:
                files.append(record)
        return {"ok": True, "files": files}


class UIHandler(BaseHTTPRequestHandler):
    """处理页面请求和几个接口"""

    protocol_version = "HTTP/1.1"
    server_version = "MyAgentUI"

    @property
    def app(self):
        return self.server.app

    # 默认会把每个请求打到控制台, 每秒一次 timer 太吵, 这里关掉
    def log_message(self, format, *args):
        pass

    # ---------- 小工具 ----------
    def send_json(self, payload, status=200):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, path, content_type):
        try:
            data = path.read_bytes()
        except Exception:
            self.send_json({"ok": False, "error": "找不到文件"}, status=404)
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def read_body(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return b""
        return self.rfile.read(length)

    # ---------- GET ----------
    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        web_dir = get_web_dir()

        if path == "/":
            self.send_file(web_dir / "index.html", "text/html; charset=utf-8")
        elif path == "/style.css":
            self.send_file(web_dir / "style.css", "text/css; charset=utf-8")
        elif path == "/app.js":
            self.send_file(web_dir / "app.js", "application/javascript; charset=utf-8")
        elif path == "/marked.min.js":
            self.send_file(web_dir / "marked.min.js", "application/javascript; charset=utf-8")
        elif path == "/logo.png":
            self.send_file(web_dir / "logo.png", "image/png")
        elif path == "/api/info":
            self.send_json(self.app.info())
        elif path == "/api/history":
            self.send_json({"messages": self.app.history(), "draft": self.app.draft})
        elif path == "/api/background":
            self.serve_background()
        elif path in ("/api/avatar/model", "/api/avatar/user"):
            self.serve_avatar(path.rsplit("/", 1)[-1])
        elif path == "/api/logs":
            self.send_json({"logs": self.app.logs_list()})
        elif path == "/api/workspaces":
            self.send_json(self.app.workspaces_view())
        elif path == "/api/update":
            self.send_json({"status": self.app.update_snapshot()})
        elif path == "/api/help":
            self.send_json(self.app.help_view())
        elif path == "/api/settings":
            self.send_json(self.app.settings_view())
        elif path == "/api/ui":
            self.send_json(self.app.ui_style())
        elif path == "/api/events":
            self.serve_events()
        else:
            self.send_json({"ok": False, "error": "not found"}, status=404)

    # ---------- 背景图 ----------
    def serve_background(self):
        """返回背景图: 用户设置过就用那张, 否则用默认的静态星空图"""
        app = self.app
        try:
            with open(app.setting_file_path, "r", encoding="utf-8") as f:
                setting_data = json.load(f)
            background = setting_data.get("background_image") or ""
        except Exception:
            background = ""
        if background:
            background_path = Path(background)
            if not background_path.is_absolute():
                background_path = Path(app.setting_file_path).parent / background_path
            if background_path.exists() and background_path.is_file():
                content_type = mimetypes.guess_type(str(background_path))[0] or "image/jpeg"
                try:
                    data = background_path.read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", content_type)
                    self.send_header("Content-Length", str(len(data)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(data)
                    return
                except Exception:
                    pass
        self.send_file(get_web_dir() / "default_background.jpg", "image/jpeg")

    # ---------- 头像 ----------
    def serve_avatar(self, kind):
        """返回头像: 用户设置过就用那张, 否则用默认的 logo"""
        if kind not in AVATAR_KINDS:
            self.send_json({"ok": False, "error": "未知头像类型"}, status=404)
            return
        avatar_path = self.app.avatar_file(kind)
        if avatar_path:
            content_type = mimetypes.guess_type(str(avatar_path))[0] or "image/png"
            try:
                data = avatar_path.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(data)
                return
            except Exception:
                pass
        self.send_file(get_web_dir() / "logo.png", "image/png")

    # ---------- SSE ----------
    def serve_events(self):
        """保持连接不断, 有事件就往里写一行 data: {...}"""
        client_queue = queue.Queue()
        self.app.add_client(client_queue)
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(b": connected\n\n")
            self.wfile.flush()
            while True:
                try:
                    event = client_queue.get(timeout=15)
                except queue.Empty:
                    # 长时间没消息就发个注释, 顺便检测连接还在不在
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
                    continue
                data = json.dumps(event, ensure_ascii=False)
                self.wfile.write(("data: " + data + "\n\n").encode("utf-8"))
                self.wfile.flush()
        except Exception:
            pass
        finally:
            self.app.remove_client(client_queue)
            self.close_connection = True

    # ---------- POST ----------
    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path

        if path == "/api/chat":
            try:
                body = json.loads(self.read_body().decode("utf-8") or "{}")
            except Exception:
                self.send_json({"ok": False, "error": "请求格式不对"}, status=400)
                return
            job_id = self.app.submit_chat(body.get("text", ""), body.get("files") or [])
            if job_id is None:
                self.send_json({"ok": False, "error": "消息是空的"})
            else:
                self.send_json({"ok": True, "job": job_id})
        elif path == "/api/timer":
            self.read_body()
            self.app.timer_tick()
            self.send_json({"ok": True})
        elif path == "/api/settings":
            try:
                body = json.loads(self.read_body().decode("utf-8") or "{}")
            except Exception:
                self.send_json({"ok": False, "error": "请求格式不对"}, status=400)
                return
            result = self.app.save_settings(body)
            self.send_json(result, status=(200 if result.get("ok") else 400))
        elif path == "/api/settings/api-key":
            try:
                body = json.loads(self.read_body().decode("utf-8") or "{}")
            except Exception:
                self.send_json({"ok": False, "error": "请求格式不对"}, status=400)
                return
            result = self.app.save_api_key(body.get("api_key", ""))
            self.send_json(result, status=(200 if result.get("ok") else 400))
        elif path == "/api/workspaces/switch":
            try:
                body = json.loads(self.read_body().decode("utf-8") or "{}")
            except Exception:
                self.send_json({"ok": False, "error": "请求格式不对"}, status=400)
                return
            result = self.app.switch_conversation(body.get("workspace"), body.get("conversation"))
            self.send_json(result, status=(200 if result.get("ok") else 400))
        elif path == "/api/workspaces/conversation":
            try:
                body = json.loads(self.read_body().decode("utf-8") or "{}")
            except Exception:
                self.send_json({"ok": False, "error": "请求格式不对"}, status=400)
                return
            result = self.app.new_conversation(body.get("workspace"))
            self.send_json(result, status=(200 if result.get("ok") else 400))
        elif path == "/api/workspaces/create":
            try:
                body = json.loads(self.read_body().decode("utf-8") or "{}")
            except Exception:
                self.send_json({"ok": False, "error": "请求格式不对"}, status=400)
                return
            result = self.app.new_workspace(body.get("path", ""), body.get("title"))
            self.send_json(result, status=(200 if result.get("ok") else 400))
        elif path == "/api/upload/pick":
            self.read_body()
            self.send_json(self.app.pick_files())
        elif path == "/api/background":
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0 or length > MAX_BACKGROUND_BYTES:
                self.send_json({"ok": False, "error": "图片太大或为空"}, status=413)
                return
            data = self.read_body()
            file_name = urllib.parse.unquote(self.headers.get("X-File-Name", "background"))
            self.send_json(self.app.save_background(file_name, data))
        elif path == "/api/background/reset":
            self.read_body()
            self.send_json(self.app.reset_background())
        elif path in ("/api/avatar/model", "/api/avatar/user"):
            kind = path.rsplit("/", 1)[-1]
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0 or length > MAX_BACKGROUND_BYTES:
                self.send_json({"ok": False, "error": "图片太大或为空"}, status=413)
                return
            data = self.read_body()
            file_name = urllib.parse.unquote(self.headers.get("X-File-Name", kind))
            self.send_json(self.app.save_avatar(kind, file_name, data))
        elif path in ("/api/avatar/model/reset", "/api/avatar/user/reset"):
            kind = path.split("/")[3]
            self.read_body()
            self.send_json(self.app.reset_avatar(kind))
        elif path == "/api/update":
            self.read_body()
            self.send_json(self.app.start_update())
        elif path == "/api/update/check":
            self.read_body()
            threading.Thread(target=self.app.check_update, daemon=True).start()
            self.send_json({"ok": True})
        else:
            self.send_json({"ok": False, "error": "not found"}, status=404)


class UIServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
