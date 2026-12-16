"""论坛内容清洗小工具：提取图片链接、去 BBCode/HTML 标签得到纯文本。

这些工具是内容格式层面的通用工具（不是平台适配器专属），
关键词过滤与 Markdown 输出都会用到。
"""
from __future__ import annotations

import html as html_lib
import re

_BB_IMG_RE = re.compile(r"\[img(?:=[^\]]*)?\](.*?)\[/img\]", re.I | re.S)
_BB_ATTACH_RE = re.compile(r"\[attach(?:=[^\]]*)?\](.*?)\[/attach\]", re.I | re.S)
_BB_URL_RE = re.compile(r"\[url(?:=[^\]]*)?\](.*?)\[/url\]", re.I | re.S)
_BB_TAG_RE = re.compile(
    r"\[/?(?:b|i|u|s|del|quote|collapse|list|\*|h|align|color|font|size|table|tr|td|"
    r"bgt|curse|dice|randomblock|flash|video|audio|code|pid|tid|uid|@|photo|attach)[^\]]*\]",
    re.I,
)
_EMOTICON_RE = re.compile(r"\[s:[^\]]+\]", re.I)
_HTML_IMG_RE = re.compile(r"<img\b[^>]*>", re.I)
_IMAGE_FILE_RE = re.compile(r"\.(?:jpe?g|png|gif|webp|bmp)(?:\?[^\s]*)?$", re.I)
_BR_RE = re.compile(r"<br\s*/?>", re.I)
_HTML_TAG_RE = re.compile(r"<[^>]+>")

# 表情 / 小图标等非内容图片，不当作要 OCR 的“有文字的图片”
_SKIP_IMAGE_HINTS = ("/smile/", "ngabbs/post/smile", "/post/smile/", "ac1.png", "ac2.png")


def extract_image_urls(content: str) -> list[str]:
    """从 BBCode/HTML 帖子内容中按出现顺序提取图片 URL（去重）。"""
    urls: list[str] = []
    seen: set[str] = set()
    text = html_lib.unescape(content or "")
    candidates = _BB_IMG_RE.findall(text)
    candidates.extend(value for value in _BB_ATTACH_RE.findall(text) if _IMAGE_FILE_RE.search(value.strip()))
    if "<img" in text.lower():
        from bs4 import BeautifulSoup

        for image in BeautifulSoup(text, "html.parser").select("img"):
            candidates.append(image.get("data-src") or image.get("data-original") or image.get("src") or "")
    for candidate in candidates:
        url = candidate.strip()
        if not url or url.startswith(("data:", "about:", "javascript:")) or url in seen:
            continue
        if any(hint in url.lower() for hint in _SKIP_IMAGE_HINTS):
            continue
        seen.add(url)
        urls.append(url)
    return urls


def strip_bbcode(content: str) -> str:
    """把帖子原始内容转成可读纯文本（用于关键词匹配与最终输出）。"""
    text = html_lib.unescape(content or "")
    text = _BR_RE.sub("\n", text)
    text = _BB_IMG_RE.sub("", text)
    text = _BB_ATTACH_RE.sub("", text)
    text = _HTML_IMG_RE.sub("", text)
    text = _BB_URL_RE.sub(lambda m: (m.group(1) or "").strip(), text)
    text = _EMOTICON_RE.sub("", text)
    text = _BB_TAG_RE.sub("", text)
    text = _HTML_TAG_RE.sub("", text)
    text = re.sub(r"[ \t　]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()
