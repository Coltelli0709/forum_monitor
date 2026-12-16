"""NGA 平台适配器：把登录脚本（login.py）与爬取脚本（crawler.py）组合成统一接口。"""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path

from backend.platforms.base import LoginStatus, PlatformAdapter, PlatformLoginRequired
from backend.platforms.forum_browser import ForumBrowser
from backend.platforms.nga.crawler import NgaClient
from backend.platforms.nga.login import NgaLoginManager, cookies_look_logged_in
from backend.platforms.nga.parser import NgaError
from backend.platforms.registry import register_adapter


@register_adapter
class NgaAdapter(PlatformAdapter):
    name = "nga"
    display_name = "NGA"

    def __init__(self, settings_store):
        super().__init__(settings_store)
        self._login = NgaLoginManager(settings_store)
        self._active = None
        self._client: NgaClient | None = None
        self._client_options: dict | None = None

    # ---------- 登录 ----------
    def requires_login(self, settings: dict) -> bool:
        return (settings.get("nga") or {}).get("guest_mode") is not True

    def login_status(self) -> LoginStatus:
        return self._login.login_status()

    def start_login(self) -> LoginStatus:
        return self._login.start_login()

    def cancel_login(self):
        self._login.cancel_login()

    @contextmanager
    def scan(self, settings, token, progress):
        client = self._get_client(settings)
        if client.base_url != "https://bbs.nga.cn":
            raise ValueError("仅支持官方 NGA 论坛地址")
        cookies = [] if client.guest else [
            {"name": key, "value": value, "url": client.base_url + "/"}
            for key, value in self._login.saved_cookies().items()
        ]
        browser = ForumBrowser(client.base_url, cookies, token, client.request_delay, progress)
        self._active = client
        client.browser = browser
        try:
            yield
        finally:
            self._active = None
            client.browser = None
            browser.close()

    def logout(self) -> LoginStatus:
        self._client = None
        return self._login.logout()

    # ---------- 客户端 ----------
    def _get_client(self, settings: dict) -> NgaClient:
        if self._active:
            return self._active
        guest = not self.requires_login(settings)
        cookies = {} if guest else self._login.saved_cookies()
        if not guest and not cookies_look_logged_in(cookies):
            raise NgaError("NGA 未登录，请先在控制台唤起登录窗口完成登录", code="not_logged_in")

        nga_cfg = settings.get("nga") or {}
        crawl_cfg = settings.get("crawl") or {}
        base_url = str(nga_cfg.get("base_url") or "https://bbs.nga.cn")
        options = dict(
            base_url=base_url,
            cookies=cookies,
            timeout=float(nga_cfg.get("timeout_seconds") or 15),
            request_delay=float(crawl_cfg.get("request_delay_seconds", 1.0) or 0.0),
            guest=guest,
        )
        if self._client is None or self._client_options != options:
            self._client = NgaClient(**options)
            self._client_options = options
        return self._client

    # ---------- 爬取 ----------
    def list_threads(self, limit: int = 30) -> list:
        settings = self.settings_store.load()
        nga_cfg = settings.get("nga") or {}
        crawl_cfg = settings.get("crawl") or {}
        client = self._get_client(settings)
        try:
            return client.list_threads(
                fid=int(nga_cfg.get("fid", 7)),
                pages=int(crawl_cfg.get("pages_per_scan", 1) or 1),
                limit=int(limit or 30),
            )
        except NgaError as exc:
            if exc.code == "not_logged_in":
                raise PlatformLoginRequired(str(exc)) from exc
            raise

    def fetch_thread(self, summary, max_posts: int = 200, max_pages: int = 50):
        settings = self.settings_store.load()
        nga_cfg = settings.get("nga") or {}
        client = self._get_client(settings)
        return client.fetch_thread(
            summary,
            max_posts=int(nga_cfg.get("max_posts_per_thread", max_posts) or max_posts),
            max_pages=int(nga_cfg.get("max_reply_pages", max_pages) or max_pages),
        )

    def fetch_image(self, url: str, dest_path: Path, timeout: float = 20.0) -> bool:
        try:
            client = self._get_client(self.settings_store.load())
        except Exception:
            return False
        return client.download_image(url, dest_path, timeout=timeout)
