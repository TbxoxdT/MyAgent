# ===== 路径工具 =====
# 这个文件只干一件事: 告诉别的文件"程序在哪", 这样不用每个文件都自己算
#   Path(__file__).resolve().parent.parent
# 算错了就 import 不到东西, 是很容易出错的地方, 统一放这里算一次。

import sys
from pathlib import Path


def get_app_dir():
    """返回"程序根目录"(也就是 my_agent 这个文件夹)

    两种情况:
      1. 直接跑源码: 根目录 = 本文件的上两级 (function/get_path.py -> my_agent)
      2. 打包成 exe 之后: __file__ 会指到临时解压目录, 不能再用它算,
         这时 sys.executable 才是"真正的 exe 在哪", 从它身上取所在文件夹。
    """
    if getattr(sys, "frozen", False):          # PyInstaller 打包后, 这个值是 True
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_running_path():
    """返回"正在运行的那个程序"的路径

    直接跑源码时, 它是 python 后面跟的那个 .py 文件; 打包后就是 exe 本身。
    注意: 用 python -c "..." 这种方式跑的时候, 这个值是 "-c", 不是正常路径。
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve()
    return Path(sys.argv[0]).resolve()


def get_data_path(file_name):
    """把"根目录 + 文件名"拼成完整路径, 比如 get_data_path("setting.json")

    等于 get_app_dir() / "setting.json", 写这个只是为了少写几遍。
    """
    return get_app_dir() / file_name
