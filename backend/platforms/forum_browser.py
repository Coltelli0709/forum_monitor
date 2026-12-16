"""One isolated browser per scan. Keep the same session from board to replies."""
from contextlib import ExitStack
from time import monotonic
from urllib.parse import urlsplit

from backend.platforms.base import PlatformLoginRequired, PlatformSourceUnavailable, PlatformTemporaryError
from backend.platforms.browser import launch


class ForumBrowser:
    def __init__(self, origin, cookies, token, delay, progress, *, visible=False):
        self.origin = origin
        self.cookies = cookies
        self.token = token
        self.delay = delay
        self.progress = progress
        self.visible = visible
        self.stack = ExitStack()
        self.page = None
        self.last = 0

    def close(self):
        self.stack.close()

    def _open(self):
        from playwright.sync_api import sync_playwright

        pw = self.stack.enter_context(sync_playwright())
        try:
            browser = launch(pw, headless=not self.visible)
        except RuntimeError as exc:
            raise PlatformSourceUnavailable(str(exc)) from exc
        self.stack.callback(browser.close)
        context = browser.new_context(locale="zh-CN", accept_downloads=False)
        if self.cookies:
            context.add_cookies(self.cookies)
        self.page = context.new_page()
        if self.origin == "https://bbs.nga.cn":
            self.page.goto(self.origin + "/", wait_until="domcontentloaded", timeout=15000)

    def read(self, path, selector):
        from playwright.sync_api import Error, TimeoutError as BrowserTimeout

        self.token.event.wait(max(0, self.last + self.delay - monotonic()))
        self.token.check()
        try:
            if self.page is None:
                self._open()
            page = self.page
            response = page.goto(self.origin + path, wait_until="commit", timeout=15000)
            deadline = monotonic() + 21
            verifying = False
            title = ""
            while monotonic() < deadline:
                self.token.check()
                page.wait_for_timeout(300)
                try:
                    title = page.title().strip()
                    if "安全验证" in title or "验证码" in title:
                        if not self.visible:
                            raise PlatformLoginRequired("站点要求安全验证，请关闭免登录并在弹窗中完成验证")
                        if not verifying:
                            verifying = True
                            self.progress("请在贴吧窗口中完成站点验证，完成后将自动继续")
                            deadline = monotonic() + 180
                        continue
                    if title in {"未登录", "请登录", "需要登录"}:
                        raise PlatformLoginRequired("当前页面要求登录，请关闭免登录后重试，或选择其他版块")
                    if urlsplit(page.url).hostname != urlsplit(self.origin).hostname:
                        continue
                    if page.locator(selector).count():
                        page.wait_for_timeout(350)
                        self.last = monotonic()
                        return page.content()
                except Error:
                    if page.is_closed():
                        raise PlatformSourceUnavailable("采集窗口已关闭")
            status = response.status if response else "未知"
            if not verifying and status in {502,503,504}:
                raise PlatformTemporaryError(f"论坛服务暂不可用（HTTP {status}）")
            reason = "站点验证超时" if verifying else f"没有读到帖子，页面提示「{title[:60]}」(HTTP {status})"
            raise PlatformSourceUnavailable(reason + "。请检查来源或重新登录")
        except Error as exc:
            self.token.check()
            transient = ("ERR_INTERNET_DISCONNECTED","ERR_NAME_NOT_RESOLVED","ERR_NETWORK_CHANGED",
                         "ERR_CONNECTION_RESET","ERR_TIMED_OUT","ERR_CONNECTION_TIMED_OUT")
            closed = self.page is not None and self.page.is_closed()
            if not closed and (isinstance(exc, BrowserTimeout) or any(code in str(exc) for code in transient)):
                raise PlatformTemporaryError("论坛请求超时或网络暂时中断") from exc
            raise PlatformSourceUnavailable("论坛页面加载失败或窗口已关闭，请检查网络后重试") from exc
