# ===== 设置向导 =====
# 第一次运行时，一个一个弹窗问清楚，最后存进 setting.json。
# 所有窗口都用同一个大小(WINDOW_WIDTH x WINDOW_HEIGHT)，看起来像安装包。
# 想加新的设置项，就照着下面"问一句 + 存一次"的样子再加一段。

#===== 第三方库 =====
import json
import sys
import tkinter
from pathlib import Path
from tkinter import ttk          # 下拉框要用 ttk
from typing import Any           # Any 就是"类型不确定"的意思, 见下面三个变量

#===== 路径 =====
# 先让 Python 找得到项目根目录, 才能 import 到 function.get_path
sys.path.append(str(Path(__file__).resolve().parent.parent))

from function.get_path import get_app_dir, get_data_path

BASE_DIR = get_app_dir()                                 # 程序根目录
SETTING_FILE = get_data_path("setting.json")             # 主设置
PROMPT_FILE = get_data_path("total_system_prompt.json")  # 提示词（人设存在这里）

#===== 导入项目里的模块 =====
from user_setting.save_api_key import save_user_api_key_to_system
from user_setting.save_what_ai import api_base_url
from user_setting.save_image_api_key import image_api_base_url
from user_setting.save_what_ai import save_api_name_in_setting_file
from user_setting.save_model import save_model_in_setting_file
from user_setting.save_personality import save_personality_in_setting_file
from user_setting.save_agent_able import save_able_in_setting_file
from user_setting.save_agent_power import save_power_in_setting_file
from user_setting.save_system_power import save_system_power_in_setting_file
from user_setting.save_image_api_key import save_image_api_key
from function.get_location import get_utc_offset
from system_prompt.system_prompt_main import set_system_prompt

#===== global constant =====
WINDOW_WIDTH = 540        # 所有弹窗统一这个大小(参照 vscode 安装包的比例)
WINDOW_HEIGHT = 380

DEFAULT_API_NAME = "deepseek"
DEFAULT_MODEL = "deepseek-chat"
DEFAULT_PERSONALITY = "你是一个严谨可靠的中文助手，回答简洁，不确定的地方直接说明。"
DEFAULT_NONE_IMAGE_API_KEY = "无视觉模型api_key"
DEFAULT_IMAGE_API_NAME = "agnes"
DEFAULT_IMAGE_MODEL = "agnes-image-2.5-flash"

PERSON_LIST = ["默认", "自定义"]
CHOOSE_IMAGE_API = ["无视觉模型api_key", "有视觉模型api_key,并填写"]
AGENT_POWER_LIST = ["高权限", "普通权限", "低权限"]
AGENT_ABLE_LIST = ["工作", "聊天"]

# 权限的说明, 提问时一起显示, 免得用户不知道在选什么
AGENT_POWER_TIP = {
    "高权限": "最好时刻盯着它",
    "普通权限": "平常,可以去自身所在文件夹和系统盘之外的地方",
    "低权限": "只可以读取文件",
}

# 每家服务商能用的模型名。各家更新很快，照官方文档改这张表就行。
MODEL_LIST = {
    "openai": ["gpt-4o", "gpt-4o-mini", "gpt-4.1", "o3-mini"],
    "anthropic": ["claude-sonnet-4-20250514", "claude-opus-4-20250514", "claude-3-5-haiku-20241022"],
    "google_gemini": ["gemini-2.5-pro", "gemini-2.5-flash"],
    "mistral": ["mistral-large-latest", "mistral-small-latest"],
    "xai_grok": ["grok-3", "grok-3-mini"],
    "groq": ["llama-3.3-70b-versatile", "mixtral-8x7b-32768"],
    "deepseek": ["deepseek-chat", "deepseek-reasoner"],
    "moonshot_kimi": ["kimi-k2-0711-preview", "moonshot-v1-8k"],
    "zhipu_glm": ["glm-4-plus", "glm-4-flash"],
    "qwen_dashscope": ["qwen-max", "qwen-plus", "qwen-turbo"],
    "baichuan": ["Baichuan4"],
    "yi_lingyiwanwu": ["yi-large", "yi-lightning"],
    "minimax": ["abab6.5s-chat"],
    "stepfun": ["step-2-16k"],
    "baidu_qianfan": ["ernie-4.0-8k"],
    "volcengine_doubao": ["doubao-pro-32k"],
    "tencent_hunyuan": ["hunyuan-pro"],
}

