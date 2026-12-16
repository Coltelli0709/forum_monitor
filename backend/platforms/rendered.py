"""Render known public sites in an isolated browser context."""
from ipaddress import ip_address
from html import escape
import socket
from threading import BoundedSemaphore
from urllib.parse import urlsplit

from backend.platforms.browser import launch
from backend.core.jobs import Cancellation
from backend.observations.web import Page, SourceError, public_url, same_site

OFFICIAL = ("szse.cn", "sse.com.cn", "icbc-ltd.com", "pingan.com", "byd.com", "bydglobal.com", "catl.com", "huawei.com")
SOCIAL = ("xiaohongshu.com", "douyin.com", "iesdouyin.com", "weibo.com", "weibo.cn", "qzone.qq.com")
ASSETS = ("xhscdn.com", "xhsimg.com", "douyinpic.com", "douyincdn.com", "dstatic.com", "sinaimg.cn", "sinajs.cn", "weibocdn.com", "gtimg.cn", "static.szse.cn")
BROWSERS = BoundedSemaphore(3)


def is_renderable(url: str) -> bool:
    return any(same_site(url, "https://" + host) for host in (*OFFICIAL, *SOCIAL))


def _allowed(url: str, origin: str, checked: dict) -> bool:
    try:
        parsed = urlsplit(public_url(url))
    except SourceError:
        return False
    if not (same_site(url, origin) or any(same_site(url, "https://" + host) for host in (*ASSETS, *SOCIAL, *OFFICIAL))):
        return False
    host = parsed.hostname
    if host not in checked:
        try:
            addresses = [ip_address(entry[4][0]) for entry in socket.getaddrinfo(host, parsed.port or 443, type=socket.SOCK_STREAM)]
            checked[host] = bool(addresses) and all(address.is_global and not address.is_multicast for address in addresses)
        except OSError:
            checked[host] = False
    return checked[host]


def render_page(url: str, selector: str = "", cancel: Cancellation | None = None, cookies: list | None = None,
                activate_label: str = "", news_dates: tuple[str, str] | None = None) -> Page:
    token = cancel or Cancellation()
    while not BROWSERS.acquire(timeout=.2):
        token.check()
    try:
        return _render_page(url, selector, token, cookies, activate_label, news_dates)
    finally:
        BROWSERS.release()


def _byd_cards(page, dates, token, timeout_error):
    start, end = dates
    cards = page.locator(".news-list-layout .news-item")
    html, detail = [], {}
    for index in range(min(12, cards.count())):
        token.check()
        card = cards.nth(index)
        published = card.locator(".news-date").text_content(timeout=800).strip()
        title = (card.get_attribute("aria-label", timeout=800) or "").strip()
        if not title or not start <= published <= end:
            continue
        popup = None
        try:
            with page.expect_popup(timeout=2200) as event:
                card.click(timeout=1300)
            popup = event.value
            popup.wait_for_url("**/cn/news/**", wait_until="domcontentloaded", timeout=3500)
            if not same_site(popup.url, page.url):
                continue
            target = popup.url
            html.append(f'<li><a href="{escape(target, quote=True)}">{escape(title)}</a><time datetime="{escape(published)}"></time></li>')
            detail[target] = popup.content().encode()[:2_000_000]
        except timeout_error:
            continue
        finally:
            if popup is not None:
                popup.close()
    return html, detail


def _render_page(url, selector, token, cookies, activate_label, news_dates):
    from playwright.sync_api import Error, TimeoutError, sync_playwright

    url = public_url(url)
    if not is_renderable(url):
        raise SourceError("该站点仅支持普通 HTTP 读取")
    token.check()
    checked = {}
    if not _allowed(url, url, checked):
        raise SourceError("该地址未指向可访问的公开站点")
    try:
        with sync_playwright() as pw:
            browser = launch(pw, headless=True, args=["--disable-background-networking", "--no-proxy-server"])
            try:
                context = browser.new_context(locale="zh-CN", service_workers="block", accept_downloads=False)
                if cookies:
                    context.add_cookies(cookies)

                def guard(route):
                    request = route.request
                    if (token.event.is_set() or request.method not in {"GET", "HEAD", "POST"}
                            or request.resource_type in {"image", "font", "media"}
                            or not _allowed(request.url, url, checked)):
                        route.abort()
                    else:
                        route.continue_()

                context.route("**/*", guard)
                page = context.new_page()
                response = page.goto(url, wait_until="domcontentloaded", timeout=8000)
                token.check()
                if response and response.status in {401, 403} and cookies:
                    raise SourceError("站点要求登录或验证，或当前账号不具备访问权限")
                if response and response.status >= 400:
                    raise SourceError(f"浏览器返回 HTTP {response.status}")
                if "website-login/error" in page.url:
                    raise SourceError("站点限制当前网络访问，请检查平台页面提示")
                if activate_label:
                    try:
                        page.get_by_text(activate_label, exact=True).first.click(timeout=850)
                    except TimeoutError:
                        pass
                if selector:
                    for _ in range(10):
                        token.check()
                        try:
                            page.locator(selector).first.wait_for(state="attached", timeout=550)
                            break
                        except TimeoutError:
                            continue
                if cookies and selector:
                    page.wait_for_timeout(750)
                contents = [page.content()]
                related = {}
                if news_dates and same_site(url, "https://bydglobal.com") and urlsplit(url).path.rstrip("/") == "/cn/news":
                    anchors, related = _byd_cards(page, news_dates, token, TimeoutError)
                    contents.insert(0, "<ul>" + "".join(anchors) + "</ul>")
                for frame in page.frames[1:5]:
                    if frame.url.startswith("https://") and _allowed(frame.url, url, checked):
                        try:
                            contents.append(frame.content())
                        except Error:
                            continue
                token.check()
                return Page(page.url, "\n".join(contents).encode()[:4_000_000], "text/html; charset=utf-8", related)
            finally:
                browser.close()
    except (Error, RuntimeError) as exc:
        if isinstance(exc, SourceError):
            raise
        token.check()
        raise SourceError("无头浏览器未能读取该页面，请检查本机 Edge、网络或站点访问限制") from exc
