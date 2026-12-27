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
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

REPO = "TbxoxdT/MyAgent"
APP_VERSION = "1.1.4"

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


def _log_line(text):
    """更新过程的日志(先写一份到 %TEMP%, 重启脚本会接着往里写)"""
    try:
        log = Path(tempfile.gettempdir()) / "myagent_update_log.txt"
        with open(log, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S") + " [python] " + str(text) + "\n")
    except Exception:
        pass


def _apply_windows(old_dir, new_dir, cleanup_dir):
    """写一个隐藏的 PowerShell 脚本:

    等旧进程退出 -> 把旧版里的用户数据拷到新版文件夹 -> 删掉旧版文件夹 -> 启动新版

    新版本文件夹和旧版在同一级, 名字是 MyAgent-<版本号>(apply_update 里已经建好、
    新程序也拷进去了)。每一步都写日志(旧目录/新目录的 update_log.txt + %TEMP%)。
    """
    pid = os.getpid()
    temp_log = Path(tempfile.gettempdir()) / "myagent_update_log.txt"
    old_log = Path(old_dir) / "update_log.txt"
    new_log = Path(new_dir) / "update_log.txt"

    def quote(path):
        return "'" + str(path).replace("'", "''") + "'"

    logs = ", ".join([quote(str(old_log)), quote(str(new_log)), quote(str(temp_log))])
    script = "\n".join([
        "$ErrorActionPreference = 'Continue'",
        "$logFiles = @(" + logs + ")",
        "function Log([string]$m) {",
        "    $line = (Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + ' ' + $m",
        "    foreach ($f in $logFiles) { try { Add-Content -LiteralPath $f -Value $line -Encoding UTF8 } catch {} }",
        "}",
        "Log 'update helper started, waiting for pid %d'" % pid,
        "while (Get-Process -Id %d -ErrorAction SilentlyContinue) { Start-Sleep -Milliseconds 400 }" % pid,
        "Start-Sleep -Milliseconds 800",
        "Log 'old process exited, copying user data to new folder'",
        "$old = " + quote(str(old_dir)),
        "$new = " + quote(str(new_dir)),
        "$dataCopyFailed = $false",
        "try {",
        "    foreach ($item in (Get-ChildItem -LiteralPath $old -Force)) {",
        "        if ($item.Name -eq '_internal' -or $item.Name -eq 'MyAgent.exe') { continue }",
        "        try {",
        "            Copy-Item -LiteralPath $item.FullName -Destination $new -Recurse -Force -ErrorAction Stop",
        "        } catch {",
        "            $dataCopyFailed = $true",
        "            Log ('copy item failed: ' + $item.Name + ' : ' + $_.Exception.Message)",
        "        }",
        "    }",
        "    Log 'user data copied'",
        "} catch {",
        "    $dataCopyFailed = $true",
        "    Log ('user data copy failed: ' + $_.Exception.Message)",
        "}",
        "if ($dataCopyFailed) {",
        "    Log 'DATA COPY HAD FAILURES -> keep old folder as backup'",
        "} else {",
        "    for ($i = 1; $i -le 8; $i++) {",
        "        try {",
        "            Remove-Item -LiteralPath $old -Recurse -Force -ErrorAction Stop",
        "            Log ('old folder removed (try ' + $i + ')')",
        "            break",
        "        } catch {",
        "            Log ('remove old failed (try ' + $i + '): ' + $_.Exception.Message)",
        "            Start-Sleep -Milliseconds 900",
        "        }",
        "    }",
        "}",
        "Log 'starting new app'",
        "try {",
        "    Start-Process -FilePath " + quote(str(Path(new_dir) / "MyAgent.exe")) + " -WorkingDirectory " + quote(str(new_dir)) + " -WindowStyle Normal",
        "    Log 'start command sent'",
        "} catch {",
        "    Log ('start failed: ' + $_.Exception.Message)",
        "}",
        "Start-Sleep -Seconds 3",
        "try { Remove-Item -LiteralPath " + quote(str(cleanup_dir)) + " -Recurse -Force -ErrorAction SilentlyContinue } catch {}",
        "Log 'helper done'",
    ])
    encoded = base64.b64encode(script.encode("utf-16le")).decode("ascii")
    creation_flags = 0
    if hasattr(subprocess, "CREATE_NO_WINDOW"):
        creation_flags |= subprocess.CREATE_NO_WINDOW
    if hasattr(subprocess, "CREATE_NEW_PROCESS_GROUP"):
        creation_flags |= subprocess.CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(
        ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-EncodedCommand", encoded],
        creationflags=creation_flags,
        cwd=str(Path(old_dir).parent),      # 不能是旧目录, 不然删旧目录会失败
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

        # 新版本不和旧版混在一起: 在旧版的上一级建一个同级文件夹, 名字用新版本号
        # (例如 MyAgent-1.1.3), 新程序整份拷进去; 旧版里的用户数据由重启脚本拷过来。
        app_dir = Path(sys.executable).resolve().parent
        parent = app_dir.parent
        version = str(tag or "").strip().lstrip("vV") or "new"
        target_name = "MyAgent-" + version
        target_dir = parent / target_name
        if target_dir == app_dir:
            target_dir = parent / (target_name + "-new")
        if target_dir.exists():
            shutil.rmtree(target_dir, ignore_errors=True)
        if target_dir.exists():
            target_dir = parent / (target_name + "_" + str(int(time.time())))
        target_dir.mkdir(parents=True, exist_ok=True)
        _log_line("新版本文件夹: " + str(target_dir))
        for item in program_dir.iterdir():
            target = target_dir / item.name
            if item.is_dir():
                shutil.copytree(item, target, dirs_exist_ok=True)
            else:
                shutil.copy2(item, target)
        _log_line("新程序已放好, 等旧进程退出后拷数据、删旧版、启动新版")

        say("正在准备重启…")
        _apply_windows(app_dir, target_dir, temp_dir)
        return {"ok": True, "needs_restart": True,
                "message": "更新完成，正在重启程序…（新版本在 %s 文件夹）" % target_dir.name}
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