# 生图识图api的一些模型厂商及api模型
IMAGE_MODEL_LIST = {
    "openai": ["gpt-4o", "gpt-4o-mini", "gpt-4.1", "gpt-4.1-mini", "o3", "o4-mini"],
    "anthropic": ["claude-sonnet-4-20250514", "claude-opus-4-20250514",
                  "claude-3-5-sonnet-20241022", "claude-3-5-haiku-20241022"],
    "google_gemini": ["gemini-2.5-pro", "gemini-2.5-flash"],
    "mistral": ["pixtral-large-latest", "pixtral-12b-2409"],
    "xai_grok": ["grok-2-vision-1212", "grok-4"],
    "groq": ["meta-llama/llama-4-scout-17b-16e-instruct",
             "meta-llama/llama-4-maverick-17b-128e-instruct"],
    "moonshot_kimi": ["moonshot-v1-8k-vision-preview",
                      "moonshot-v1-32k-vision-preview", "kimi-latest"],
    "zhipu_glm": ["glm-4v-plus", "glm-4v", "glm-4v-flash"],
    "qwen_dashscope": ["qwen-vl-max", "qwen-vl-plus",
                       "qwen2.5-vl-72b-instruct", "qwen-vl-max-latest"],
    "baichuan": ["Baichuan-Omni-1.5"], 
    "yi_lingyiwanwu": ["yi-vision", "yi-vision-v2"],
    "minimax": ["MiniMax-VL-01"],
    "stepfun": ["step-1v-8k", "step-1o-vision-32k"],
    "baidu_qianfan": ["ernie-4.5-vl-424b-a47b", "ernie-4.0-turbo-vision-8k"],
    "volcengine_doubao": ["doubao-1.5-vision-pro-32k", "doubao-vision-pro-32k"],
    "tencent_hunyuan": ["hunyuan-vision", "hunyuan-turbos-vision"],
    "agnes": ["agnes-2.5-pro-theta", "agnes-image-2.5-flash"],
}

#===== 主窗口 =====
# 建一个看不见的窗口当"爹"，所有弹窗都挂在它上面，
# 没有它的话弹窗可能跑到别的窗口后面去。
root = tkinter.Tk()
root.withdraw()

#===== global variable =====
# 这三个变量会先放 None, 后面再被换成真正的窗口/控件/值.
# 所以要标成 Any("类型不确定"), 否则类型检查器会认定它们永远是 None,
# 然后下面 .get() / .destroy() / len() / 字符串拼接 全都会报红.
current_window: Any = None     # 现在正开着的那个弹窗
current_widget: Any = None     # 弹窗里装答案的控件(输入框 / 下拉框 / 单选框的变量)
dialog_result: Any = None      # 点了确定就是用户的值, 点取消就是 None


#===== 弹窗的公共部分 =====

def on_ok():
    """点"确定": 把控件里的值取出来, 然后关窗口"""
    global dialog_result
    # 多行文本框要用 get(起点, 终点) 才取得出内容, 别的控件直接 get()
    if isinstance(current_widget, tkinter.Text):
        dialog_result = current_widget.get("1.0", "end-1c")
    else:
        dialog_result = current_widget.get()
    current_window.destroy()


def on_cancel():
    """点"取消": 不要这个值, 然后关窗口"""
    global dialog_result
    dialog_result = None
    current_window.destroy()


def open_dialog(title):
    """建一个统一大小的小窗口, 返回它"""
    global current_window, current_widget, dialog_result
    dialog_result = None
    current_widget = None
    current_window = tkinter.Toplevel(root)
    current_window.title(title)
    current_window.geometry(str(WINDOW_WIDTH) + "x" + str(WINDOW_HEIGHT))
    current_window.resizable(False, False)
    # 点右上角的叉, 和点"取消"一样处理
    current_window.protocol("WM_DELETE_WINDOW", on_cancel)
    return current_window


def add_tip(tip):
    """把问题写在窗口左上角, 太长会自动折行"""
    tkinter.Label(current_window, text=tip, justify="left", anchor="nw",
        wraplength=WINDOW_WIDTH - 60).pack(padx=30, pady=(30, 22), fill="x")


