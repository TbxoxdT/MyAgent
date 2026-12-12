import os
import requests
from bs4 import BeautifulSoup
from fake_useragent import UserAgent
import re

import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent.parent))

def _clean_html(html_text):
    # 1. 用 BS4 解析
    soup = BeautifulSoup(html_text, "html.parser")
    # 2. 直接物理删除不想要的标签（这比正则精准一万倍）
    for tag in soup(["script", "style", "meta", "link", "noscript", "header", "footer"]):
        tag.decompose() # 直接从 DOM 树里移除
    # 3. 提取纯文本（用空格分隔，避免文字粘连）
    text = soup.get_text(separator=" ")
    # 4. 压缩多余的空白字符和控制字符
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"[\x00-\x1f\x7f-\x9f]", "", text)
    return text

def go_internet(url):
    if isinstance(url, str):
        url = [url]

    web_msg = []

    ua = UserAgent()
    headers = {"User-Agent": ua.random}

    for go_url in url:
        try:
            print(f"正在访问网页[{go_url}]")
            res = requests.get(url=go_url, headers=headers, timeout=15)
            
            if res.ok:
                clean_text = _clean_html(res.text)
                end_res = clean_text[:6000] 
                
                if not end_res:
                    end_res = "网页可能完全是JS渲染,未提取到文本。"
                    
                web_msg.append(f"状态码:{res.status_code},网页具体内容:{end_res}")
            else:
                web_msg.append(f"网页{go_url}无有效内容,状态码:{res.status_code}")
        except Exception as e:
            error_text = f"此次联网有一些问题 [{go_url}]: {e}"
            web_msg.append(f"访问{go_url}时发生错误:{error_text}")

    return web_msg