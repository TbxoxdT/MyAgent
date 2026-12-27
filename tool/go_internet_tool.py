# ===== go_internet: 爬网页 =====
# 能干的:
#   - 取网页正文文本、超链接 (返回给模型)
#   - 把网页里的图片 / 视频 / 其它文件保存到指定文件夹
#     (这些二进制内容只保存, 不发给模型; 只告诉你保存成功没有、存到哪)
#   - 也可以直接给一个图片 / 视频 / 文件的 URL, 让它直接下载保存
#   - 有简单的反爬绕过: 换浏览器 User-Agent、补 Referer、被拦(403/429/5xx)就重试
#
# 参数:
#   url          要爬的网址, 单个字符串或字符串列表
#   types        要取哪些内容: text / links / images / videos / files
#                (默认 text + links)
#   save_dir     图片/视频/文件保存到哪个文件夹 (默认程序目录下 downloads)
#   max_files    最多保存几个文件 (默认 20)
#   max_size_mb  单个文件最大多少 MB (默认 50)
#   text_limit   文本最多返回多少字 (默认 4000)

import os
import random
import re
import sys
import time
from pathlib import Path
from urllib.parse import unquote, urljoin, urlparse

import requests
from bs4 import BeautifulSoup

sys.path.append(str(Path(__file__).resolve().parent.parent))

from function.get_path import get_data_path

# 常见浏览器 UA (反爬用: 每次随机挑, 重试时换一个)
USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36 Edg/129.0.0.0",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:131.0) Gecko/20100101 Firefox/131.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15",
]

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".svg", ".ico", ".avif"}
VIDEO_EXTS = {".mp4", ".webm", ".mov", ".mkv", ".avi", ".flv", ".m3u8", ".ts", ".mpg", ".mpeg"}
FILE_EXTS = {
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
    ".zip", ".rar", ".7z", ".tar", ".gz",
    ".txt", ".csv", ".json", ".xml", ".md", ".yaml", ".yml",
    ".mp3", ".wav", ".flac", ".ogg", ".m4a",
    ".apk", ".exe", ".msi", ".iso", ".epub",
}


def _headers(referer=None):
    """装成一个普通浏览器(简单反爬: UA / Accept / Referer 都带上)"""
    headers = {
        "User-Agent": random.choice(USER_AGENTS),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Accept-Encoding": "gzip, deflate",
        "Connection": "keep-alive",
        "Upgrade-Insecure-Requests": "1",
    }
    if referer:
        headers["Referer"] = referer
    return headers


def _fetch(session, url, referer=None, tries=3):
    """取一个网址; 被反爬拦(403/429/5xx)或网络错误就换个 UA 重试"""
    last_error = ""
    for attempt in range(tries):
        try:
            resp = session.get(url, headers=_headers(referer), timeout=20, allow_redirects=True, stream=True)
            if resp.status_code == 200:
                return resp, ""
            last_error = "状态码 %d" % resp.status_code
            if resp.status_code not in (403, 429, 500, 502, 503, 504):
                return resp, ""
        except Exception as e:
            last_error = str(e)
        if attempt < tries - 1:
            time.sleep(0.8 * (attempt + 1))
    return None, last_error


def _clean_html(html_text):
    """把网页 HTML 变成纯文本"""
    soup = BeautifulSoup(html_text, "html.parser")
    for tag in soup(["script", "style", "meta", "link", "noscript", "header", "footer"]):
        tag.decompose()
    text = soup.get_text(separator=" ")
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"[\x00-\x1f\x7f-\x9f]", "", text)
    return text


def _absolute(page_url, href):
    if not href:
        return ""
    href = href.strip()
    if href.startswith(("javascript:", "data:", "mailto:", "tel:", "#")) or href.startswith("#"):
        return ""
    return urljoin(page_url, href)


def _ext_of(url):
    try:
        return Path(urlparse(url).path).suffix.lower()
    except Exception:
        return ""


