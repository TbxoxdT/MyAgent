from openai import OpenAI
import base64
import keyring
import json
import mimetypes
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent))

from function.show_error import show_error_msg
from function.get_path import get_data_path

SETTING_FILE_PATH = get_data_path("setting.json")

MAX_IMAGE_SIZE_MB = 20


def look_image(image_path: str, prompt: str = "请详细描述这张图片的内容。"):
    func_name = "look_image"
    try:
        image_file = Path(image_path)
        if not image_file.exists():
            return f"图片[{image_path}]不存在"
        if not image_file.is_file():
            return f"路径[{image_path}]不是文件"

        file_size_mb = image_file.stat().st_size / (1024 * 1024)
        if file_size_mb > MAX_IMAGE_SIZE_MB:
            return f"图片过大({file_size_mb:.1f}MB)，超过 {MAX_IMAGE_SIZE_MB}MB 限制，请先压缩或裁剪"

        with open(SETTING_FILE_PATH, "r", encoding="utf-8") as f:
            setting_data = json.load(f)

        # 优先读 vision_api；没有就退回 image_api；再没有就报错
        vision_cfg = setting_data.get("vision_api") or setting_data.get("image_api") or {}
        have_api = vision_cfg.get("have_vision_api")
        if have_api is None:
            have_api = vision_cfg.get("have_image_api", False)

        if not have_api:
            return "用户并未设置识图模型的 API"

        vision_api_key = keyring.get_password("image_agent", "image_api_key")
        if not vision_api_key:
            return "未找到识图模型的 API Key，请先在设置中保存"

        base_url = (
            vision_cfg.get("vision_api_key_base_url")
            or vision_cfg.get("image_api_key_base_url")
        )
        model = (
            vision_cfg.get("vision_api_model")
            or vision_cfg.get("image_api_model")
        )
        if not model:
            return "未配置识图模型名称"

        mime_type = mimetypes.guess_type(str(image_file))[0] or "image/png"
        with open(image_file, "rb") as f:
            image_b64 = base64.b64encode(f.read()).decode("utf-8")
        data_url = f"data:{mime_type};base64,{image_b64}"

        client = OpenAI(
            api_key=vision_api_key,
            base_url=base_url,
            timeout=120.0,
            max_retries=1
        )

        response = client.chat.completions.create(
            model=model,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": data_url}}
                    ]
                }
            ],
            temperature=0.2,
            max_tokens=1024
        )

        # 兼容 SDK 对象和部分网关返回的 dict
        content = None
        if isinstance(response, dict):
            choices = response.get("choices") or []
            if choices:
                content = choices[0].get("message", {}).get("content")
        else:
            choices = response.choices or []
            if choices:
                content = choices[0].message.content

        if not content:
            return "识图 API 未返回有效内容"

        return f"识图结果：\n{content}"

    except Exception as e:
        error_text = show_error_msg(func_name=func_name, error_msg=e)
        return f"请求识图 API 时出错,{error_text}"