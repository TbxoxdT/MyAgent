# ===== read_skill: 读取 skill(技能说明书) =====
# skill 就是"做某类事的固定做法/规范", 每个 skill 是 skill/ 文件夹里的一个 .md 文件。
#   - 不传名字: 列出所有 skill(名字 + 简介)
#   - 传名字:   返回那篇 skill 的全文
# 找 skill 的位置(按顺序):
#   1. 程序目录/skill/      (用户自己放的 / 改的, 优先)
#   2. 打包进去的 skill/    (_MEIPASS/skill, 或源码运行时的 项目/skill)

import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent))

from function.get_path import get_app_dir


def _skill_dirs():
    """skill 文件夹可能在的地方(靠前的优先)"""
    dirs = [get_app_dir() / "skill"]
    if getattr(sys, "frozen", False):
        dirs.append(Path(getattr(sys, "_MEIPASS", get_app_dir())) / "skill")
    else:
        dirs.append(Path(__file__).resolve().parent.parent / "skill")
    return dirs


def _all_skill_files():
    """{skill名: 文件路径}, 同名的话前面的(程序目录里的)优先"""
    found = {}
    for folder in _skill_dirs():
        try:
            if not folder.exists():
                continue
            for path in sorted(folder.glob("*.md")):
                if path.stem not in found:
                    found[path.stem] = path
        except Exception:
            continue
    return found


def _normalize_name(skill_name):
    """把 [skill-xxx] / skill-xxx / xxx.md 都认成 xxx"""
    name = str(skill_name or "").strip()
    name = name.replace("\\", "/").split("/")[-1]
    if name.lower().endswith(".md"):
        name = name[:-3]
    if name.startswith("[skill-") and name.endswith("]"):
        name = name[len("[skill-"):-1]
    if name.lower().startswith("skill-"):
        name = name[len("skill-"):]
    return name.strip()


def _first_line(path):
    """skill 的第一句简介: 找 '简介' 那一行, 没有就用第一行正文"""
    try:
        text = path.read_text(encoding="utf-8")
    except Exception:
        return ""
    fallback = ""
    for line in text.splitlines():
        line = line.strip().lstrip("#>").strip()
        if not line:
            continue
        if line.startswith("简介"):
            return line.split("：", 1)[-1].split(":", 1)[-1].strip()
        if not fallback:
            fallback = line
    return fallback[:80]


def read_skill(skill_name=""):
    """读取 skill: 不传名字就列出所有 skill, 传名字就返回那篇全文"""
    try:
        files = _all_skill_files()
        if not files:
            return "还没有 skill"
        name = _normalize_name(skill_name)
        if not name:
            lines = ["可用的 skill(用 [read_skill] 带上名字读全文):"]
            for key in sorted(files):
                lines.append("- %s: %s" % (key, _first_line(files[key])))
            return "\n".join(lines)
        path = files.get(name)
        if path is None:
            # 大小写不敏感再找一次
            for key, value in files.items():
                if key.lower() == name.lower():
                    path = value
                    break
        if path is None:
            return "没找到 skill: %s。可用的有: %s" % (name, ", ".join(sorted(files)))
        return path.read_text(encoding="utf-8")
    except Exception as e:
        return "读 skill 出错了: " + str(e)
