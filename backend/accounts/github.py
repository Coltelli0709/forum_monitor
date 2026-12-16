"""从 GitHub 读取指定账号的公开主页摘要。"""
from __future__ import annotations

import re

import requests

HANDLE = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?\Z")


class ProfileLookupError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def read_public_profile(handle: str) -> dict:
    if not HANDLE.fullmatch(handle):
        raise ProfileLookupError(400, "GitHub 用户名格式无效")

    try:
        response = requests.get(
            f"https://api.github.com/users/{handle}",
            headers={"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"},
            timeout=(4, 8),
            allow_redirects=False,
        )
        if response.status_code == 404:
            raise ProfileLookupError(404, "GitHub 找不到这个公开账号")
        if response.status_code in {403, 429}:
            raise ProfileLookupError(503, "GitHub 暂时限制了查询，请稍后重试")
        if not response.ok or response.is_redirect:
            raise ProfileLookupError(502, "GitHub 主页暂时无法读取")
        data = response.json()
        if not isinstance(data, dict) or not isinstance(data.get("login"), str) or not HANDLE.fullmatch(data["login"]):
            raise ProfileLookupError(502, "GitHub 返回的主页资料格式异常")
    except (requests.RequestException, ValueError) as exc:
        raise ProfileLookupError(502, "连接 GitHub 失败，请稍后重试") from exc

    login = data["login"]
    return {
        "handle": login,
        "name": data.get("name") or login,
        "bio": data.get("bio") or "",
        "url": f"https://github.com/{login}",
        "stats": [
            {"label": "公开仓库", "value": data.get("public_repos", 0)},
            {"label": "关注者", "value": data.get("followers", 0)},
            {"label": "正在关注", "value": data.get("following", 0)},
        ],
        "source": "GitHub 公开资料",
    }
