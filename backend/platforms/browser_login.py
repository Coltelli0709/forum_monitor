"""通用的「唤起窗口 → 轮询登录态 → 持久化 Cookie」交互登录任务，与具体平台无关。

平台只需提供：
- login_url：登录入口页（会打开一个真实的 Chromium 窗口，用户手动登录）；
- cookie_validator(cookies) -> bool：判断当前浏览器 Cookie 是否代表已登录；
- cookie_dump_filter(cookies) -> dict：挑选出爬取脚本需要的 name -> value 映射。
"""
from __future__ import annotations

import threading
import time
from dataclasses import asdict
from urllib.parse import urlsplit
from pathlib import Path
from typing import Callable

from backend.core.io_utils import write_json
from backend.platforms.browser import launch
from backend.platforms.base import LoginStatus


class InteractiveCookieLogin:
    def __init__(
        self,
        platform: str,
        login_url: str,
        cookies_path: Path,
        cookie_validator: Callable[[list[dict]], bool],
        cookie_dump_filter: Callable[[list[dict]], dict | list] | None = None,
        timeout_seconds: int = 300,
        poll_interval: float = 0.6,
    ):
        self.platform = platform
        self.login_url = login_url
        self.cookies_path = Path(cookies_path)
        self.cookie_validator = cookie_validator
        self.cookie_dump_filter = cookie_dump_filter or (
            lambda cookies: {c.get("name", ""): c.get("value", "") for c in cookies if c.get("name")}
        )
        self.timeout_seconds = max(10, int(timeout_seconds))
        self.poll_interval = poll_interval
        self._status = LoginStatus(platform=platform, state="idle", updated_at=time.time())
        self._lock = threading.RLock()
        self._thread: threading.Thread | None = None
        self._cancel = threading.Event()

    # ---------- 状态 ----------
    def snapshot(self) -> LoginStatus:
        with self._lock:
            return LoginStatus(**asdict(self._status))

    def _set_status(self, **kwargs) -> LoginStatus:
        with self._lock:
            for key, value in kwargs.items():
                setattr(self._status, key, value)
            self._status.updated_at = time.time()
            return LoginStatus(**asdict(self._status))

    def is_alive(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    # ---------- 控制 ----------
    def cancel_pending(self):
        with self._lock:
            if self._status.state == "pending":
                self.cancel()

    def start(self) -> LoginStatus:
        with self._lock:
            if self.is_alive() and not self._cancel.is_set() and self._status.state == "pending":
                return self.snapshot()
            self._cancel = threading.Event()
            self._set_status(state="pending", logged_in=False, message="请在浏览器窗口中完成登录…")
            self._thread = threading.Thread(target=self._run, args=(self._cancel,), name=f"login-{self.platform}", daemon=True)
            self._thread.start()
            return self.snapshot()

    def cancel(self) -> None:
        with self._lock:
            self._cancel.set()
            self._set_status(state="idle", logged_in=False, message="已取消登录")

    # ---------- 后台线程 ----------
    def _run(self, cancelled) -> None:
        try:
            from playwright.sync_api import sync_playwright, Error
            with sync_playwright() as pw:
                browser = launch(pw, headless=False)
                try:
                    if cancelled.is_set():
                        return
                    context = browser.new_context(locale="zh-CN", no_viewport=True, accept_downloads=False)
                    page = context.new_page()
                    page.goto(self.login_url, wait_until="commit", timeout=18000)
                    with self._lock:
                        if cancelled.is_set():
                            return
                        self._set_status(message="已打开平台窗口，请完成登录或验证，成功后自动继续")
                    deadline = time.monotonic() + self.timeout_seconds
                    clicked = False
                    while time.monotonic() < deadline:
                        if cancelled.is_set():
                            return
                        if not browser.is_connected() or not context.pages:
                            raise RuntimeError("登录窗口已关闭，点击开始可重试")
                        current = context.pages[-1]
                        try:
                            host = urlsplit(current.url).hostname
                            title = current.title()
                            if title == "安全限制" and "当前网络存在风险" in current.locator("body").inner_text(timeout=1000):
                                raise RuntimeError("站点提示当前网络存在风险，请检查网络后重试")
                            if not clicked and host == urlsplit(self.login_url).hostname:
                                selector = {"nga": 'a[title="登录"]', "tieba": "a.u_login, .u_login a",
                                            "douyin": '[data-e2e="live-login"]', "xiaohongshu": ".login-btn"}.get(self.platform)
                                if selector:
                                    button = current.locator(selector).first
                                    if button.is_visible():
                                        button.click(timeout=1200)
                                        clicked = True
                                        with self._lock:
                                            if not cancelled.is_set():
                                                self._set_status(message="已打开登录面板，完成登录后自动继续")
                            cookies = context.cookies([self.login_url])
                            if self.cookie_validator(cookies):
                                if self.platform == "xiaohongshu" and not current.locator(
                                        '.user.side-bar-component, .side-bar a[href*="/user/profile/"], .user.avatar, .user .avatar').count():
                                    if "/login" in current.url or current.locator(".login-container, .login-modal, .login-btn").first.is_visible():
                                        cancelled.wait(self.poll_interval)
                                        continue
                                with self._lock:
                                    if cancelled.is_set():
                                        return
                                    write_json(self.cookies_path, self.cookie_dump_filter(cookies))
                                    self._set_status(state="success", logged_in=True, message="登录成功，已保存本机会话")
                                return
                        except Error:
                            if not browser.is_connected() or not context.pages:
                                raise RuntimeError("登录窗口已关闭，点击开始可重试")
                        cancelled.wait(self.poll_interval)
                    raise RuntimeError("登录超时，请重新开始")
                finally:
                    try:
                        browser.close()
                    except Error:
                        pass
        except Exception as exc:
            with self._lock:
                if not cancelled.is_set():
                    reason = str(exc).splitlines()[0][:170]
                    self._set_status(state="failed", logged_in=False, message=f"登录未完成：{reason}")
