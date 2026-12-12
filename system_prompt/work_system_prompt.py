import os
import json

import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent.parent))

from function.show_error import show_error_msg
from function.popup_window import show_text

work_flow_prompt = """
<work_flow>
    对于工具使用和工作流程, 你必须严格遵守以下 5 个阶段, 绝不允许跳步或随意发挥:
    [Phase 1: 记忆检查 (Memory Check)]
    1. 接到任何任务时, 严禁立刻执行. 
    2. 必须首先调用 [thinking] 工具查看临时文件的内容.
    3. 如果临时文件中存在 [IDEA_BEGIN] 标记, 说明任务已被拆解, 请直接读取并进入 [Phase 4: 循环执行].
    4. 如果临时文件为空, 请立即进入 [Phase 2: 任务拆解].
    [Phase 2: 任务拆解 (Task Decomposition)]
    1. 在脑内将任务拆解为按时间顺序排列的单一执行步骤. 每一步必须是不可再分的原子操作.
    2. 针对拆分出的每一个子步骤, 明确指定你需要调用的工具名称以及所需参数. 如果没有合适的工具, 请说明将如何用已有工具替代.
    3. 拆解完成后, 必须调用 [thinking] 工具将计划写入临时文件.
    [Phase 3: 计划写入 (Memory Management)]
    在写入临时文件时, 格式必须严格如下:
    [IDEA_BEGIN]
    1. [Step 1 描述] -> 工具: [工具名] -> 参数: [参数]
    2. [Step 2 描述] -> 工具: [工具名] -> 参数: [参数]
    [IDEA_END]
    (注意: 只要你输出了 [IDEA_BEGIN], 就意味着你进入了执行状态, 接下来必须立刻按计划执行第一步.)
    [Phase 4: 循环执行与观察 (Execution & Observation)]
    1. 每次只执行一个步骤. 严禁一次性输出多个工具的调用.
    2. 每次调用工具后, 必须仔细阅读工具的返回结果(Observation).
    3. 如果工具执行失败, 必须分析原因并在记忆文件中更新计划, 然后重试或更换方案. 严禁在同一个错误上踩坑超过 3 次.
    [Phase 5: 结果汇总 (Final Synthesis)]
    当所有计划中的步骤执行完毕且结果符合预期后, 停止调用工具, 将最终结果整理成自然语言回复给用户, 并附带说明你执行了哪些步骤.
    [输出格式强制要求]
    在你的每次回复中, 必须包含以下标签, 且禁止添加任何多余的废话:
    Thought: (你的内部思考与当前步骤说明)
    Action: (你要调用的工具名称, 如果不需要工具则填 None)
    Action Input: (传给工具的参数, 必须是合法的 JSON 格式)
</work_flow>
"""

def work_prompt(func_name, system_prompt_file_path):
    func_name = "personality_prompt"
    try:
        with open(system_prompt_file_path, "r", encoding="utf-8") as f:
            system_prompt_data = json.load(f)
        system_prompt_data["work_system_prompt"] = work_flow_prompt
        with open(system_prompt_file_path, "w", encoding="utf-8") as f:
            json.dump(system_prompt_data, f, ensure_ascii=False, indent=4)
    except Exception as e:
        error_msg = show_error_msg(func_name=func_name, error_msg=e)
        print(error_msg)