def add_buttons(ok_text="确定", cancel_text="取消"):
    """在窗口底部加两个按钮"""
    bar = tkinter.Frame(current_window)
    bar.pack(side="bottom", fill="x", padx=25, pady=20)
    tkinter.Button(bar, text=cancel_text, width=10, command=on_cancel).pack(side="right", padx=6)
    tkinter.Button(bar, text=ok_text, width=10, command=on_ok).pack(side="right")


#===== 几种弹窗 =====

def show_message(title, tip):
    """只显示一句话, 点确定就关"""
    win = open_dialog(title)
    add_tip(tip)
    bar = tkinter.Frame(win)
    bar.pack(side="bottom", fill="x", padx=25, pady=20)
    tkinter.Button(bar, text="确定", width=10, command=on_cancel).pack(side="right")
    win.wait_window()


def ask_dropdown(title, tip, options, default):
    """弹一个下拉框让人选, 返回选中的文字; 取消返回 None"""
    global current_widget
    win = open_dialog(title)
    add_tip(tip)
    current_widget = ttk.Combobox(win, values=options, state="readonly", width=40)
    current_widget.set(default)
    current_widget.pack(padx=30, anchor="w")
    add_buttons()
    win.wait_window()
    return dialog_result


def ask_text(title, tip, default="", need_length=1, secret=False):
    """弹输入框, 太短会把提示写回窗口重问一次; 取消返回 None"""
    global current_widget
    while True:
        win = open_dialog(title)
        add_tip(tip)
        current_widget = tkinter.Entry(win, width=45, show="*" if secret else "")
        current_widget.insert(0, default)
        current_widget.focus_set()
        current_widget.pack(padx=30, anchor="w")
        add_buttons()
        win.wait_window()

        if dialog_result is None:
            return None
        if len(dialog_result) >= need_length:
            return dialog_result
        # 没填够长度, 把提示加在问题前面, 再来一遍
        tip = "[!] 至少要填 " + str(need_length) + " 个字, 请重新填\n\n" + tip


def ask_text_area(title, tip, default=""):
    """弹一个多行文本框(右边带滚动条), 用来写比较长的人设; 取消返回 None"""
    global current_widget
    win = open_dialog(title)
    add_tip(tip)

    # 文本框和滚动条并排放, 内容超长时拉右边那条
    box_frame = tkinter.Frame(win)
    box_frame.pack(padx=30, pady=(0, 10), fill="x")

    current_widget = tkinter.Text(box_frame, wrap="char", height=9)
    scroll_bar = ttk.Scrollbar(box_frame, orient="vertical", command=current_widget.yview)
    current_widget.configure(yscrollcommand=scroll_bar.set)

    current_widget.pack(side="left", fill="both", expand=True)
    scroll_bar.pack(side="right", fill="y")

    current_widget.insert("1.0", default)
    current_widget.focus_set()

    add_buttons()
    win.wait_window()
    if dialog_result is None:
        return None
    return dialog_result.strip()


def choose(title, tip, options, default_index=0):
    """弹几个单选钮, 返回选中的文字; 取消返回 None"""
    global current_widget
    win = open_dialog(title)
    add_tip(tip)
    current_widget = tkinter.IntVar(value=default_index)
    for i in range(len(options)):
        tkinter.Radiobutton(win, text=options[i], variable=current_widget,
            value=i, anchor="w").pack(padx=30, pady=2, fill="x")
    add_buttons()
    win.wait_window()
    if dialog_result is None:
        return None
    return options[dialog_result]


def ask_yes_no(title, tip):
    """弹一个"是 / 否"的框, 点是返回 True"""
    global current_widget
    win = open_dialog(title)
    add_tip(tip)
    current_widget = tkinter.StringVar(value="yes")   # 占位, 免得 on_ok 取不到值
    add_buttons(ok_text="是", cancel_text="否")
    win.wait_window()
    return dialog_result is not None


