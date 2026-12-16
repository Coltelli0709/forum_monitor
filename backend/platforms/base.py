"""平台适配器抽象：爬取引擎只依赖这里的接口，不依赖任何具体平台。

解耦点：
- 登录（start_login / login_status / logout）与爬取（list_threads / fetch_thread）
  由各平台脚本各自实现，可完全替换；
- 持续爬取与剪枝（crawler/engine.py + cleaning/pipeline.py + ocr + output）
  不感知平台，只调用本接口。
"""
from __future__ import annotations

from contextlib import contextmanager
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from backend.core.models import ThreadRecord, ThreadSummary


class PlatformSourceUnavailable(RuntimeError):
    """当前来源需要调整后才能继续采集。"""


class PlatformTemporaryError(PlatformSourceUnavailable):
    """Transient network failure. Permission and verification challenges never use this path."""


class PlatformLoginRequired(PlatformSourceUnavailable):
    """当前采集需要获得平台登录权限。"""


@dataclass
class LoginStatus:
    platform: str
    logged_in: bool = False
    state: str = "idle"  # idle | pending | success | failed | timeout
    message: str = ""
    updated_at: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class PlatformAdapter(ABC):
    name: str = ""
    display_name: str = ""

    def __init__(self, settings_store: Any):
        self.settings_store = settings_store

    # ---------- 登录 ----------
    def requires_login(self, settings: dict) -> bool:
        """当前采集配置是否要求平台登录。"""
        return True

    @abstractmethod
    def login_status(self) -> LoginStatus:
        """当前登录态（不阻塞）。"""

    @abstractmethod
    def start_login(self) -> LoginStatus:
        """异步启动交互登录（例如唤起浏览器窗口），立即返回 pending 状态。"""

    @abstractmethod
    def logout(self) -> LoginStatus:
        """清除本地登录态。"""

    def cancel_login(self):
        """Only cancel a pending interactive window, never discard a saved session."""

    @contextmanager
    def scan(self, settings, token, progress):
        yield

    # ---------- 爬取 ----------
    @abstractmethod
    def list_threads(self, limit: int = 30) -> list[ThreadSummary]:
        """拉取最新的帖子摘要列表（用于剪枝预过滤）。"""

    @abstractmethod
    def fetch_thread(self, summary: ThreadSummary, max_posts: int = 200, max_pages: int = 50) -> ThreadRecord:
        """抓取单个帖子全文（含图片链接引用）。"""

    @abstractmethod
    def fetch_image(self, url: str, dest_path: Path, timeout: float = 20.0) -> bool:
        """下载图片到 dest_path，成功返回 True。"""
