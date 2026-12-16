"""从贴吧公开 HTML 读取主题链接和楼层。"""
import json
import re
from urllib.parse import parse_qs, urljoin, urlsplit

from bs4 import BeautifulSoup

from backend.core.models import ImageRef, Post, ThreadSummary

BASE_URL = "https://tieba.baidu.com"
IMAGE_HOSTS = {"tiebapic.baidu.com", "imgsrc.baidu.com", "imgsa.baidu.com"}
_THREAD_PATH = re.compile(r"/p/(\d+)/?\Z")


def thread_links(page: BeautifulSoup, forum: str) -> list[ThreadSummary]:
    results = {}
    for link in page.select('a[href*="/p/"]'):
        target = urlsplit(urljoin(BASE_URL, link["href"]))
        match = _THREAD_PATH.fullmatch(target.path)
        title = link.get("title") or link.get_text(" ", strip=True)
        if target.hostname == "tieba.baidu.com" and match and title:
            tid = int(match[1])
            row = link.find_parent(class_="j_thread_list") or link.find_parent("li")
            count = row.select_one(".threadlist_rep_num, .threadlist-rep-num") if row else None
            text = count.get_text(strip=True).replace(",", "") if count else ""
            replies = int(text) if text.isdecimal() and len(text) <= 9 else 0
            results.setdefault(tid, ThreadSummary("tieba", forum, tid, title, replies=replies, url=f"{BASE_URL}/p/{tid}"))
    return list(results.values())


def parse_posts(page: BeautifulSoup, start: int = 0) -> list[Post]:
    posts = []
    for box in page.select(".d_post_content, .j_d_post_content"):
        frame = box.find_parent(class_="l_post")
        try:
            fields = json.loads(frame.get("data-field", "{}")) if frame else {}
        except (ValueError, TypeError):
            fields = {}
        author = fields.get("author", {}) or {}
        body = fields.get("content", {}) or {}
        images = []
        for tag in box.select("img"):
            source = tag.get("data-original") or tag.get("data-src") or tag.get("src") or ""
            url = urljoin(BASE_URL, source)
            target = urlsplit(url)
            if target.scheme == "https" and target.hostname in IMAGE_HOSTS:
                images.append(ImageRef(url=url))
        if box.get_text(" ", strip=True) or images:
            posts.append(Post(
                pid=int(body.get("post_id") or 0), lou=max(0, int(body.get("post_no") or (start + len(posts) + 1)) - 1),
                author=author.get("user_name") or "", content=box.decode_contents(), images=images,
            ))
    return posts


def has_next_page(page: BeautifulSoup, tid: int, current: int) -> bool:
    for link in page.select('.l_pager a[href], .l_posts_num a[href], .p_pager a[href]'):
        target = urlsplit(link["href"])
        number = parse_qs(target.query).get("pn", [""])[0]
        if target.path.rstrip("/") == f"/p/{tid}" and number.isdigit() and int(number) > current:
            return True
    return False
