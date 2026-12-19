from openai import OpenAI
import base64
import keyring
import json
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent))

from function.show_error import show_error_msg
from function.get_path import get_data_path

SETTING_FILE_PATH = get_data_path("setting.json")

def creat_image(save_file_path, prompt, size="1024x1024"):
    func_name = "creat_image"
    try:
        with open(SETTING_FILE_PATH, "r", encoding="utf-8") as f:
            setting_data = json.load(f)

        image_cfg = setting_data.get("image_api", {})
        have_image_api = image_cfg.get("have_image_api", False)
        #判断用户是否设置过识图api
        if not have_image_api:
            return "用户并未设置画图模型的 API"
        #获取api key
        image_api_key = keyring.get_password("image_agent", "image_api_key")
        if not image_api_key:
            return "未找到画图模型的 API Key,请先在设置中保存"
        #获取base_url和model
        base_url = image_cfg.get("image_api_key_base_url")
        model = image_cfg.get("image_api_model") or "agnes-image-2.5-flash"
        #发送请求
        client = OpenAI(
            api_key=image_api_key,
            base_url=base_url,
            timeout=120.0,
            max_retries=1 
        )
        response = client.images.generate(
            model=model,
            prompt=prompt,
            size=size,
            response_format="b64_json",
        )

        # 兼容 SDK 对象和部分网关返回的 dict
        b64_str = None
        if isinstance(response, dict):
            data_list = response.get("data") or []
            if data_list:
                b64_str = data_list[0].get("b64_json")
        else:
            data_list = response.data or []
            if data_list:
                b64_str = data_list[0].b64_json

        if not b64_str or not isinstance(b64_str, str):
            return "画图 API 未返回有效的 b64_json 图片数据"

        image_bytes = base64.b64decode(b64_str)

        save_path = Path(save_file_path)
        save_path.parent.mkdir(parents=True, exist_ok=True)
        with open(save_path, "wb") as f:
            f.write(image_bytes)

        return f"图片生成完毕, 保存路径[{save_file_path}]"

    except Exception as e:
        error_text = show_error_msg(func_name=func_name, error_msg=e)
        return f"请求画图 API 时出错,{error_text}"