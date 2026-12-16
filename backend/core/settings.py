"""设置存储：config/default.json（默认值） + config/settings.json（用户覆盖）。

storage_root 支持相对路径（相对项目根目录）或绝对路径（例如 D:\\monitor_storage）。
"""
from __future__ import annotations

import copy
import os
import re
import tempfile
import threading
from pathlib import Path
from typing import Any

from backend.core.io_utils import read_json, write_json
from backend.platforms.options import validate_source_options

ROOT = Path(os.environ.get("MONITOR_RESOURCE_DIR") or Path(__file__).resolve().parents[2])
PROJECT_ROOT = ROOT
DEFAULT_SETTINGS_FILENAME = "default.json"
SETTINGS_FILENAME = "settings.json"


def deep_merge(base: dict, patch: dict) -> dict:
    """递归合并：dict 合并，list/标量整体替换。"""
    result = copy.deepcopy(base) if isinstance(base, dict) else {}
    for key, value in (patch or {}).items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def validate_appearance(appearance: Any) -> None:
    if not isinstance(appearance, dict):
        raise ValueError("外观设置必须是对象")
    for key in ("background", "primary", "secondary"):
        if key in appearance:
            color = appearance[key]
            if not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
                raise ValueError(f"appearance.{key} 必须是 #RRGGBB 颜色")
    if "font_size_px" in appearance:
        size = appearance["font_size_px"]
        if not _is_int(size) or not 12 <= size <= 24:
            raise ValueError("字号需为 12–24 之间的整数像素")
    if "corner_style" in appearance and appearance["corner_style"] not in ("rounded", "square"):
        raise ValueError("组件边角需选择圆润或方正")
    if "control_height_ratio" in appearance:
        ratio = appearance["control_height_ratio"]
        if not _is_number(ratio) or not 1 <= ratio <= 3:
            raise ValueError("组件高度需为字号的 1.0–3.0 倍")


def validate_settings_patch(patch: Any) -> None:
    """校验前端提交的设置补丁，非法时抛 ValueError。"""
    if not isinstance(patch, dict):
        raise ValueError("设置补丁必须是 JSON 对象")
    validate_source_options(patch)
    if "appearance" in patch:
        validate_appearance(patch["appearance"])

    if "storage_root" in patch:
        value = patch["storage_root"]
        if not isinstance(value, str) or not value.strip():
            raise ValueError("storage_root 必须是非空字符串")

    if "server" in patch:
        server = patch["server"]
        if not isinstance(server, dict):
            raise ValueError("server 必须是对象")
        if "host" in server and (not isinstance(server["host"], str) or not server["host"].strip()):
            raise ValueError("server.host 必须是非空字符串")
        if "port" in server and (not _is_int(server["port"]) or not 1 <= server["port"] <= 65535):
            raise ValueError("server.port 必须是 1-65535 的整数")

    if "platforms" in patch:
        platforms = patch["platforms"]
        if not isinstance(platforms, dict):
            raise ValueError("platforms 必须是对象")
        if "enabled" in platforms:
            enabled = platforms["enabled"]
            if not isinstance(enabled, list) or not all(isinstance(x, str) and x.strip() for x in enabled):
                raise ValueError("platforms.enabled 必须是字符串列表")

    if "crawl" in patch:
        crawl = patch["crawl"]
        if not isinstance(crawl, dict):
            raise ValueError("crawl 必须是对象")
        if "interval_seconds" in crawl and (
            not _is_number(crawl["interval_seconds"]) or not 5 <= float(crawl["interval_seconds"]) <= 86400
        ):
            raise ValueError("crawl.interval_seconds 需在 5-86400 之间")
        if "max_threads_per_cycle" in crawl and (
            not _is_int(crawl["max_threads_per_cycle"]) or not 1 <= crawl["max_threads_per_cycle"] <= 500
        ):
            raise ValueError("crawl.max_threads_per_cycle 需为 1-500 的整数")
        if "pages_per_scan" in crawl and (
            not _is_int(crawl["pages_per_scan"]) or not 1 <= crawl["pages_per_scan"] <= 20
        ):
            raise ValueError("crawl.pages_per_scan 需为 1-20 的整数")
        if "request_delay_seconds" in crawl and (
            not _is_number(crawl["request_delay_seconds"]) or not 0 <= float(crawl["request_delay_seconds"]) <= 60
        ):
            raise ValueError("crawl.request_delay_seconds 需在 0-60 之间")

    if "filters" in patch:
        filters = patch["filters"]
        if not isinstance(filters, dict):
            raise ValueError("filters 必须是对象")
        if "enabled" in filters and not isinstance(filters["enabled"], bool):
            raise ValueError("filters.enabled 必须是布尔值")
        if "pruned_title_link_only" in filters and not isinstance(filters["pruned_title_link_only"], bool):
            raise ValueError("filters.pruned_title_link_only 必须是布尔值")
        if "min_keyword_hits" in filters and (
            not _is_int(filters["min_keyword_hits"]) or not 1 <= filters["min_keyword_hits"] <= 100
        ):
            raise ValueError("filters.min_keyword_hits 需为 1-100 的整数")
        if "skip_keywords" in filters:
            keywords = filters["skip_keywords"]
            if not isinstance(keywords, list) or not all(isinstance(k, str) for k in keywords):
                raise ValueError("filters.skip_keywords 必须是字符串列表")

    if "ocr" in patch:
        ocr = patch["ocr"]
        if not isinstance(ocr, dict):
            raise ValueError("ocr 必须是对象")
        if "enabled" in ocr and not isinstance(ocr["enabled"], bool):
            raise ValueError("ocr.enabled 必须是布尔值")
        if "max_images_per_thread" in ocr and (
            not _is_int(ocr["max_images_per_thread"]) or not 0 <= ocr["max_images_per_thread"] <= 100
        ):
            raise ValueError("ocr.max_images_per_thread 需为 0-100 的整数")

    if "nga" in patch:
        nga = patch["nga"]
        if not isinstance(nga, dict):
            raise ValueError("nga 必须是对象")
        if "guest_mode" in nga and not isinstance(nga["guest_mode"], bool):
            raise ValueError("nga.guest_mode 必须是布尔值")
        if "fid" in nga and not _is_int(nga["fid"]):
            raise ValueError("nga.fid 必须是整数")
        if "max_posts_per_thread" in nga and (
            not _is_int(nga["max_posts_per_thread"]) or not 1 <= nga["max_posts_per_thread"] <= 2000
        ):
            raise ValueError("nga.max_posts_per_thread 需为 1-2000 的整数")
        for key in ("max_pages_per_thread", "max_reply_pages"):
            if key in nga and (not _is_int(nga[key]) or not 1 <= nga[key] <= 50):
                raise ValueError(f"nga.{key} 需为 1-50 的整数")


