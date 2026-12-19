import keyring
import json

import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent.parent))

from function.show_error import show_error_msg
from function.popup_window import show_text

image_api_base_url = {
    "openai": "https://api.openai.com/v1",                      # gpt-4o / gpt-4o-mini / gpt-4.1
    "anthropic": "https://api.anthropic.com/v1",                # claude-3-5-sonnet / claude-3-7-sonnet / claude-sonnet-4
    "google_gemini": "https://generativelanguage.googleapis.com/v1beta/openai",  # gemini-2.0-flash / gemini-1.5-pro
    "mistral": "https://api.mistral.ai/v1",                     # pixtral-12b / pixtral-large
    "xai_grok": "https://api.x.ai/v1",                          # grok-2-vision / grok-4
    "groq": "https://api.groq.com/openai/v1",                   # llama-4-scout / llama-4-maverick（视觉）

    "moonshot_kimi": "https://api.moonshot.cn/v1",              # moonshot-v1-*-vision / kimi-latest
    "zhipu_glm": "https://open.bigmodel.cn/api/paas/v4",        # glm-4v / glm-4v-plus / glm-4v-flash
    "qwen_dashscope": "https://dashscope.aliyuncs.com/compatible-mode/v1",  # qwen-vl-max / qwen-vl-plus / qwen2.5-vl
    "stepfun": "https://api.stepfun.com/v1",                    # step-1v / step-1o-vision
    "baidu_qianfan": "https://qianfan.baidubce.com/v2",         # ernie-4.5-vl / ernie-4.0-turbo-vision
    "volcengine_doubao": "https://ark.cn-beijing.volces.com/api/v3",  # doubao-1.5-vision-pro / doubao-vision
    "tencent_hunyuan": "https://api.hunyuan.cloud.tencent.com/v1",    # hunyuan-vision
    "minimax": "https://api.minimax.chat/v1",                   # MiniMax-VL-01
    "yi_lingyiwanwu": "https://api.lingyiwanwu.com/v1",         # yi-vision
    "baichuan": "https://api.baichuan-ai.com/v1",               # Baichuan-Omni（视觉，需确认）
    "agnes": "https://api.agnes-ai.cn/v1",                      # agnes-2.5-pro-theta（支持图像输入）
}

def save_image_api_key(func_name, user_image_api_key, image_api_name, image_api_model, setting_file_path, have_image_model):
    func_name = "save_image_api_key"
    try:
        with open(setting_file_path, "r", encoding="utf-8") as f:
            setting_data = json.load(f)
        # 老版本的 setting.json 里可能没有 image_api 这一块, 先补上, 否则会 KeyError
        if not isinstance(setting_data.get("image_api"), dict):
            setting_data["image_api"] = {}

        if have_image_model:
            # 有识图 api: 存 key + 厂商地址 + 模型名
            keyring.set_password("image_agent", "image_api_key", user_image_api_key)
            setting_data["image_api"]["image_api_key_base_url"] = image_api_base_url[image_api_name]
            setting_data["image_api"]["image_api_model"] = image_api_model
        else:
            # 没有识图 api: 不碰 keyring, 两个字段清空
            setting_data["image_api"]["image_api_key_base_url"] = None
            setting_data["image_api"]["image_api_model"] = None

        setting_data["image_api"]["have_image_api"] = have_image_model
        with open(setting_file_path, "w", encoding="utf-8") as f:
            json.dump(setting_data, f, ensure_ascii=False, indent=4)
    except Exception as e:
        error_text = show_error_msg(func_name=func_name, error_msg=e)
        show_text(error_text)