#===== 主函数 =====
def user_setting():
    """按顺序问一遍，问完存文件"""

    show_message_text = """
            [*] 第一次使用，先设置一遍\n\n
            本agent已提供视觉模型接口，填入api key即可使用\n
            其他的,本次设置会要求提供api_key，请先准备或复制好\n\n
            关于自动聊天的设置,本次不予以设置(给默认值),之后可前往设置文件进行修改\n
            注意,识图模型与生图模型可能并不兼容,如有需要可前往设置
        """
    show_message("初始设置",show_message_text)

    # 以前存过设置的话，把旧值当默认值，省得每次都从零填
    # old 是 json 读出来的字典, 里面可能是文字也可能是空值, 所以标成 Any
    old: Any = {}
    if SETTING_FILE.exists():
        with open(SETTING_FILE, "r", encoding="utf-8") as f:
            old = json.load(f)

    # 当前时区, 存进 setting.json, 以后可以让模型知道用户在哪
    utc_offset = get_utc_offset()

    # 下载文件夹这一步暂时不弹窗(等做安装包时再让用户选), 先用默认值写上,
    # 免得 setting.json 里的 location 一直是空的
    default_location = Path.home() / "Downloads"
    if not default_location.exists():
        default_location = Path.home()
    location = str(default_location)

    # ---------- 1. 先选服务商 ----------
    seller_list = list(api_base_url.keys())
    seller_list.remove("deepseek")
    seller_list.insert(0, "deepseek")     # deepseek 放第一个, 直接点确定就是它
    seller = ask_dropdown(title="选择服务商", tip="[+] 用哪家的模型？",
        options=seller_list, default=DEFAULT_API_NAME)
    if seller is None:
        return False

    # ---------- 2. 再选这家的具体模型 ----------
    model_list = MODEL_LIST.get(seller)
    if not model_list:
        model_list = [DEFAULT_MODEL]
    default_model = model_list[0]
    if old.get("model") in model_list:        # 以前选过的模型属于这家, 就默认选它
        default_model = old.get("model")

    model = ask_dropdown(title="选择模型", tip="[+] " + seller + " 下面用哪个模型？",
                         options=model_list, default=default_model)
    if model is None:
        return False

    # ---------- 3. api_key ----------
    api_key = ask_text(title="api_key", tip="[+] 填你的 api_key（输入时会显示成星号）",
        need_length=20, secret=True)
    if api_key is None:
        return False

    # ---------- 4. 人设 ----------
    person = choose(title="人设", tip="[+] 人设用系统默认的, 还是自己写？",
                    options=PERSON_LIST)
    if person is None:
        return False
    # 和 PERSON_LIST 的第一个("默认")比, 这样以后改选项名字也不会漏
    if person == PERSON_LIST[0]:
        personality = DEFAULT_PERSONALITY
    else:
        personality = ask_text_area(title="写人设",
            tip="[+] 你希望它是个什么样的助手？（能写多段，右边可以拉动）",
            default=old.get("personality") or "")
        if personality is None:
            return False

    # ---------- 5. 权限 ----------
    power_tip = "[+] 给它开多大权限？\n\n"
    for power_name in AGENT_POWER_LIST:
        power_tip = power_tip + power_name + "：" + AGENT_POWER_TIP[power_name] + "\n"
    power_index = 1                                    # 默认"普通权限"
    if old.get("agent_power") in AGENT_POWER_LIST:
        power_index = AGENT_POWER_LIST.index(old.get("agent_power"))
    power = choose(title="选择权限", tip=power_tip, options=AGENT_POWER_LIST,
                   default_index=power_index)
    if power is None:
        return False

    # ---------- 6. 用途 ----------
    able_index = 0
    if old.get("agent_able") in AGENT_ABLE_LIST:
        able_index = AGENT_ABLE_LIST.index(old.get("agent_able"))
    able = choose(title="用途", tip="[+] 这个 agent 主要用来干活还是聊天？",
                  options=AGENT_ABLE_LIST, default_index=able_index)
    if able is None:
        return False

    # ---------- 7. 识图api_key -----------
    # choose_image_api_key = choose(title="识图 api key", tip="[+] 你有识图api key吗",
    #     options=IMAGE_API_KEY)
    # if choose_image_api_key is None:
    #     return False
    # # 识别选项,有和无,这里只判断有的情况,
    # if choose_image_api_key == PERSON_LIST[1]:
    #     image_api_key = DEFAULT_NONE_IMAGE_API_KEY
    # else:
    #     image_api_key = ask_text(title="input_api_key", tip="[+] 填你的识图api_key（输入时会显示成星号）",
    #         need_length=20, secret=True)
    #     if image_api_key is None:
    #         return False
    choose_bool = 0
    have_image_api = choose(title="视觉 api key", tip="[+] 你有视觉模型api key吗",
        options=CHOOSE_IMAGE_API,default_index=choose_bool)
    # 和最前面那个选项比, 以后改文案也不会漏
    if have_image_api != CHOOSE_IMAGE_API[0]:
        have_image_model = True
        # 选识图api厂商
        image_seller_list = list(image_api_base_url.keys())
        image_seller_list.remove("agnes")
        image_seller_list.insert(0, "agnes")
        image_api_seller = ask_dropdown(title="选择视觉模型服务商", tip="[+] 用什么模型？",
            options=image_seller_list, default=DEFAULT_IMAGE_API_NAME)
        if image_api_seller is None:
            return False
        # 选视觉模型
        image_model_list = IMAGE_MODEL_LIST.get(image_api_seller)
        if not image_model_list:
            image_model_list = [DEFAULT_IMAGE_MODEL]
        default_image_model = image_model_list[0]
        if old.get("model") in image_model_list:
            default_image_model = old.get("model")

        image_model_name = ask_dropdown(title="选择视觉模型", tip="[+] " + image_api_seller + " 使用哪个模型？",
            options=image_model_list, default=default_image_model)
        if image_model_name is None:
            return False
        # 填写api_key
        image_api_key = ask_text(title="input_api_key", tip="[+] 填你的视觉模型api_key（输入时会显示成星号）",
            need_length=20, secret=True)
        if image_api_key is None:
            return False
    else:
        have_image_model = False
        image_model_name = None
        image_api_seller = None
        image_api_key = None

    # ---------- 8. 让用户看一眼再决定 ----------
    info = "[+] 确认一下，之后都能在 setting.json 里改：\n\n"
    info = info + "服务商：" + seller + "\n"
    info = info + "模型：" + model + "\n"
    info = info + "api_key：已填写（" + api_key[:6] + "...）\n"
    info = info + "人设：" + personality[:20].replace("\n", " ") + "\n"
    info = info + "权限：" + power + "\n"
    info = info + "用途：" + able + "\n"
    info = info + "下载文件夹：" + location + "\n"
    info = info + "时区：" + utc_offset + "\n"
    if image_model_name is None:
        info = info + "视觉模型" + "无" + "\n"
    else:
        info = info + "视觉模型" + image_model_name + "\n"

    if not ask_yes_no(title="确认设置", tip=info):
        return False

    # ---------- 9. 保存 ----------
    save_user_api_key_to_system(func_name="user_setting", user_api_key=api_key)
    save_api_name_in_setting_file(func_name="user_setting", setting_file_path=SETTING_FILE, api_name=seller)
    save_model_in_setting_file(func_name="user_setting", setting_file_path=SETTING_FILE, model=model)
    save_personality_in_setting_file(func_name="user_setting",system_prompt_file_path=PROMPT_FILE,personality_text=personality)
    save_able_in_setting_file(func_name="user_setting", setting_file_path=SETTING_FILE, able=able)
    save_power_in_setting_file(func_name="user_setting", setting_file_path=SETTING_FILE, power=power)
    save_system_power_in_setting_file(func_name="user_setting", setting_file_path=SETTING_FILE,location=location)
    save_image_api_key(func_name="user_setting", user_image_api_key=image_api_key, image_api_name=image_api_seller, image_api_model=image_model_name,setting_file_path=SETTING_FILE,have_image_model=have_image_model)

    # ---------- 10. 把三段系统提示词拼起来 ----------
    # 必须放在上面存完 人设/权限/用途 之后:
    #   它要读 setting.json 里的 agent_power / agent_able,
    #   还要读 total_system_prompt.json 里的人设,
    #   然后把"安全提示词"和"工作流程"一起写进 total_system_prompt.json
    set_system_prompt(func_name="user_setting",
        system_prompt_file_path=PROMPT_FILE,
        setting_file_path=SETTING_FILE
    )

    # 检查一下是不是真写进去了(这个函数把错误吞在内部, 只能自己看结果)
    with open(PROMPT_FILE, "r", encoding="utf-8") as f:
        prompt_data = json.load(f)
    if prompt_data["work_system_prompt"] is None:
        show_message("提示词没生成", "[!] 系统提示词没拼好, 请看一下控制台里的报错")
        return False

    # ---------- 11. 记下"已经设置过了" ----------
    with open(SETTING_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)

    data["had_setting"] = True        # 主函数/自检看到这个 True 就知道不用再弹设置
    data["utc_offset"] = utc_offset   # 记下用户所在时区

    with open(SETTING_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=4)

    show_message("完成", "[*] 设置完毕,请按确认已重启")
    return True


# 单独运行本文件就能测整个设置流程
if __name__ == "__main__":
    user_setting()
