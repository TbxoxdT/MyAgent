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
#   POST /api/upload       上传文件(请求体是文件的二进制), 返回保存路径和文件信息

import json
import mimetypes
import os
import queue
import re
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

# 单个上传文件的大小上限
MAX_UPLOAD_BYTES = 50 * 1024 * 1024

# 启动时最多渲染多少条以往对话(防止记忆文件很大时页面卡)
MAX_HISTORY_MESSAGES = 200

# 调用链最多保留多少条(只放内存里, 关掉程序就没了)
MAX_LOG_ENTRIES = 500

THINK_OPEN = "<thinking>"
THINK_CLOSE = "</thinking>"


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

        # 调用链日志: 只存在内存里, 关掉程序就没了(不写文件)
        self.logs = []
        self.logs_lock = threading.Lock()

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
        for item in entries:
            if not isinstance(item, dict):
                continue
            role = item.get("role")
            content = item.get("content") or ""
            if role not in ("user", "assistant"):
                continue
            if item.get("tool_calls"):
                continue
            if role == "user" and content.strip() == IDLE_PROMPT.strip():
                continue
            if not content.strip():
                continue
            messages.append({"role": role, "content": content})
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

    # ---------- 设置页 ----------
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
        return {
            "settings": setting_data,
            "api_key_saved": api_key_saved,
            "image_key_saved": image_key_saved,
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

        try:
            with open(self.setting_file_path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=4)
        except Exception as e:
            return {"ok": False, "error": "保存失败: " + str(e)}

        # 正在跑的程序也立刻用新设置
        self.model = model
        self.base_url = base_url
        self.update_prompts(agent_able)
        return {"ok": True, "settings": data}

    def update_prompts(self, agent_able):
        """改了"权限/用途"后, 把系统提示词也跟着重生成(保存就生效)"""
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
        try:
            with open(self.system_prompt_file_path, "r", encoding="utf-8") as f:
                prompt_data = json.load(f)
            personality = prompt_data.get("personality_system_prompt") or ""
            for block in (default_prompt_work, default_prompt_chat):
                personality = personality.replace(block, "")
            new_block = default_prompt_work if "工作" in agent_able else default_prompt_chat
            prompt_data["personality_system_prompt"] = personality + new_block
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
                stream_callback=report_stream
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
            model_message = (text + "\n\n" + describe_uploaded_files(files)).strip()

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

    # ---------- 上传 ----------
    def save_upload(self, file_name, data):
        """把上传的文件存到临时目录, 返回给前端/模型用的信息"""
        name = Path(file_name or "file").name or "file"   # 只留文件名, 防止路径乱跑
        target = self.upload_dir / name
        index = 1
        while target.exists():                            # 同名就加个序号
            target = self.upload_dir / ("%d_%s" % (index, name))
            index += 1
        target.write_bytes(data)

        mime_type = mimetypes.guess_type(str(target))[0] or "未知"
        readable = os.access(target, os.R_OK)
        writable = os.access(target, os.W_OK)
        if readable and writable:
            power_text = "可读可写"
        elif readable:
            power_text = "只读"
        elif writable:
            power_text = "只写"
        else:
            power_text = "不可读写"
        return {
            "ok": True,
            "path": str(target),
            "name": name,
            "size": len(data),
            "size_text": format_file_size(len(data)),
            "type": mime_type,
            "permission": power_text,
        }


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
        elif path == "/api/logs":
            self.send_json({"logs": self.app.logs_list()})
        elif path == "/api/workspaces":
            self.send_json(self.app.workspaces_view())
        elif path == "/api/settings":
            self.send_json(self.app.settings_view())
        elif path == "/api/events":
            self.serve_events()
        else:
            self.send_json({"ok": False, "error": "not found"}, status=404)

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
        elif path == "/api/upload":
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_UPLOAD_BYTES:
                self.send_json({"ok": False, "error": "文件太大了"}, status=413)
                return
            data = self.read_body()
            file_name = urllib.parse.unquote(self.headers.get("X-File-Name", "file"))
            self.send_json(self.app.save_upload(file_name, data))
        else:
            self.send_json({"ok": False, "error": "not found"}, status=404)


class UIServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
