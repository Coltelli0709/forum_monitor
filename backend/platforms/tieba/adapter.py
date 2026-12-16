"""贴吧版面、详情和本地示例的适配器。"""
from __future__ import annotations

from pathlib import Path
from time import monotonic, sleep
from urllib.parse import urlsplit

import requests
from bs4 import BeautifulSoup

from backend.core.io_utils import now_iso
from backend.core.models import ThreadRecord, ThreadSummary
from backend.platforms.base import PlatformSourceUnavailable
from backend.platforms.examples import ExampleFeed, ExampleTopic, GuestAdapter
from backend.platforms.registry import register_adapter
from backend.platforms.tieba.parser import BASE_URL, IMAGE_HOSTS, has_next_page, parse_posts, thread_links


@register_adapter
class TiebaAdapter(GuestAdapter):
    name = "tieba"
    display_name = "百度贴吧"
    feed = ExampleFeed(name, (
        ExampleTopic("新手交流帖", "整理了适合刚入门的资料和工具，欢迎在楼里补充链接。", "建议先找一个小项目练手。"),
        ExampleTopic("本周问题集中回复", "这个帖子用于集中收集本周遇到的问题。发帖时可以说明背景和已经试过的方法。", "遇到的问题已解决，更新设置后可以复现结果。"),
        ExampleTopic("线下活动记录", "本周例会在下午举行，先做分享再分组讨论。", "下次可以增加一个经验交流环节。"),
    ))

    def __init__(self, settings_store):
        super().__init__(settings_store)
        self._last_request = 0.0

    def _page(self, route: str, params: dict, delay: float) -> BeautifulSoup:
        sleep(max(0, delay - (monotonic() - self._last_request)))
        self._last_request = monotonic()
        response = requests.get(BASE_URL + route, params=params, timeout=(5, 12), allow_redirects=False)
        if response.status_code in {401, 403, 429} or response.is_redirect:
            raise PlatformSourceUnavailable(f"贴吧公开网页返回 HTTP {response.status_code}。可检查吧名，或选择本地示例试运行。")
        response.raise_for_status()
        page = BeautifulSoup(response.content, "html.parser")
        if page.title and "安全验证" in page.title.get_text(strip=True):
            raise PlatformSourceUnavailable("贴吧显示安全验证。可选择本地示例试运行。")
        return page

    def list_threads(self, limit: int = 30) -> list[ThreadSummary]:
        settings = self.settings_store.load()
        options = settings.get(self.name, {})
        forum = str(options.get("forum") or "").strip()
        if not forum:
            raise PlatformSourceUnavailable("请填写要采集的贴吧吧名并保存。")
        if options.get("source_mode") == "example":
            return self.feed.list(forum + "吧", limit)
        crawl = settings.get("crawl", {})
        delay = float(crawl.get("request_delay_seconds", 1.5))
        topics = {}
        for page_number in range(int(crawl.get("pages_per_scan", 1))):
            page = self._page("/f", {"kw": forum, "pn": page_number * 50}, delay)
            for thread in thread_links(page, forum):
                topics.setdefault(thread.tid, thread)
                if len(topics) >= limit:
                    return list(topics.values())
        return list(topics.values())

    def fetch_thread(self, summary: ThreadSummary, max_posts: int = 200, max_pages: int = 50) -> ThreadRecord:
        if summary.tid < 0:
            return self.feed.detail(summary)
        settings = self.settings_store.load()
        pages = min(max_pages, int(settings.get(self.name, {}).get("max_reply_pages", 3)))
        delay = float(settings.get("crawl", {}).get("request_delay_seconds", 1.5))
        posts = []
        seen = set()
        for number in range(1, pages + 1):
            page = self._page(f"/p/{summary.tid}", {"pn": number}, delay)
            for post in parse_posts(page, len(posts)):
                key = post.pid or (post.author, post.content)
                if key not in seen:
                    seen.add(key)
                    posts.append(post)
                if len(posts) >= max_posts:
                    break
            if len(posts) >= max_posts or not has_next_page(page, summary.tid, number):
                break
        if not posts:
            raise ValueError("贴吧网页未返回可读取的正文或回复")
        return ThreadRecord(
            platform=summary.platform, fid=summary.fid, tid=summary.tid, subject=summary.subject,
            author=posts[0].author, url=summary.url, crawled_at=now_iso(), posts=posts,
        )

    def fetch_image(self, url: str, dest_path: Path, timeout: float = 20.0) -> bool:
        target = urlsplit(url)
        if target.scheme != "https" or target.netloc not in IMAGE_HOSTS:
            return False
        try:
            with requests.get(url, timeout=timeout, stream=True, allow_redirects=False) as response:
                if response.status_code != 200 or not response.headers.get("Content-Type", "").startswith("image/"):
                    return False
                data = bytearray()
                for chunk in response.iter_content(65536):
                    data.extend(chunk)
                    if len(data) > 10 * 1024 * 1024:
                        return False
            if data:
                dest_path.write_bytes(data)
            return bool(data)
        except (OSError, requests.RequestException):
            return False
