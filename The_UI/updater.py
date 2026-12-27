# ===== 自更新 =====
# 启动时去 GitHub 查最新的 tag, 有新版本就让页面顶栏的"更新"按钮变蓝;
# 点一下更新:
#   打包版(exe): 下载这个 tag 对应的 Release zip -> 解压 -> 起一个后台 PowerShell,
#               等本程序退出后把 MyAgent.exe 和 _internal 覆盖掉, 再重新启动
#               (setting.json / memory / workspaces.json / background 这些用户数据不在 zip 里, 不会被碰)
#   源码版: 直接 git fetch --tags + git pull --ff-only
#
# 发新版本的时候记得把 APP_VERSION 改掉, 并打上对应的 tag / Release

import base64
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

REPO = "TbxoxdT/MyAgent"
APP_VERSION = "1.1.2"

API_URL = "https://api.github.com/repos/" + REPO
TAGS_URL = API_URL + "/tags"
RELEASES_URL = API_URL + "/releases"
RELEASE_TAG_URL = RELEASES_URL + "/tags/"
HEADERS = {"User-Agent": "MyAgent-Updater", "Accept": "application/vnd.github+json"}


def parse_version(text):
    """v1.2.3 / 1.2.3 -> (1, 2, 3); 解析不了返回 None"""
    match = re.search(r"(\d+)\.(\d+)\.(\d+)", str(text or ""))
    if not match:
        return None
    return tuple(int(part) for part in match.groups())


def _get_json(url, timeout=15):
    request = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def check_update():
    """查 GitHub 上最新的 tag, 和本地版本比较

    返回 {'current': '1.1.0', 'latest': 'v1.2.0', 'available': True, 'error': ''}
    """
    result = {"current": APP_VERSION, "latest": "", "available": False, "error": ""}
    try:
        data = _get_json(TAGS_URL)
        tags = []
        for item in data or []:
            name = (item or {}).get("name") or ""
            version = parse_version(name)
            if version:
                tags.append((version, name))
        if not tags:
            result["error"] = "GitHub 上没有找到版本 tag"
            return result
        tags.sort()
        latest_version, latest_name = tags[-1]
        result["latest"] = latest_name
        local_version = parse_version(APP_VERSION) or (0, 0, 0)
        result["available"] = latest_version > local_version
        return result
    except Exception as e:
        result["error"] = "检查更新失败: " + str(e)
        return result


def find_release_zip(tag):
    """找这个 tag 的发布包里能用的 zip 下载地址; 没有返回 None"""
    try:
        data = _get_json(RELEASE_TAG_URL + tag)
    except Exception:
        return None
    assets = data.get("assets") or []
    candidates = [a for a in assets if (a.get("name") or "").lower().endswith(".zip")]
    for asset in candidates:
        if "windows" in (asset.get("name") or "").lower():
            return asset.get("browser_download_url"), asset.get("name")
    if candidates:
        return candidates[0].get("browser_download_url"), candidates[0].get("name")
    return None


def _download(url, target, on_percent=None):
    request = urllib.request.Request(url, headers={"User-Agent": "MyAgent-Updater"})
    with urllib.request.urlopen(request, timeout=120) as response, open(target, "wb") as f:
        total = 0
        try:
            total = int(response.headers.get("Content-Length") or 0)
        except Exception:
            total = 0
        done = 0
        while True:
            chunk = response.read(256 * 1024)
            if not chunk:
                break
            f.write(chunk)
            done += len(chunk)
            if on_percent and total:
                try:
                    on_percent(int(done * 100 / total))
                except Exception:
                    pass


def _extract_program_dir(zip_path, extract_dir):
    """解压 zip, 找到里面含 MyAgent.exe 的目录"""
    with zipfile.ZipFile(zip_path) as archive:
        for member in archive.namelist():
            name = member.replace("\\", "/")
            if name.startswith("/") or ".." in name.split("/"):
                continue
        archive.extractall(extract_dir)
    for candidate in Path(extract_dir).rglob("MyAgent.exe"):
        return candidate.parent
    return None


