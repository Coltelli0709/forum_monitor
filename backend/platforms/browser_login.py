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
from pathlib import Path
from typing import Callable

from backend.core.io_utils import write_json
from backend.platforms.base import LoginStatus


class InteractiveCookieLogin:
    def __init__(
        self,
        platform: str,
        login_url: str,
        cookies_path: Path,
        cookie_validator: Callable[[list[dict]], bool],
        cookie_dump_filter: Callable[[list[dict]], dict] | None = None,
        timeout_seconds: int = 300,
        poll_interval: float = 1.5,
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
    def start(self) -> LoginStatus:
        with self._lock:
            if self.is_alive():
                return self.snapshot()
            self._cancel.clear()
            self._set_status(state="pending", logged_in=False, message="请在浏览器窗口中完成登录…")
            self._thread = threading.Thread(target=self._run, name=f"login-{self.platform}", daemon=True)
            self._thread.start()
            return self.snapshot()

    def cancel(self) -> None:
        with self._lock:
            self._cancel.set()
            self._set_status(state="idle", logged_in=False, message="已取消登录")

    # ---------- 后台线程 ----------
    def _run(self) -> None:
        try:
            from playwright.sync_api import sync_playwright
        except Exception as exc:  # Playwright 未安装
            self._set_status(
                state="failed",
                logged_in=False,
                message=(
                    f"未安装 Playwright 或启动失败：{exc}。"
                    "请执行：pip install playwright && python -m playwright install chromium"
                ),
            )
            return

        try:
            with sync_playwright() as pw:
                options = {"headless": False}
                if not Path(pw.chromium.executable_path).is_file():
                    options["channel"] = "msedge"
                browser = pw.chromium.launch(**options)
                try:
                    context = browser.new_context(viewport={"width": 1280, "height": 900})
                    page = context.new_page()
                    try:
                        page.goto(self.login_url, wait_until="domcontentloaded", timeout=15000)
                    except Exception:
                        # 页面加载超时不阻塞登录态轮询（用户仍可在窗口里操作）
                        pass

                    deadline = time.monotonic() + self.timeout_seconds
                    while time.monotonic() < deadline and not self._cancel.is_set():
                        if not browser.is_connected() or not context.pages:
                            raise RuntimeError("登录窗口已关闭")
                        cookies = context.cookies([self.login_url])
                        if self.cookie_validator(cookies):
                            with self._lock:
                                if self._cancel.is_set():
                                    return
                                write_json(self.cookies_path, self.cookie_dump_filter(cookies))
                                self._set_status(state="success", logged_in=True, message="登录成功，登录态已保存")
                            return
                        self._cancel.wait(self.poll_interval)

                    if self._cancel.is_set():
                        self._set_status(state="idle", logged_in=False, message="已取消登录")
                    else:
                        self._set_status(state="failed", logged_in=False, message="登录超时，请重试")
                finally:
                    try:
                            browser.close()
                    except Exception:
                        pass
        except Exception as exc:
            with self._lock:
                if not self._cancel.is_set():
                    self._set_status(state="failed", logged_in=False, message=f"登录过程出错：{exc}")
