import json
import sys
import time
from pathlib import Path

from PIL import ImageGrab

sys.path.append(str(Path(__file__).resolve().parent.parent))

from function.show_error import show_error_msg
from function.get_path import get_data_path

SETTING_FILE_PATH = get_data_path("setting.json")


def take_screenshot(
    save_file_path: str = "",
    left: int = 0,
    top: int = 0,
    width: int = 0,
    height: int = 0,
    all_screens: bool = True
):
    """
    截取屏幕并保存为图片。
    - width/height 为 0：截全屏
    - width/height 大于 0：截 (left, top, left+width, top+height) 区域
    """
    func_name = "take_screenshot"
    try:
        # 1. 决定保存路径
        if not save_file_path:
            default_dir = ""
            if SETTING_FILE_PATH.exists():
                with open(SETTING_FILE_PATH, "r", encoding="utf-8") as f:
                    setting_data = json.load(f)
                    default_dir = setting_data.get("location", "")

            if default_dir and Path(default_dir).exists():
                base = Path(default_dir)
            else:
                base = Path(__file__).resolve().parent.parent / "memory"

            save_file_path = str(
                base / f"screenshot_{time.strftime('%Y%m%d_%H%M%S')}.png"
            )

        save_path = Path(save_file_path)
        save_path.parent.mkdir(parents=True, exist_ok=True)

        # 2. 判断是否截指定区域
        bbox = None
        if width > 0 and height > 0:
            bbox = (left, top, left + width, top + height)

        # 3. 截图并保存
        try:
            img = ImageGrab.grab(bbox=bbox, all_screens=all_screens)
        except TypeError:
            # 旧版 Pillow 不支持 all_screens
            img = ImageGrab.grab(bbox=bbox)

        img.save(save_path)

        w, h = img.size
        region_text = f"区域 {bbox}" if bbox else "全屏"
        return (
            f"截图成功，保存路径[{save_path}]，"
            f"图片尺寸 {w}x{h}，范围：{region_text}。"
            f"如需查看内容，请继续调用 look_image 工具。"
        )

    except Exception as e:
        error_text = show_error_msg(func_name=func_name, error_msg=e)
        return f"截图失败,{error_text}"