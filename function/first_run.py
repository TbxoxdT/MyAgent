# ===== 首次运行初始化 =====
# 打包成 exe 之后, 用户那边只有 exe, 没有这些数据文件(它们不是代码, 要单独带过去).
# 这个模块负责: 缺哪个, 就从 resources/ 里的"出厂模板"复制哪个.
#
# 一条铁律: 只补"不存在"或者"是空文件"的, 绝不覆盖已经有内容的文件,
#           免得把用户辛苦设置的配置和攒下来的记忆冲掉.

import shutil
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent))

from function.get_path import get_app_dir, get_data_path

# 运行时需要的文件 -> 对应的出厂模板(resources/ 里的哪个文件)
DEFAULT_FILES = {
    "setting.json": "setting.json",
    "total_system_prompt.json": "total_system_prompt.json",
    "tool_calling.json": "tool_calling.json",
    "memory/main_memory.json": "main_memory.json",
    # 图标也给程序目录复制一份(做快捷方式 / 自己换图标时可以拿这个用)
    "logo_photo.ico": "logo_photo.ico",
    "logo_photo.jpg": "logo_photo.jpg",
}


def get_resource_dir():
    """出厂模板放在 resources/ 里

    源码运行时: 项目根目录 / resources
    打包成 exe 后: PyInstaller 会把 datas 解压到 sys._MEIPASS, 从那里取
    """
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", get_app_dir())) / "resources"
    return get_app_dir() / "resources"


def ensure_data_files(func_name):
    """把缺失的数据文件补齐, 返回"这次补了哪些"的列表(什么都没补就是空列表)"""
    func_name = "ensure_data_files"
    fixed_files = []
    try:
        resource_dir = get_resource_dir()

        for relative_name, template_name in DEFAULT_FILES.items():
            target = get_data_path(relative_name)

            # 已经有内容 -> 一个字都不动
            if target.exists() and target.stat().st_size > 0:
                continue

            template = resource_dir / template_name
            if not template.exists():
                # 连模板都没有(打包时漏了 resources), 只能跳过, 交给后面的自检去报
                continue

            # memory 这种子目录, 先确保目录存在
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(template, target)
            fixed_files.append(relative_name)

    except Exception:
        # 初始化失败不该让程序起不来
        return fixed_files

    return fixed_files
