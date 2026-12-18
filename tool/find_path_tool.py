import json
import os
import sys
import time
from fnmatch import fnmatch
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent))

from function.show_error import show_error_msg

try:
    from function.get_path import get_data_path
    SETTING_FILE = get_data_path("setting.json")
except Exception:
    SETTING_FILE = Path(__file__).resolve().parent.parent / "setting.json"


BASE_SKIP_DIRS = {"__pycache__"}
FULL_SCAN_SKIP_DIRS = {
    "windows",
    "program files",
    "program files (x86)",
    "$recycle.bin",
    "system volume information",
    "programdata",
    "recovery",
    "perflogs",
    "msocache",
    "config.msi",
    "node_modules",
}


def get_drives():
    """获取所有逻辑盘符，返回 ['C:\\', 'D:\\', ...]"""
    drives = []
    if os.name == "nt":
        try:
            import ctypes
            bitmask = ctypes.windll.kernel32.GetLogicalDrives()
            for i in range(26):
                if bitmask & (1 << i):
                    drives.append(f"{chr(65 + i)}:\\")
        except Exception:
            for letter in "CDEFGHIJKLMNOPQRSTUVWXYZ":
                drive = f"{letter}:\\"
                if os.path.exists(drive):
                    drives.append(drive)
    else:
        drives.append("/")
    return drives


def _format_result(hits, keyword, max_results, timed_out=False):
    if not hits:
        if timed_out:
            return f"未找到包含 '{keyword}' 的路径（已达到时间限制，部分目录未扫描完）。"
        return f"未找到包含 '{keyword}' 的路径。"

    msg = f"找到以下匹配路径 (共 {len(hits)} 条):\n" + "\n".join(hits)
    if len(hits) >= max_results:
        msg += "\n...(已达到最大返回数量限制，未显示全部结果)"
    if timed_out:
        msg += "\n...(已达到时间限制，仅返回已扫描到的部分结果)"
    return msg


def find_path(directory: str = "", keyword: str = "", max_results: int = 20):
    """
    在全盘或指定目录中搜索文件/文件夹。
    directory:
      - 传具体目录：只搜索该目录
      - 传空字符串：优先搜索 setting.json 中的 location，否则用户主目录
      - 传 "all"：搜索所有盘符（会跳过系统目录防止卡死）
    """
    func_name = "find_path"
    try:
        keyword = (keyword or "").strip()
        if not keyword:
            return "错误：keyword 不能为空，请提供要查找的文件名或关键字。"

        try:
            max_results = int(max_results)
            if max_results <= 0:
                max_results = 20
        except Exception:
            max_results = 20
        max_results = min(max_results, 100)

        directory_str = (directory or "").strip()
        full_scan = False

        if directory_str.lower() == "all":
            search_roots = get_drives()
            full_scan = True
        elif directory_str:
            root_dir = Path(directory_str).expanduser()
            if not root_dir.exists():
                return f"错误：目录不存在 -> {directory_str}"
            if not root_dir.is_dir():
                return f"错误：提供的是文件而不是目录 -> {directory_str}"
            search_roots = [str(root_dir)]
            if len(root_dir.parts) <= 1 and os.name == "nt":
                full_scan = True
        else:
            # 不传目录时，优先使用 setting.json 中的 location
            default_root = ""
            if SETTING_FILE.exists():
                try:
                    with open(SETTING_FILE, "r", encoding="utf-8") as f:
                        setting_data = json.load(f)
                        default_root = setting_data.get("location") or ""
                except Exception:
                    pass

            if default_root and Path(default_root).exists() and Path(default_root).is_dir():
                search_roots = [default_root]
            else:
                search_roots = [str(Path.home())]

        kw_lower = keyword.lower()
        has_wildcard = ("*" in keyword or "?" in keyword)
        is_path_keyword = ("\\" in keyword or "/" in keyword)

        def match_name(name, full_path):
            if has_wildcard:
                return fnmatch(name.lower(), kw_lower)
            if is_path_keyword:
                return kw_lower in full_path.lower()
            return kw_lower in name.lower()

        hits = []
        start_time = time.monotonic()
        TIME_LIMIT = 12  # 最多扫12秒，避免 API 工具调用超时

        skip_set = FULL_SCAN_SKIP_DIRS if full_scan else set()

        for root in search_roots:
            if time.monotonic() - start_time > TIME_LIMIT:
                return _format_result(hits, keyword, max_results, timed_out=True)

            for current_dir, dirs, files in os.walk(
                root,
                topdown=True,
                onerror=lambda e: None,
                followlinks=False
            ):
                if time.monotonic() - start_time > TIME_LIMIT:
                    return _format_result(hits, keyword, max_results, timed_out=True)

                # 过滤掉不需要遍历的目录
                filtered_dirs = []
                for d in dirs:
                    d_low = d.lower()
                    if d_low in BASE_SKIP_DIRS:
                        continue
                    if full_scan and d_low in skip_set:
                        continue
                    filtered_dirs.append(d)
                dirs[:] = filtered_dirs

                # 匹配文件夹
                for d in dirs:
                    full_path = os.path.join(current_dir, d)
                    if match_name(d, full_path):
                        hits.append(f"[文件夹] {full_path}")
                        if len(hits) >= max_results:
                            return _format_result(hits, keyword, max_results)

                # 匹配文件
                for fn in files:
                    full_path = os.path.join(current_dir, fn)
                    if match_name(fn, full_path):
                        hits.append(f"[文件] {full_path}")
                        if len(hits) >= max_results:
                            return _format_result(hits, keyword, max_results)

        return _format_result(hits, keyword, max_results)

    except Exception as e:
        error_text = show_error_msg(func_name=func_name, error_msg=e)
        return f"查找路径失败，{error_text}"