import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent.parent))

from function.get_path import get_data_path

# 临时思考文件: 根目录统一从 get_path 拿, 打包成 exe 之后也指得对
THINKING_FILE_PATH = get_data_path("memory") / "item_memory.md"


def thinking(use_mod, thinking_text):
    """use_mod分为read和write两个参数,用于api进行写入和查看思考过程,thinking_text不可为空"""
    thinking_file_path = THINKING_FILE_PATH
    try:
        if use_mod in {"write"}:
            with open(thinking_file_path, "w", encoding="utf-8") as f:
                f.write(thinking_text)
                return "写入成功"
        elif use_mod in {"read"}:
            with open(thinking_file_path, "r", encoding="utf-8") as f:
                think_msg = f.read()
            # 文件是空的时候别返回空串, 不然模型分不清"没写过"和"读到了但没内容"
            if think_msg.strip() == "":
                return "读取成功,但内容是空的(还没有写过思考)"
            # 读完后清空临时记忆文件
            with open(thinking_file_path, "w", encoding="utf-8") as f:
                f.write("")
            return f"读取成功,内容:{think_msg},根据工具[thinking]的内容,临时记忆文件已清空"
        else:
            return "错误,参数可能有问题"
    except Exception as e:
        return f"[thinking]错误,原因:{e}"