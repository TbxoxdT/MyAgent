# ===== 开机视频 =====
# 自检完成后调用: 在后台线程里全屏播放开机视频
#   - 窗口强制最上层(Topmost), 盖在正在启动的界面上, 下层界面照常加载
#   - 只认 ESC: 按 ESC 立刻退出; 其它按键全部忽略, 没有进度条/暂停/快进/倒放
#   - 视频播完自动关闭
#   - 播放放在独立线程 + 独立 PowerShell 进程里, 不会阻塞程序后面的启动
#   - 用 Windows 自带的 WPF MediaElement 播, 不用装额外的第三方库

import base64
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from function.get_path import get_app_dir

BOOT_VIDEO_NAME = "boot_video.mp4"

# 开机视频的"窗口已经出来了"状态: 浏览器要等它出来之后再打开, 保证视频先出现
_video_lock = threading.Lock()
_video_state = {"requested": False, "ready": threading.Event()}


def get_boot_video_path():
    """开机视频在哪: 源码运行 = my_agent/resources, 打包后 = 解压目录/resources"""
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", get_app_dir())) / "resources"
    else:
        base = Path(__file__).resolve().parent.parent / "resources"
    return base / BOOT_VIDEO_NAME


def _build_script(video_path, ready_file):
    """拼出要交给 PowerShell 执行的脚本(WPF 全屏窗口)

    ready_file: 窗口真的显示出来之后, 脚本会往这个文件里写一下,
                外面的 Python 看到文件就知道"视频出来了"
    """
    quoted = "'" + str(video_path).replace("'", "''") + "'"
    ready_quoted = "'" + str(ready_file).replace("'", "''") + "'"
    return "\n".join([
        "Add-Type -AssemblyName PresentationFramework | Out-Null",
        "Add-Type -AssemblyName PresentationCore | Out-Null",
        "Add-Type -AssemblyName System.Windows.Forms | Out-Null",
        "Add-Type -MemberDefinition '[DllImport(\"user32.dll\")] public static extern bool RegisterHotKey(IntPtr hWnd, int id, uint fsModifiers, uint vk); [DllImport(\"user32.dll\")] public static extern bool UnregisterHotKey(IntPtr hWnd, int id);' -Name BootFocus -Namespace MyAgent | Out-Null",
        "$ErrorActionPreference = 'Stop'",
        "try {",
        "    $video = " + quoted,
        "    if (-not (Test-Path -LiteralPath $video)) { exit 0 }",
        "    $screen = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds",
        "    $window = New-Object System.Windows.Window",
        "    $window.WindowStyle = [System.Windows.WindowStyle]::None",
        "    $window.ResizeMode = [System.Windows.ResizeMode]::NoResize",
        "    $window.Topmost = $true",
        "    $window.ShowInTaskbar = $false",
        "    $window.Left = $screen.Left",
        "    $window.Top = $screen.Top",
        "    $window.Width = $screen.Width",
        "    $window.Height = $screen.Height",
        "    $window.Background = [System.Windows.Media.Brushes]::Black",
        "    $media = New-Object System.Windows.Controls.MediaElement",
        "    $media.LoadedBehavior = [System.Windows.Controls.MediaState]::Manual",
        "    $media.UnloadedBehavior = [System.Windows.Controls.MediaState]::Manual",
        "    $media.Stretch = [System.Windows.Media.Stretch]::Uniform",
        "    $media.Volume = 1",
        "    $media.Source = New-Object System.Uri($video)",
        "    $window.Content = $media",
        "    $script:bootWindow = $window",
        "    $script:bootMedia = $media",
        "    # 播放期间一直保证视频在最上层: 后面打开浏览器/控制台等界面, 它们只能待在视频的下一层",
        "    $script:bootTimer = New-Object System.Windows.Threading.DispatcherTimer",
        "    $script:bootTimer.Interval = [TimeSpan]::FromMilliseconds(300)",
        "    $script:bootTimer.Add_Tick({",
        "        if ($script:bootWindow -and $script:bootWindow.IsLoaded) {",
        "            $script:bootWindow.Topmost = $true",
        "        }",
        "    })",
        "    $window.Add_Loaded({",
        "        $script:bootWindow.Topmost = $true",
        "        $script:bootWindow.Activate() | Out-Null",
        "        $script:bootWindow.Focus() | Out-Null",
        "        $script:bootMedia.Play()",
        "        $script:bootTimer.Start()",
        "        # 全局热键监听 ESC: 就算焦点被浏览器/控制台抢走, 按 ESC 也能关掉视频",
        "        $script:hwnd = (New-Object System.Windows.Interop.WindowInteropHelper($script:bootWindow)).Handle",
        "        $script:source = [System.Windows.Interop.HwndSource]::FromHwnd($script:hwnd)",
        "        $script:source.AddHook({",
        "            param($h, $msg, $wParam, $lParam, [ref]$handled)",
        "            if ($msg -eq 0x0312) {",
        "                $script:bootWindow.Close()",
        "                $handled.Value = $true",
        "            }",
        "            return [IntPtr]::Zero",
        "        })",
        "        [void][MyAgent.BootFocus]::RegisterHotKey($script:hwnd, 88, 0, 0x1B)",
        "        # 告诉外面的程序: 视频窗口已经出来了",
        "        try { [System.IO.File]::WriteAllText(" + ready_quoted + ", 'ready') } catch {}",
        "    })",
        "    $media.Add_MediaEnded({ $script:bootWindow.Close() })",
        "    $media.Add_MediaFailed({ $script:bootWindow.Close() })",
        "    $window.Add_PreviewKeyDown({",
        "        param($sender, $e)",
        "        $e.Handled = $true",
        "        if ($e.Key -eq [System.Windows.Input.Key]::Escape) {",
        "            $script:bootWindow.Close()",
        "        }",
        "    })",
        "    $window.ShowDialog() | Out-Null",
        "} catch {",
        "    # 播放窗口没起来/出错: 也写一下 ready, 别让浏览器一直等着",
        "    try { [System.IO.File]::WriteAllText(" + ready_quoted + ", 'failed') } catch {}",
        "    exit 1",
        "}",
    ])


