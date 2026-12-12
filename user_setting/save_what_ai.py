import json

import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent.parent))

from function.show_error import show_error_msg
from function.popup_window import show_text

api_base_url = {
    "openai": "https://api.openai.com/v1",
    "anthropic": "https://api.anthropic.com/v1",
    "google_gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "mistral": "https://api.mistral.ai/v1",
    "xai_grok": "https://api.x.ai/v1",
    "groq": "https://api.groq.com/openai/v1",

    "deepseek": "https://api.deepseek.com/v1",
    "moonshot_kimi": "https://api.moonshot.cn/v1",
    "zhipu_glm": "https://open.bigmodel.cn/api/paas/v4",
    "qwen_dashscope": "https://dashscope.aliyuncs.com/compatible-mode/v1",
    "baichuan": "https://api.baichuan-ai.com/v1",
    "yi_lingyiwanwu": "https://api.lingyiwanwu.com/v1",
    "minimax": "https://api.minimax.chat/v1",
    "stepfun": "https://api.stepfun.com/v1",
    "baidu_qianfan": "https://qianfan.baidubce.com/v2",
    "volcengine_doubao": "https://ark.cn-beijing.volces.com/api/v3",
    "tencent_hunyuan": "https://api.hunyuan.cloud.tencent.com/v1"
}

def save_api_name_in_setting_file(func_name, setting_file_path, api_name):
    """用于保存用户所选择的api"""
    func_name = "save_model_in_setting_file"
    try:
        with open(setting_file_path, "r", encoding="utf-8") as fr:
            setting_data = json.load(fr)
        setting_data["base_url"] = api_base_url[api_name]
        with open(setting_file_path, "w", encoding="utf-8") as fw:
            json.dump(setting_data, fw, ensure_ascii=False, indent=4)
    except Exception as e:
        error_text = show_error_msg(func_name=func_name, error_msg=e)
        show_text(error_text)