def _apply_windows(program_dir, cleanup_dir):
    """写一个隐藏的 PowerShell 脚本: 等当前进程退出 -> 覆盖程序文件 -> 重新启动"""
    app_dir = Path(sys.executable).resolve().parent
    pid = os.getpid()

    def quote(path):
        return "'" + str(path).replace("'", "''") + "'"

    script = (
        "while (Get-Process -Id %d -ErrorAction SilentlyContinue) { Start-Sleep -Milliseconds 400 }\n"
        "Start-Sleep -Milliseconds 600\n"
        "Copy-Item -Path %s -Destination %s -Recurse -Force -ErrorAction Stop\n"
        "Start-Process -FilePath %s -WorkingDirectory %s\n"
        "Start-Sleep -Seconds 3\n"
        "Remove-Item -LiteralPath %s -Recurse -Force -ErrorAction SilentlyContinue\n"
    ) % (
        pid,
        quote(str(program_dir / "*")),
        quote(str(app_dir)),
        quote(str(app_dir / "MyAgent.exe")),
        quote(str(app_dir)),
        quote(str(cleanup_dir)),
    )
    encoded = base64.b64encode(script.encode("utf-16le")).decode("ascii")
    creation_flags = 0
    if hasattr(subprocess, "CREATE_NO_WINDOW"):
        creation_flags |= subprocess.CREATE_NO_WINDOW
    if hasattr(subprocess, "CREATE_NEW_PROCESS_GROUP"):
        creation_flags |= subprocess.CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(
        ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-EncodedCommand", encoded],
        creationflags=creation_flags,
        cwd=str(app_dir),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
    )


def _git_pull():
    """源码运行: 直接 git pull (本地有改动时会失败, 把原因带回去)"""
    app_dir = Path(__file__).resolve().parent.parent
    if not (app_dir / ".git").exists():
        return {"ok": False, "error": "源码运行但没有 .git 目录, 请手动更新"}
    commands = [
        ["git", "-C", str(app_dir), "fetch", "--tags", "origin"],
        ["git", "-C", str(app_dir), "pull", "--ff-only"],
    ]
    for command in commands:
        result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if result.returncode != 0:
            message = (result.stderr or result.stdout or "").strip()
            return {"ok": False, "error": "git 更新失败: " + message[-400:]}
    return {"ok": True, "needs_restart": False, "message": "代码已更新，请重启程序"}


def apply_update(tag, on_message=None, on_percent=None):
    """下载并准备应用更新

    成功:
      打包版 -> {'ok': True, 'needs_restart': True, 'message': ...} (调用方随后退出本进程)
      源码版 -> {'ok': True, 'needs_restart': False, 'message': '请重启程序'}
    失败: {'ok': False, 'error': ...}
    """
    def say(message):
        if on_message:
            try:
                on_message(message)
            except Exception:
                pass

    try:
        if not getattr(sys, "frozen", False):
            return _git_pull()

        say("正在查找更新包…")
        found = find_release_zip(tag)
        if not found:
            return {"ok": False, "error": "这个 tag 没有可下载的发布包（Release zip）"}
        url, name = found

        temp_dir = Path(tempfile.mkdtemp(prefix="myagent_update_"))
        zip_path = temp_dir / (name or "update.zip")
        say("正在下载 " + (name or "更新包") + " …")
        _download(url, zip_path, on_percent)

        say("正在解压…")
        extract_dir = temp_dir / "extract"
        extract_dir.mkdir(parents=True, exist_ok=True)
        program_dir = _extract_program_dir(zip_path, extract_dir)
        if program_dir is None:
            return {"ok": False, "error": "更新包里没有找到 MyAgent.exe"}

        say("正在准备重启…")
        _apply_windows(program_dir, temp_dir)
        return {"ok": True, "needs_restart": True, "message": "更新完成，正在重启程序…"}
    except Exception as e:
        return {"ok": False, "error": "更新失败: " + str(e)}


def ensure_setting_keys(setting_file_path):
    """把新版设置模板里有、用户 setting.json 里没有的键补上(用户已有的内容不动)

    更新之后 setting.json 多了新字段时, 这样就不用让用户重新设置一遍。
    返回补上的键名列表。
    """
    added = []
    try:
        if getattr(sys, "frozen", False):
            base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent)) / "resources"
        else:
            base = Path(__file__).resolve().parent.parent / "resources"
        template_file = base / "setting.json"
        if not template_file.exists():
            return added
        with open(template_file, "r", encoding="utf-8") as f:
            template = json.load(f)
        with open(setting_file_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict) or not isinstance(template, dict):
            return added
        for key, value in template.items():
            if key not in data:
                data[key] = value
                added.append(key)
        if added:
            with open(setting_file_path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=4)
    except Exception:
        pass
    return added
