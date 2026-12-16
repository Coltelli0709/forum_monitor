from datetime import datetime
from contextlib import contextmanager
from hashlib import sha256
from urllib.parse import urlsplit

from backend.core.io_utils import now_iso
from backend.core.jobs import Cancellation
from backend.core.models import ImageRef, Post, ThreadRecord, ThreadSummary
from backend.observations.web import SourceError, fetch
from backend.platforms.base import PlatformSourceUnavailable, PlatformLoginRequired
from backend.platforms.sessions import SessionAdapter
from backend.platforms.social import Link, candidate_links, entry_data, links, load_social, social_url


class SocialTopicAdapter(SessionAdapter):
    @contextmanager
    def scan(self, settings, token, progress):
        self.token = token
        self.options = settings[self.name]
        self.cookies = self.scan_cookies(settings)
        try:
            yield
        finally:
            del self.cookies, self.token, self.options

    def _topic_links(self, config, cancel, cookies):
        platform = self.browser_platform
        if platform == "rednote":
            seed = (config.get("entry_url") or "").strip()
            keyword = config.get("keyword", "")
            if seed:
                return keyword, [Link(social_url(seed, platform, "entry"))]
            found, note = candidate_links(keyword, platform, "entry", cancel, cookies)
            if not found:
                raise SourceError(f"没找到可读的小红书笔记。{note}")
            return keyword, found
        space = (config.get("space") or "").strip()
        if not space:
            raise SourceError("请填写要采集的公开 QQ 空间链接或 QQ 号")
        if space.isascii() and space.isdecimal():
            space = f"https://user.qzone.qq.com/{space}"
        try:
            direct = social_url(space, platform, "entry")
        except SourceError:
            entry = social_url(space, platform, "profile")
        else:
            return space, [Link(direct)]
        page = load_social(entry, "a[href*='/blog/'], a[href*='/mood/'], a[href*='/photo/']",
                           lambda page: bool(links(page, platform, "entry")), cancel, cookies)
        desired = {"journal": "blog", "moment": "mood", "album": "photo"}.get(config.get("content_kind"))
        found = [row for row in links(page, platform, "entry") if not desired or f"/{desired}" in urlsplit(row.url).path]
        if not found:
            raise SourceError("该空间没有可读的指定类型条目，可调整类型或填写公开条目链接")
        return entry, found

    def list_threads(self, limit=30):
        config = getattr(self, "options", None) or self.settings_store.load().get(self.name, {})
        try:
            cookies = self.cookies if hasattr(self, "cookies") else self.scan_cookies({self.name: config})
            scope, found = self._topic_links(config, getattr(self, "token", Cancellation()), cookies)
        except SourceError as exc:
            if "登录" in str(exc) or "验证" in str(exc):
                raise PlatformLoginRequired(str(exc)) from exc
            raise PlatformSourceUnavailable(str(exc)) from exc
        result = []
        for row in found[:limit]:
            parts = urlsplit(row.url)
            key = parts.path + parts.query if self.browser_platform == "qzone" else parts.path.rsplit("/", 1)[-1]
            tid = int.from_bytes(sha256(key.encode()).digest()[:6], "big")
            stamp = int(datetime.fromisoformat(row.date).timestamp()) if row.date else 0
            result.append(ThreadSummary(self.name, scope, tid, row.title or "公开条目", postdate=stamp, url=row.url))
        return result

    def fetch_thread(self, summary, max_posts=200, max_pages=50):
        platform = self.browser_platform
        try:
            page = load_social(summary.url, "#detail-desc, #detail-title, .blog_content, .f-info, article",
                               lambda page: bool(entry_data(page, platform).get("has_article_body")),
                               token=getattr(self, "token", None), cookies=getattr(self, "cookies", None),
                               usable_partial=lambda page: bool(entry_data(page, platform)))
            data = entry_data(page, platform)
        except SourceError as exc:
            if "登录" in str(exc) or "验证" in str(exc):
                raise PlatformLoginRequired(str(exc)) from exc
            raise PlatformSourceUnavailable(str(exc)) from exc
        options = getattr(self, "options", None) or self.settings_store.load().get(self.name, {})
        kind = options.get("content_kind", "all")
        prune_reason = "笔记类型与来源选项不符或未明确标注" if platform == "rednote" and kind in {"video", "photo"} and data["kind"] != kind else ""
        stamp = int(datetime.fromisoformat(data["date"]).timestamp()) if data["date"] else summary.postdate
        posts = [Post(lou=0, author=data["author"], content=data["content"], postdate=stamp,
                      images=[ImageRef(url) for url in data["images"]])]
        posts.extend(Post(lou=i, content=text) for i, text in enumerate(data["replies"][:max_posts - 1], 1))
        return ThreadRecord(self.name, summary.fid, summary.tid, data["title"], data["author"], stamp,
                            summary.url, now_iso(), posts, prune_reason=prune_reason)

    def fetch_image(self, url, dest_path, timeout=20):
        try:
            page = fetch(url, image=True)
            if not page.content_type.startswith("image/"):
                return False
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            dest_path.write_bytes(page.content)
            return True
        except (SourceError, OSError):
            return False