def _collect(soup, page_url):
    """从网页里挑出 超链接 / 图片 / 视频 / 其它文件, 都转成绝对地址并去重"""
    links = []
    seen_links = set()
    for a in soup.find_all("a"):
        href = _absolute(page_url, a.get("href") or "")
        if not href or href in seen_links:
            continue
        seen_links.add(href)
        text = re.sub(r"\s+", " ", a.get_text(" ")).strip()[:80]
        links.append({"url": href, "text": text})

    images, videos, files = [], [], []
    seen = {"images": set(), "videos": set(), "files": set()}

    def add(kind, url):
        if url and url not in seen[kind]:
            seen[kind].add(url)
            {"images": images, "videos": videos, "files": files}[kind].append(url)

    # <img> (含常见的懒加载属性)
    for img in soup.find_all("img"):
        src = img.get("src") or img.get("data-src") or img.get("data-original") or ""
        if not src:
            srcset = img.get("srcset") or img.get("data-srcset") or ""
            if srcset:
                src = srcset.split(",")[0].strip().split(" ")[0]
        add("images", _absolute(page_url, src))

    # <video> / <source>
    for tag in soup.find_all(["video", "source"]):
        for attr in ("src", "data-src"):
            src = _absolute(page_url, tag.get(attr) or "")
            if not src:
                continue
            if _ext_of(src) in IMAGE_EXTS:
                add("images", src)
            else:
                add("videos", src)

    # 链接里指向图片 / 视频 / 文件 的也收进来
    for link in links:
        ext = _ext_of(link["url"])
        if ext in IMAGE_EXTS:
            add("images", link["url"])
        elif ext in VIDEO_EXTS:
            add("videos", link["url"])
        elif ext in FILE_EXTS:
            add("files", link["url"])

    return links, images, videos, files


def _filename(resp, url):
    """给下载的文件起个名字: 优先 Content-Disposition, 不然从 URL 里取"""
    name = ""
    cd = resp.headers.get("Content-Disposition") or ""
    m = re.search(r'filename\*?=(?:UTF-8\'\')?"?([^";]+)"?', cd)
    if m:
        name = unquote(m.group(1)).strip()
    if not name:
        name = unquote(os.path.basename(urlparse(url).path)) or "file"
    name = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", name).strip() or "file"
    return name[:120]


def _unique_path(path):
    """同名文件就加 (1) (2)"""
    path = Path(path)
    if not path.exists():
        return path
    stem, suffix = path.stem, path.suffix
    index = 1
    while True:
        candidate = path.with_name("%s(%d)%s" % (stem, index, suffix))
        if not candidate.exists():
            return candidate
        index += 1


def _save_response(resp, folder, url, max_bytes):
    """把已经拿到的响应存成文件 -> (ok, 说明, 路径)"""
    try:
        length = resp.headers.get("Content-Length")
        if length and str(length).isdigit() and int(length) > max_bytes:
            return False, "文件太大(%.1f MB > 上限 %.1f MB)" % (int(length) / 1048576, max_bytes / 1048576), None
        target = _unique_path(folder / _filename(resp, url))
        size = 0
        with open(target, "wb") as f:
            for chunk in resp.iter_content(64 * 1024):
                if not chunk:
                    continue
                size += len(chunk)
                if size > max_bytes:
                    break
                f.write(chunk)
        if size > max_bytes:
            try:
                target.unlink()
            except Exception:
                pass
            return False, "文件太大(>%.1f MB)" % (max_bytes / 1048576), None
        return True, "%.1f KB" % (size / 1024), target
    except Exception as e:
        return False, str(e), None


def _download(session, url, folder, referer, max_bytes):
    """下载一个文件保存起来 -> (ok, 说明, 路径); 不返回文件内容"""
    try:
        resp = session.get(url, headers=_headers(referer), timeout=30, allow_redirects=True, stream=True)
    except Exception as e:
        return False, str(e), None
    try:
        if resp.status_code != 200:
            return False, "状态码 %d" % resp.status_code, None
        return _save_response(resp, folder, url, max_bytes)
    finally:
        try:
            resp.close()
        except Exception:
            pass


