import tkinter
from tkinter import messagebox

import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent.parent))

def show_text(text):
    window = tkinter.Toplevel()
    window.title("提示")
    WIDTH, HEIGHT = 400, 310
    screen_width = window.winfo_screenwidth()
    screen_height = window.winfo_screenheight()
    x = (screen_width - WIDTH) // 2
    y = (screen_height - HEIGHT) // 2
    window.geometry(f"{WIDTH}x{HEIGHT}+{x}+{y}")
    window.resizable(False, False)

    label = tkinter.Label(
        window,
        text=text,
        font=("Microsoft YaHei", 10),
        wraplength=WIDTH-45, 
        justify="left",
        anchor="nw",
    )
    label.pack(padx=20, pady=(25, 10), expand=True, fill="both")

    tkinter.Button(window, text="确定", width=8, command=window.destroy).pack(pady=(0, 15))
    window.wait_window()      # 停在这里等用户点"确定", 不然窗口一闪就没了
    return window


# 只有直接运行本文件时才建主窗口并停住。
# 被别的文件 import 的时候不能这么写, 不然一 import 就卡死在这行。
if __name__ == "__main__":
    root = tkinter.Tk()
    root.withdraw()

    try:
        root.mainloop()
    except Exception as e:
        messagebox.showerror("弹窗出错", f"弹窗也报错了, 原因: {e}")