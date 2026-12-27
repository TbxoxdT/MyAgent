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

# 数据文件: 左边是项目里的路径, 右边是打包后放的位置
# resources 里是"出厂模板", 首次运行会从这里复制到 exe 旁边
# The_UI/web 是网页版界面的 html/css/js, 启动时从 _MEIPASS 里读
datas = [("resources", "resources"), ("The_UI/web", "The_UI/web"), ("CHANGELOG.md", "resources"), ("skill", "skill")]
binaries = []
hiddenimports = []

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
    icon="logo_photo.ico",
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