def _play(video_path, ready_file):
    """在新进程里开那个全屏置顶窗口(不动主进程的窗口和焦点)"""
    script = _build_script(video_path, ready_file)
    encoded = base64.b64encode(script.encode("utf-16le")).decode("ascii")
    creation_flags = 0
    if hasattr(subprocess, "CREATE_NO_WINDOW"):
        creation_flags |= subprocess.CREATE_NO_WINDOW
    if hasattr(subprocess, "CREATE_NEW_PROCESS_GROUP"):
        creation_flags |= subprocess.CREATE_NEW_PROCESS_GROUP
    try:
        subprocess.Popen(
            ["powershell", "-NoProfile", "-STA", "-WindowStyle", "Hidden", "-EncodedCommand", encoded],
            creationflags=creation_flags,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except Exception:
        try:
            Path(ready_file).write_text("failed", encoding="utf-8")
        except Exception:
            pass


def start_boot_video():
    """自检完成后调用: 视频在就开个后台线程去播(不阻塞主流程); 找不到视频就安静地跳过

    同时在后台盯一个 ready 文件: 视频窗口真出来了才触发就绪事件,
    界面那边用 wait_until_ready() 等它, 这样启动顺序就是 视频 → 主界面。
    """
    path = get_boot_video_path()
    if not path.exists():
        return
    event = threading.Event()
    with _video_lock:
        _video_state["requested"] = True
        _video_state["ready"] = event
    ready_file = Path(tempfile.gettempdir()) / ("myagent_boot_%d.ready" % os.getpid())
    try:
        ready_file.unlink()
    except Exception:
        pass
    threading.Thread(target=_play, args=(str(path), str(ready_file)), daemon=True).start()

    def waiter():
        deadline = time.time() + 6.0
        while time.time() < deadline:
            if ready_file.exists():
                break
            time.sleep(0.05)
        try:
            ready_file.unlink()
        except Exception:
            pass
        event.set()

    threading.Thread(target=waiter, daemon=True).start()


def wait_until_ready(timeout=7.0):
    """等开机视频窗口出来(最多等 timeout 秒); 没装视频/没调 start_boot_video 就直接返回"""
    with _video_lock:
        if not _video_state["requested"]:
            return
        event = _video_state["ready"]
    event.wait(timeout)
