# ===== 工作区 / 对话(会话) 的存储 =====
# 工作区 = 用户的一个目录(文件夹); 一个工作区下面可以有很多个对话
# 每个对话有自己的记忆文件(默认那个就是 memory/main_memory.json)
# 记录写在数据目录的 workspaces.json 里(数据目录 = memory 文件夹的上一级)
#
# workspaces.json 结构:
# {
#   "version": 1,
#   "current": {"workspace": "ws-xxxx", "conversation": "conv-xxxx"},
#   "workspaces": [
#     {
#       "id": "ws-xxxx",
#       "path": "D:\\my_agent",
#       "title": "my_agent",
#       "conversations": [
#         {"id": "conv-xxxx", "title": "你好", "memory_file": "memory/main_memory.json",
#          "created_at": "2026-12-26 16:00:00", "updated_at": "2026-12-26 16:05:00"}
#       ]
#     }
#   ]
# }

import json
import re
import shutil
import sys
import threading
import time
import uuid
from pathlib import Path

DEFAULT_CONVERSATION_TITLE = "新对话"
MAX_PREVIEW_CHARS = 90
MAX_MEMORY_FILE_BYTES = 5 * 1024 * 1024


def _now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _strip_thinking(text):
    """把 <thinking>...</thinking> 去掉, 预览里不显示思考内容"""
    return re.sub(r"<thinking>.*?</thinking>", "", text or "", flags=re.S)


