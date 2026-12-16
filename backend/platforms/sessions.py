"""Platform-scoped browser sessions shared by topic and account jobs."""
import time

from backend.core.io_utils import read_json
from backend.platforms.base import LoginStatus, PlatformAdapter
from backend.platforms.browser_login import InteractiveCookieLogin

SITES = {
    "rednote": ("https://www.xiaohongshu.com/explore", "xiaohongshu.com", {"web_session"}),
    "qzone": ("https://qzone.qq.com/", "qzone.qq.com", {"p_skey"}),
    "tieba": ("https://tieba.baidu.com/", "baidu.com", {"BDUSS"}),
    "douyin": ("https://www.douyin.com/", "douyin.com", {"sessionid"}),
    "weibo": ("https://weibo.com/", "weibo.com", {"SUB", "SSOLoginState"}),
}


def cookie_path(settings, platform):
    return settings.auth_dir / platform / "browser-cookies.json"


def valid_rows(rows, platform):
    _, root, required = SITES[platform]
    if not isinstance(rows, list):
        return []
    current = []
    for row in rows:
        if not isinstance(row, dict) or not row.get("value"):
            continue
        host = str(row.get("domain", "")).lstrip(".").lower()
        expiry = row.get("expires", -1)
        if not isinstance(expiry, (int, float)) or (expiry != -1 and expiry <= time.time()):
            continue
        if host == root or host.endswith("." + root) or (platform == "qzone" and host == "qq.com"):
            current.append(row)
    return current if required.issubset({row.get("name") for row in current}) else []


def cookies_for(settings, platform):
    return valid_rows(read_json(cookie_path(settings, platform), default=[]), platform)


def session_for(settings, platform, name=None):
    return InteractiveCookieLogin(
        name or platform, SITES[platform][0], cookie_path(settings, platform),
        lambda rows: bool(valid_rows(rows, platform)), lambda rows: valid_rows(rows, platform),
    )


class SessionAdapter(PlatformAdapter):
    browser_platform = ""

    def __init__(self, settings_store):
        super().__init__(settings_store)
        self.session = session_for(settings_store, self.browser_platform, self.name)

    def requires_login(self, settings):
        config = settings.get(self.name, {})
        return not config.get("guest_mode", False) and not (self.name == "tieba" and config.get("source_mode") == "example")

    def login_status(self):
        status = self.session.snapshot()
        if status.state in {"pending", "failed"}:
            return status
        if cookies_for(self.settings_store, self.browser_platform):
            return LoginStatus(self.name, logged_in=True, state="success", message="已保存本机会话")
        return LoginStatus(self.name, state="idle", message="开始采集时可自动打开登录窗口")

    def start_login(self):
        return self.session.start()

    def cancel_login(self):
        self.session.cancel_pending()

    def logout(self):
        self.session.cancel()
        cookie_path(self.settings_store, self.browser_platform).unlink(missing_ok=True)
        return self.login_status()

    def scan_cookies(self, settings):
        return cookies_for(self.settings_store, self.browser_platform) if self.requires_login(settings) else []
