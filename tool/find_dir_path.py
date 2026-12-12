import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent))

from function.show_error import show_error_msg

def find_dir_path(directory: str, keyword: str, max_results: int = 20):
    """在指定目录下递归查找文件夹"""
    func_name = "find_dir_path"
    try:
        target_dir = Path(directory)
        
        # 1. 检查目录是否存在
        if not target_dir.exists():
            return f"错误：目录不存在 -> {directory}"
        if not target_dir.is_dir():
            return f"错误：提供的是一个文件而不是目录 -> {directory}"

        results = []
        
        # 2. 兼容处理：如果用户搜 "test"，自动变成 "*test*"；如果搜 "*.txt"，则直接匹配
        # 注意：虽然找的是文件夹，但有些文件夹命名习惯带点号，所以通配符逻辑保持不变
        pattern = keyword if "*" in keyword or "?" in keyword else f"*{keyword}*"

        # 3. 使用 rglob 进行递归搜索
        for dir_path in target_dir.rglob(pattern):
            # 【核心修改点】：只匹配文件夹
            if dir_path.is_dir():
                # 转换为相对路径，让模型更容易看，同时也隐藏了绝对路径
                try:
                    rel_path = dir_path.relative_to(target_dir)
                    results.append(f"[文件夹] {rel_path}")
                except ValueError:
                    results.append(f"[文件夹] {dir_path}")
                
                # 安全限制：防止搜出几万个文件夹把大模型的 Token 撑爆
                if len(results) >= max_results:
                    results.append("...(已达到最大返回数量限制，未显示全部结果)")
                    break
        
        # 4. 返回结果
        if not results:
            return f"在 {directory} 下未找到包含 '{keyword}' 的文件夹。"
        
        return f"找到以下文件夹 (相对于 {directory}):\n" + "\n".join(results)

    except PermissionError:
        return f"错误：没有权限访问目录 -> {directory}"
    except Exception as e:
        error_text = show_error_msg(func_name=func_name, error_msg=e)
        return f"查找文件夹失败，原因：{error_text}"