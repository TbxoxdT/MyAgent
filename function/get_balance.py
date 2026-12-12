# ===== 查余额 =====
# 各家的余额接口地址和返回结构都不一样, 所以用"小表 + 每家一段解析".
# 只把"用普通 API key 就能查"的放进表里; 其余服务商给一句提示, 不让界面报错.
#
# 目前能用普通 key 查的只有两家:
#   deepseek       GET https://api.deepseek.com/user/balance
#   moonshot_kimi  GET https://api.moonshot.cn/v1/users/me/balance
# 以后哪家开放了, 往 BALANCE_API 加一条 + 写一段解析就行.

import json
import requests

# 关键字(base_url 里能找到的) -> 余额接口地址 + 用哪种解析
BALANCE_API = {
    "api.deepseek.com": {
        "url": "https://api.deepseek.com/user/balance",
        "kind": "deepseek",
    },
    "api.moonshot.cn": {
        "url": "https://api.moonshot.cn/v1/users/me/balance",
        "kind": "kimi",
    },
}

NO_BALANCE_TIP = "这个服务商没有公开的余额接口(要用管理密钥或者去后台看)"


def _parse_deepseek(data):
    """DeepSeek: {"is_available": true, "balance_infos": [{"currency": "CNY", "total_balance": "110.00"}]}"""
    info = data["balance_infos"][0]
    return "当前余额: " + str(info["total_balance"]) + " " + str(info["currency"])


def _parse_kimi(data):
    """Kimi: 余额在 data 里面, 有的版本不包 data, 两种都试一下"""
    body = data.get("data", data)
    balance = body.get("available_balance")
    if balance is None:
        return "查询成功, 但没认出余额字段: " + json.dumps(data, ensure_ascii=False)[:150]
    return "当前余额: " + str(balance) + " 元"


def get_balance(API_KEY, base_url):
    """base_url 传的是"聊天用的地址"(比如 https://api.deepseek.com/v1), 里面自己认是哪家"""
    # 1. 先认出是哪家
    rule = None
    for keyword, value in BALANCE_API.items():
        if keyword in base_url:
            rule = value
            break
    if rule is None:
        return NO_BALANCE_TIP

    # 2. 发请求
    try:
        res = requests.get(
            rule["url"],
            headers={"Authorization": "Bearer " + API_KEY},
            timeout=10
        )
    except Exception as e:
        return "查询出错: " + str(e)

    # 3. 先看状态码, 把常见错误翻译成人话
    if res.status_code == 401:
        return "查询失败: key 无效, 或者这个 key 没有查询权限"
    if res.status_code == 403:
        return "查询失败: 这个 key 不允许查询余额"
    if res.status_code != 200:
        return "查询失败, 状态码: " + str(res.status_code)

    # 4. 按服务商解析
    try:
        data = res.json()
        if rule["kind"] == "deepseek":
            return _parse_deepseek(data)
        return _parse_kimi(data)
    except Exception as e:
        return "查询成功但解析失败: " + str(e)
