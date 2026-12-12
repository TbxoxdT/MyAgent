# -*- mode: python ; coding: utf-8 -*-
# ===== MyAgent 打包配置 =====
# 用法(在项目根目录):
#     .venv\Scripts\python.exe -m PyInstaller MyAgent.spec --noconfirm
#
# 产物: dist\MyAgent\MyAgent.exe  (连同同目录的 _internal 一起, 不能只拷 exe)
#
# 说明:
#   - 用 onedir(不是 onefile): 配置文件和记忆就放在 exe 旁边, 更新/调试都方便, 启动也快
#   - console=True: 第一版保留控制台窗口, 报错能看见; 跑稳了再改成 False

from PyInstaller.utils.hooks import collect_all, collect_data_files

# 数据文件: 左边是项目里的路径, 右边是打包后放的位置
# resources 里是"出厂模板", 首次运行会从这里复制到 exe 旁边
datas = [("resources", "resources")]
binaries = []
hiddenimports = []

# 有些包在 import 的时候要读自己目录下的数据文件(比如 safehttpx 读 version.txt),
# PyInstaller 只收 .py 不收这些, 得手动收, 否则一启动就 FileNotFoundError
for package in ("safehttpx", "groovy"):
    datas += collect_data_files(package)

# gradio 有一大堆前端资源(templates / 主题 / js), 靠静态分析收不全, 必须整包收
for package in ("gradio", "gradio_client"):
    pkg_datas, pkg_binaries, pkg_hidden = collect_all(package)
    datas += pkg_datas
    binaries += pkg_binaries
    hiddenimports += pkg_hidden

# keyring 的 Windows 后端是运行时动态导入的, 静态分析看不到
hiddenimports += [
    "keyring.backends.Windows",
    "keyring.backends.null",
]

a = Analysis(
    ["main.py"],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest", "matplotlib"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="MyAgent",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="MyAgent",
)