class WorkspaceStore:
    """workspaces.json 的读写 + 当前对话管理"""

    def __init__(self, store_file, default_memory_file):
        self.store_file = Path(store_file)
        self.default_memory_file = Path(default_memory_file)
        # 数据目录 = memory/main_memory.json 的上一级(也就是 my_agent 根目录)
        self.data_dir = self.default_memory_file.parent.parent
        # 各个对话的记忆文件都放这里: memory/conversations/
        self.conversations_dir = self.default_memory_file.parent / "conversations"
        self.lock = threading.RLock()
        self.data = self._load()

    # ---------- 读 / 写 ----------
    def _load(self):
        try:
            if self.store_file.exists():
                with open(self.store_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict) and isinstance(data.get("workspaces"), list) and data["workspaces"]:
                    self._normalize(data)
                    self.data = data
                    return data
        except Exception:
            pass
        return self._init_default()

    def _normalize(self, data):
        for workspace in data.get("workspaces") or []:
            workspace.setdefault("path", "")
            workspace.setdefault("title", workspace.get("path") or "")
            if not isinstance(workspace.get("conversations"), list):
                workspace["conversations"] = []
            for conversation in workspace["conversations"]:
                conversation.setdefault("title", DEFAULT_CONVERSATION_TITLE)
                conversation.setdefault("created_at", "")
                conversation.setdefault("updated_at", conversation.get("created_at", ""))
                if not conversation.get("memory_file"):
                    conversation["memory_file"] = self._relative_to_data(self.default_memory_file)
                # 老版本: 记忆文件散在 memory/ 下面 -> 统一搬进 memory/conversations/
                self._move_memory_into_folder(conversation)
        data.setdefault("current", {})

    def _save(self):
        try:
            self.store_file.parent.mkdir(parents=True, exist_ok=True)
            with open(self.store_file, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=4)
        except Exception:
            pass

    def _relative_to_data(self, path):
        """尽量把路径存成相对数据目录的, 程序搬家也不怕"""
        try:
            return Path(path).resolve().relative_to(self.data_dir.resolve()).as_posix()
        except Exception:
            return str(path)

    def _conversation_template_file(self):
        """新对话记忆的出厂模板: resources/conversations/empty.json"""
        if getattr(sys, "frozen", False):
            base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent)) / "resources"
        else:
            base = Path(__file__).resolve().parent.parent / "resources"
        return base / "conversations" / "empty.json"

    def _move_memory_into_folder(self, conversation):
        """把对话的记忆文件放进 memory/conversations/<对话id>.json"""
        try:
            old_path = self.memory_path(conversation)
            new_path = self.conversations_dir / (str(conversation.get("id")) + ".json")
            if old_path.resolve() == new_path.resolve():
                return
            self.conversations_dir.mkdir(parents=True, exist_ok=True)
            if old_path.exists() and not new_path.exists():
                shutil.copyfile(old_path, new_path)
                if old_path.resolve() == self.default_memory_file.resolve():
                    # main_memory.json 留给开机自检当占位(空数组), 真正的记忆在 conversations/ 里
                    old_path.write_text("[]", encoding="utf-8")
                else:
                    old_path.unlink()
            elif not new_path.exists():
                new_path.write_text("[]", encoding="utf-8")
            conversation["memory_file"] = self._relative_to_data(new_path)
        except Exception:
            pass

    def _default_workspace_dir(self):
        """默认工作区用哪个目录: 设置里的 location(下载目录), 没有就用数据目录"""
        try:
            setting_file = self.data_dir / "setting.json"
            if setting_file.exists():
                with open(setting_file, "r", encoding="utf-8") as f:
                    setting_data = json.load(f)
                location = setting_data.get("location")
                if location:
                    directory = Path(str(location)).expanduser()
                    if directory.is_absolute() and directory.is_dir():
                        return directory
        except Exception:
            pass
        return self.data_dir

    def _init_default(self):
        """第一次用: 建一个默认工作区(目录用设置里的 location, 没有就用程序目录), 对话指向原来的记忆文件"""
        try:
            mtime = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self.default_memory_file.stat().st_mtime))
        except Exception:
            mtime = _now()
        workspace_dir = self._default_workspace_dir()
        conversation_id = "conv-" + uuid.uuid4().hex[:8]
        memory_file = self.conversations_dir / (conversation_id + ".json")
        workspace = {
            "id": "ws-" + uuid.uuid4().hex[:8],
            "path": str(workspace_dir),
            "title": workspace_dir.name or str(workspace_dir),
            "conversations": [
                {
                    "id": conversation_id,
                    "title": DEFAULT_CONVERSATION_TITLE,
                    "memory_file": self._relative_to_data(memory_file),
                    "created_at": mtime,
                    "updated_at": mtime,
                }
            ],
        }
        data = {
            "version": 1,
            "current": {
                "workspace": workspace["id"],
                "conversation": workspace["conversations"][0]["id"],
            },
            "workspaces": [workspace],
        }
        # 把原来的 main_memory.json 内容搬进 memory/conversations/,
        # main_memory.json 留个空数组占位(开机自检要用它)
        try:
            self.conversations_dir.mkdir(parents=True, exist_ok=True)
            if self.default_memory_file.exists():
                shutil.copyfile(self.default_memory_file, memory_file)
                self.default_memory_file.write_text("[]", encoding="utf-8")
            else:
                memory_file.write_text("[]", encoding="utf-8")
        except Exception:
            pass
        self.data = data
        self._save()
        return data

    # ---------- 查找 ----------
    def _workspace(self, workspace_id):
        for workspace in self.data.get("workspaces") or []:
            if workspace.get("id") == workspace_id:
                return workspace
        return None

    def _conversation(self, workspace, conversation_id):
        for conversation in (workspace or {}).get("conversations") or []:
            if conversation.get("id") == conversation_id:
                return conversation
        return None

    def ensure_current(self):
        """保证 current 指向存在的 工作区/对话, 不合法就退回到第一个"""
        with self.lock:
            current = self.data.get("current") or {}
            workspace = self._workspace(current.get("workspace"))
            if workspace is None:
                workspaces = self.data.get("workspaces") or []
                workspace = workspaces[0] if workspaces else None
            conversation = self._conversation(workspace, current.get("conversation"))
            if conversation is None and workspace:
                conversations = workspace.get("conversations") or []
                conversation = conversations[0] if conversations else None

            workspace_id = workspace.get("id") if workspace else None
            conversation_id = conversation.get("id") if conversation else None
            if current.get("workspace") != workspace_id or current.get("conversation") != conversation_id:
                self.data["current"] = {"workspace": workspace_id, "conversation": conversation_id}
                self._save()
            return workspace, conversation

    def current_workspace(self):
        with self.lock:
            return self.ensure_current()[0]

    def current_conversation(self):
        with self.lock:
            return self.ensure_current()[1]

    def memory_path(self, conversation):
        """对话记忆文件的完整路径"""
        memory_file = (conversation or {}).get("memory_file") or self.default_memory_file
        path = Path(memory_file)
        if not path.is_absolute():
            path = self.data_dir / path
        return path

    def current_memory_file(self):
        """当前对话的记忆文件; 文件不在就建一个空的, 免得读记忆时出错"""
        with self.lock:
            _, conversation = self.ensure_current()
            path = self.memory_path(conversation) if conversation else self.default_memory_file
            try:
                if not path.exists():
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text("[]", encoding="utf-8")
            except Exception:
                pass
            return path

    # ---------- 预览 / 时间 / 标题 ----------
    def preview(self, conversation):
        """给工作区卡片显示的一小段预览: 最后一条有文字的消息(去掉思考)"""
        try:
            path = self.memory_path(conversation)
            if not path.exists() or path.stat().st_size > MAX_MEMORY_FILE_BYTES:
                return ""
            with open(path, "r", encoding="utf-8") as f:
                entries = json.load(f)
            if not isinstance(entries, list):
                return ""
            for item in reversed(entries):
                if not isinstance(item, dict):
                    continue
                if item.get("role") not in ("assistant", "user"):
                    continue
                content = _strip_thinking(item.get("content") or "").strip()
                if not content:
                    continue
                content = " ".join(content.split())
                return content[:MAX_PREVIEW_CHARS]
            return ""
        except Exception:
            return ""

    def _title_from_memory(self, conversation):
        """没起名的对话: 用记忆里第一条用户消息当标题"""
        try:
            path = self.memory_path(conversation)
            if not path.exists() or path.stat().st_size > MAX_MEMORY_FILE_BYTES:
                return ""
            with open(path, "r", encoding="utf-8") as f:
                entries = json.load(f)
            if not isinstance(entries, list):
                return ""
            for item in entries:
                if not isinstance(item, dict) or item.get("role") != "user":
                    continue
                content = (item.get("content") or "").strip()
                if not content or content.startswith("（系统提示：用户已空闲"):
                    continue
                title = " ".join(content.split())[:24]
                if title:
                    return title
            return ""
        except Exception:
            return ""

    def touch(self, text=None):
        """当前对话更新一下时间; 如果是还没起名的对话, 用第一条消息当标题"""
        with self.lock:
            _, conversation = self.ensure_current()
            if conversation is None:
                return
            conversation["updated_at"] = _now()
            if text and conversation.get("title") in (None, "", DEFAULT_CONVERSATION_TITLE):
                title = self._title_from_memory(conversation) or " ".join(str(text).split())[:24]
                if title:
                    conversation["title"] = title
            self._save()

    # ---------- 新建 / 切换 ----------
    def _new_conversation_record(self):
        conversation_id = "conv-" + uuid.uuid4().hex[:8]
        target = self.conversations_dir / (conversation_id + ".json")
        try:
            self.conversations_dir.mkdir(parents=True, exist_ok=True)
            template = self._conversation_template_file()
            if template.exists():
                shutil.copyfile(template, target)
            else:
                target.write_text("[]", encoding="utf-8")
        except Exception:
            pass
        now = _now()
        return {
            "id": conversation_id,
            "title": DEFAULT_CONVERSATION_TITLE,
            "memory_file": self._relative_to_data(target),
            "created_at": now,
            "updated_at": now,
        }

    def create_conversation(self, workspace_id):
        with self.lock:
            workspace = self._workspace(workspace_id)
            if workspace is None:
                return {"ok": False, "error": "找不到这个工作区"}
            conversation = self._new_conversation_record()
            workspace.setdefault("conversations", []).insert(0, conversation)
            self.data["current"] = {"workspace": workspace["id"], "conversation": conversation["id"]}
            self._save()
            return {"ok": True, "workspace": workspace["id"], "conversation": conversation["id"]}

    def switch(self, workspace_id, conversation_id):
        with self.lock:
            workspace = self._workspace(workspace_id)
            if workspace is None:
                return {"ok": False, "error": "找不到这个工作区"}
            conversation = self._conversation(workspace, conversation_id)
            if conversation is None:
                return {"ok": False, "error": "找不到这个对话"}
            self.data["current"] = {"workspace": workspace["id"], "conversation": conversation["id"]}
            self._save()
            return {"ok": True, "workspace": workspace["id"], "conversation": conversation["id"]}

    def create_workspace(self, path, title=None):
        """新建工作区(目录必须存在); 建完会顺手建一个空对话并切过去"""
        try:
            raw = str(path or "").strip()
            if not raw:
                return {"ok": False, "error": "请填工作区目录"}
            directory = Path(raw).expanduser()
            if not directory.is_absolute():
                return {"ok": False, "error": "工作区目录要填绝对路径"}
            if not directory.is_dir():
                return {"ok": False, "error": "这个目录不存在: " + raw}
            try:
                directory = directory.resolve()
            except Exception:
                pass

            with self.lock:
                for workspace in self.data.get("workspaces") or []:
                    try:
                        same = Path(workspace.get("path") or "").resolve() == directory
                    except Exception:
                        same = False
                    if same:
                        return {"ok": True, "existed": True, "workspace": workspace.get("id")}

                workspace = {
                    "id": "ws-" + uuid.uuid4().hex[:8],
                    "path": str(directory),
                    "title": (str(title).strip() if title else "") or directory.name or str(directory),
                    "conversations": [],
                }
                conversation = self._new_conversation_record()
                workspace["conversations"].append(conversation)
                self.data["workspaces"].insert(0, workspace)
                self.data["current"] = {"workspace": workspace["id"], "conversation": conversation["id"]}
                self._save()
                return {"ok": True, "workspace": workspace["id"], "conversation": conversation["id"]}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    # ---------- 给页面用 ----------
    def snapshot(self):
        with self.lock:
            current_workspace, current_conversation = self.ensure_current()
            current_workspace_id = current_workspace.get("id") if current_workspace else None
            current_conversation_id = current_conversation.get("id") if current_conversation else None

            workspaces = []
            for workspace in self.data.get("workspaces") or []:
                conversations = []
                for conversation in workspace.get("conversations") or []:
                    title = conversation.get("title") or ""
                    if not title or title == DEFAULT_CONVERSATION_TITLE:
                        title = self._title_from_memory(conversation) or DEFAULT_CONVERSATION_TITLE
                    conversations.append({
                        "id": conversation.get("id"),
                        "title": title,
                        "updated_at": conversation.get("updated_at") or "",
                        "preview": self.preview(conversation),
                        "current": conversation.get("id") == current_conversation_id,
                    })
                workspaces.append({
                    "id": workspace.get("id"),
                    "path": workspace.get("path") or "",
                    "title": workspace.get("title") or workspace.get("path") or "",
                    "conversations": conversations,
                })
            return {
                "workspaces": workspaces,
                "current_workspace": current_workspace_id,
                "current_conversation": current_conversation_id,
            }
