import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent.parent))

from function.get_path import get_data_path

# 旧版本的"临时思考"文件(所有对话共用一份); 现在只在拿不到对话记忆路径时兜底用
OLD_THINKING_FILE_PATH = get_data_path("memory") / "item_memory.md"


def _thinking_file_path(memory_file_path=None):
    """临时思考文件的位置: 每个对话单独一个

    例: memory/conversations/<对话id>.json -> memory/conversations/item_memory/<对话id>.md
    没有对话记忆路径(比如单独调用这个工具)时, 用旧的共享文件 memory/item_memory.md
    """
    if memory_file_path:
        memory = Path(memory_file_path)
        return memory.parent / "item_memory" / (memory.stem + ".md")
    return OLD_THINKING_FILE_PATH


def thinking(use_mod, thinking_text="", memory_file_path=None):
    """use_mod 分为 read 和 write, 用于 api 写入和查看思考过程(临时记忆, 每个对话单独一个文件)"""
    thinking_file = _thinking_file_path(memory_file_path)
    try:
        if use_mod in {"write"}:
            thinking_file.parent.mkdir(parents=True, exist_ok=True)
            with open(thinking_file, "w", encoding="utf-8") as f:
                f.write(thinking_text or "")
                return "写入成功"
        elif use_mod in {"read"}:
            # 这个对话还没写过 -> 当成空文件, 不要报错
            if not thinking_file.exists():
                return "读取成功,但内容是空的(还没有写过思考)"
            with open(thinking_file, "r", encoding="utf-8") as f:
                think_msg = f.read()
            # 文件是空的时候别返回空串, 不然模型分不清"没写过"和"读到了但没内容"
            if think_msg.strip() == "":
                return "读取成功,但内容是空的(还没有写过思考)"
            # 读完后清空临时记忆文件
            with open(thinking_file, "w", encoding="utf-8") as f:
                f.write("")
            return f"读取成功,内容:{think_msg},根据工具[thinking]的内容,临时记忆文件已清空"
        else:
            return "错误,参数可能有问题"
    except Exception as e:
        return f"[thinking]错误,原因:{e}"
