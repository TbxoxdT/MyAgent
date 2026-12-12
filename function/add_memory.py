import json

import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent.parent))

from function.show_error import show_error_msg

def add_memory(func_name, memory_file_path, add_memory_msg):
    func_name = "add_memory"
    try:
        memory_file_path = Path(memory_file_path)

        # 1. 先把现有的记忆读出来(文件不存在 / 是空文件 / 内容不是列表, 都当成空列表)
        history_memory = []
        if memory_file_path.exists():
            with open(memory_file_path, "r", encoding="utf-8") as f:
                memory_text = f.read()
            if memory_text.strip() != "":
                history_memory = json.loads(memory_text)
                if not isinstance(history_memory, list):
                    history_memory = []

        # 2. 追加这一条
        history_memory.append(add_memory_msg)

        # 3. 整个写回去
        # 不能用 open(..., "a") 追加: 那样写两次文件里就有两个 json 值,
        # 读的时候会报 JSONDecodeError: Extra data
        with open(memory_file_path, "w", encoding="utf-8") as f:
            json.dump(history_memory, f, ensure_ascii=False, indent=4)

        return "记忆添加成功"
    except Exception as e:
        error_text = show_error_msg(func_name=func_name, error_msg=e)
        return "记忆添加失败" + error_text