class SettingsStore:
    def __init__(self, root: Path | str | None = None):
        resource_root = Path(root) if root is not None else ROOT
        self.root = Path(os.environ.get("MONITOR_DATA_DIR") or resource_root)
        self.config_dir = self.root / "config"
        self.default_path = resource_root / "config" / DEFAULT_SETTINGS_FILENAME
        self.settings_path = self.config_dir / SETTINGS_FILENAME
        self._lock = threading.RLock()

    @property
    def auth_dir(self) -> Path:
        """各平台登录态存放目录：config/auth/<platform>/"""
        return self.config_dir / "auth"

    def defaults(self) -> dict:
        data = read_json(self.default_path, default={})
        return data if isinstance(data, dict) else {}

    def load(self) -> dict:
        with self._lock:
            data = copy.deepcopy(self.defaults())
            user = read_json(self.settings_path, default=None)
            if isinstance(user, dict):
                nga = user.get("nga")
                if isinstance(nga, dict) and "max_reply_pages" not in nga:
                    # 旧版本会把默认的单页上限写进设置文件。
                    old_limit = nga.get("max_pages_per_thread")
                    if _is_int(old_limit) and 1 < old_limit <= 50:
                        nga["max_reply_pages"] = old_limit
                filters = user.get("filters")
                ocr = user.get("ocr")
                if isinstance(ocr, dict) and (not isinstance(filters, dict) or "min_keyword_hits" not in filters):
                    # 同样迁移旧版本自动保存的默认 OCR 上限。
                    if ocr.get("max_images_per_thread") == 12:
                        ocr.pop("max_images_per_thread")
                data = deep_merge(data, user)
            return data

    def save(self, data: dict) -> None:
        write_json(self.settings_path, data)

    def update(self, patch: dict) -> dict:
        validate_settings_patch(patch)
        with self._lock:
            data = deep_merge(self.load(), patch)
            if "storage_root" in patch:
                data["storage_root"] = patch["storage_root"].strip()
                directory = self.storage_root_path(data)
                directory.mkdir(parents=True, exist_ok=True)
                with tempfile.TemporaryFile(dir=directory):
                    pass
            self.save(data)
            return data

    def reset(self) -> dict:
        with self._lock:
            if self.settings_path.exists():
                self.settings_path.unlink()
            return self.load()

    def storage_root_path(self, settings: dict | None = None) -> Path:
        """把设置里的 storage_root 解析为绝对路径（相对路径相对项目根目录）。"""
        settings = settings if settings is not None else self.load()
        raw = str(settings.get("storage_root") or "storage").strip()
        path = Path(raw).expanduser()
        if not path.is_absolute():
            path = self.root / path
        return path.resolve()
