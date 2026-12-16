"""NGA 登录：Playwright 唤起真实 Chromium 窗口，用户手动登录（账号密码/扫码），
后台轮询 Cookie 判断登录成功，并把登录态保存到 config/auth/nga/。

与爬取脚本解耦：爬取只需要读 cookies.json，不需要浏览器在跑。
"""
from __future__ import annotations

import shutil
import time
from pathlib import Path
from typing import Any

from backend.core.io_utils import read_json
from backend.platforms.base import LoginStatus
from backend.platforms.browser_login import InteractiveCookieLogin

NGA_UID_COOKIE = "ngaPassportUid"
NGA_CID_COOKIE = "ngaPassportCid"
NGA_EXTRA_COOKIES = {NGA_UID_COOKIE, NGA_CID_COOKIE, "ngaPassportUrlencodedUname"}


def cookies_look_logged_in(cookies: Any) -> bool:
    """判断 Cookie 是否表示已登录。cookies 可以是 Playwright 的 cookie 列表或 name->value 字典。"""
    if isinstance(cookies, dict):
        pairs = [(str(k), str(v)) for k, v in cookies.items()]
    else:
        pairs = [
            (str(c.get("name", "")), str(c.get("value", "")))
            for c in (cookies or [])
            if isinstance(c, dict)
        ]
    uid = next((v for k, v in pairs if k == NGA_UID_COOKIE), "")
    has_cid = any(k == NGA_CID_COOKIE and v.strip() for k, v in pairs)
    return uid.isdecimal() and int(uid) > 0 and has_cid


def _dump_nga_cookies(cookies: list[dict]) -> dict:
    """只保存爬取需要的 NGA 登录 Cookie（name -> value）。"""
    result: dict[str, str] = {}
    for cookie in cookies or []:
        if not isinstance(cookie, dict):
            continue
        name = str(cookie.get("name", ""))
        value = cookie.get("value")
        if name in NGA_EXTRA_COOKIES and value not in (None, ""):
            result[name] = str(value)
    expiries = [row["expires"] for row in cookies if row.get("name") in {NGA_UID_COOKIE, NGA_CID_COOKIE}
                and row.get("expires", -1) > 0]
    if expiries:
        result["_expires"] = str(min(expiries))
    return result


class NgaLoginManager:
    def __init__(self, settings_store):
        self.settings_store = settings_store
        self.auth_dir: Path = settings_store.auth_dir / "nga"
        self.storage_state_path = self.auth_dir / "storage_state.json"
        self.cookies_path = self.auth_dir / "cookies.json"
        self.profile_dir = self.auth_dir / "profile"

        settings = settings_store.load()
        nga_cfg = settings.get("nga") or {}
        login_url = str(nga_cfg.get("login_url") or "https://bbs.nga.cn/")
        timeout_seconds = int(nga_cfg.get("login_timeout_seconds") or 300)

        self._job = InteractiveCookieLogin(
            platform="nga",
            login_url=login_url,
            cookies_path=self.cookies_path,
            cookie_validator=cookies_look_logged_in,
            cookie_dump_filter=_dump_nga_cookies,
            timeout_seconds=timeout_seconds,
        )

    def saved_cookies(self) -> dict:
        data = read_json(self.cookies_path, default={})
        if not isinstance(data, dict):
            return {}
        try:
            if "_expires" in data and float(data["_expires"]) <= time.time():
                return {}
        except (TypeError, ValueError):
            return {}
        return {name: value for name, value in data.items() if name in NGA_EXTRA_COOKIES}

    def login_status(self) -> LoginStatus:
        snapshot = self._job.snapshot()
        if snapshot.state == "pending" and self._job.is_alive():
            return snapshot
        if snapshot.state in ("failed", "timeout"):
            return snapshot
        if cookies_look_logged_in(self.saved_cookies()):
            return LoginStatus(
                platform="nga",
                logged_in=True,
                state="success",
                message="已保存本机会话，采集时核验",
                updated_at=snapshot.updated_at,
            )
        return LoginStatus(
            platform="nga",
            logged_in=False,
            state="idle",
            message="点击开始爬取将自动打开登录面板",
            updated_at=snapshot.updated_at,
        )

    def start_login(self) -> LoginStatus:
        return self._job.start()

    def cancel_login(self):
        self._job.cancel_pending()

    def logout(self) -> LoginStatus:
        self._job.cancel()
        for path in (self.cookies_path, self.storage_state_path):
            path.unlink(missing_ok=True)
        if self.profile_dir.exists():
            shutil.rmtree(self.profile_dir, ignore_errors=True)
        return LoginStatus(
            platform="nga",
            logged_in=False,
            state="idle",
            message="已退出登录",
            updated_at=time.time(),
        )