def go_internet(url, save_dir=None, types=None, max_files=20, max_size_mb=50, text_limit=4000):
    if isinstance(url, str):
        urls = [url]
    elif isinstance(url, list):
        urls = [str(u) for u in url if u]
    else:
        return "[!] url 参数不对: 要字符串或字符串数组"

    # 要爬哪些内容
    types_given = types is not None
    if types is None:
        want = {"text", "links"}
    else:
        if isinstance(types, str):
            types = [types]
        name_map = {"文本": "text", "链接": "links", "超链接": "links", "图片": "images", "视频": "videos", "文件": "files"}
        want = set()
        for t in types:
            t = name_map.get(str(t).strip().lower(), str(t).strip().lower())
            if t in ("text", "links", "images", "videos", "files"):
                want.add(t)
        if not want:
            want = {"text", "links"}

    try:
        max_files = max(1, int(max_files))
    except Exception:
        max_files = 20
    try:
        max_bytes = int(float(max_size_mb) * 1024 * 1024)
    except Exception:
        max_bytes = 50 * 1024 * 1024
    try:
        text_limit = max(100, int(text_limit))
    except Exception:
        text_limit = 4000

    # 保存文件夹(给的相对路径就当程序目录下的)
    if save_dir:
        folder = Path(str(save_dir)).expanduser()
        if not folder.is_absolute():
            folder = get_data_path(str(folder))
    else:
        folder = get_data_path("downloads")
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except Exception:
        pass

    session = requests.Session()
    saved_count = 0
    messages = []

    for page_url in urls:
        try:
            print(f"正在爬取网页[{page_url}]")
            resp, error = _fetch(session, page_url)
            if resp is None:
                messages.append("[网页] %s\n访问失败: %s" % (page_url, error))
                continue
            if resp.status_code != 200:
                try:
                    resp.close()
                except Exception:
                    pass
                messages.append("[网页] %s\n状态码: %d (没拿到内容, 可能被反爬拦了)" % (page_url, resp.status_code))
                continue

            content_type = (resp.headers.get("Content-Type") or "").lower()
            is_html = "html" in content_type
            if not content_type:
                is_html = True

            if not is_html:
                # 直接给的是个文件(图片 / 视频 / 其它): 按类型保存
                ext = _ext_of(resp.url or page_url)
                if ext in IMAGE_EXTS or content_type.startswith("image/"):
                    kind = "images"
                elif ext in VIDEO_EXTS or content_type.startswith("video/"):
                    kind = "videos"
                else:
                    kind = "files"
                if not types_given:
                    want.add(kind)   # 没指定 types 但直接给了文件地址: 就顺手保存它
                try:
                    if kind not in want:
                        messages.append("[网页] %s\n这是%s文件(类型 %s), 但 types 里没要 %s, 没保存"
                                        % (page_url, kind, content_type or "未知", kind))
                    elif saved_count >= max_files:
                        messages.append("[网页] %s\n没保存: 到了最多 %d 个文件的上限" % (page_url, max_files))
                    else:
                        ok, detail, path = _save_response(resp, folder, resp.url or page_url, max_bytes)
                        if ok:
                            saved_count += 1
                            messages.append("[网页] %s\n成功保存%s: %s (%s)" % (page_url, kind, path, detail))
                        else:
                            messages.append("[网页] %s\n没保存成: %s" % (page_url, detail))
                finally:
                    try:
                        resp.close()
                    except Exception:
                        pass
                continue

            # HTML 页面
            try:
                html_text = resp.text
            finally:
                try:
                    resp.close()
                except Exception:
                    pass
            final_url = resp.url or page_url
            soup = BeautifulSoup(html_text, "html.parser")
            lines = ["[网页] " + page_url]
            if final_url != page_url:
                lines.append("最终地址: " + final_url)
            lines.append("状态码: " + str(resp.status_code))

            links, images, videos, files = _collect(soup, final_url)

            if "text" in want:
                clean_text = _clean_html(html_text)
                if not clean_text:
                    clean_text = "网页可能完全是JS渲染, 未提取到文本。"
                if len(clean_text) > text_limit:
                    clean_text = clean_text[:text_limit] + "…(后面截断了, 要更多就把 text_limit 调大)"
                lines.append("文本:\n" + clean_text)

            if "links" in want:
                shown = links[:80]
                lines.append("超链接(共 %d 个, 列出前 %d 个):" % (len(links), len(shown)))
                for index, link in enumerate(shown, 1):
                    label = link["text"] or "(无文字)"
                    lines.append("%d. %s -> %s" % (index, label, link["url"]))
                if len(links) > len(shown):
                    lines.append("…(还有 %d 个没列)" % (len(links) - len(shown)))

            def save_batch(title, urls_to_save):
                nonlocal saved_count
                if not urls_to_save:
                    lines.append(title + ": 页面里没找到")
                    return
                lines.append("%s(共 %d 个, 保存到 %s):" % (title, len(urls_to_save), folder))
                for item_url in urls_to_save:
                    if saved_count >= max_files:
                        lines.append("- 没保存: %s (到了最多 %d 个文件的上限)" % (item_url, max_files))
                        continue
                    ok, detail, path = _download(session, item_url, folder, page_url, max_bytes)
                    if ok:
                        saved_count += 1
                        lines.append("- 成功: %s -> %s (%s)" % (item_url, path, detail))
                    else:
                        lines.append("- 失败: %s (%s)" % (item_url, detail))

            if "images" in want:
                save_batch("图片", images)
            if "videos" in want:
                save_batch("视频", videos)
            if "files" in want:
                save_batch("文件", files)

            messages.append("\n".join(lines))
        except Exception as e:
            messages.append("访问%s时发生错误:%s" % (page_url, e))

    return "\n\n".join(messages)
