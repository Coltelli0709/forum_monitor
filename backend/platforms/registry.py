"""平台适配器注册表：新增平台只需 @register_adapter 并在这里 import。"""
from __future__ import annotations

import threading
from typing import Dict, Type

from backend.platforms.base import PlatformAdapter

_ADAPTERS: Dict[str, Type[PlatformAdapter]] = {}
_INSTANCES: Dict[tuple, PlatformAdapter] = {}
_LOCK = threading.RLock()
_BUILTINS_LOADED = False


def register_adapter(cls: Type[PlatformAdapter]) -> Type[PlatformAdapter]:
    name = getattr(cls, "name", "")
    if not name:
        raise ValueError("PlatformAdapter 子类必须定义 name")
    _ADAPTERS[name] = cls
    return cls


def _ensure_builtins() -> None:
    global _BUILTINS_LOADED
    if _BUILTINS_LOADED:
        return
    with _LOCK:
        if _BUILTINS_LOADED:
            return
        from backend.platforms.nga import adapter as _nga_adapter  # noqa: F401
        from backend.platforms.tieba import adapter as _tieba_adapter  # noqa: F401
        from backend.platforms import xiaohongshu as _xiaohongshu_adapter, qzone as _qzone_adapter  # noqa: F401

        _BUILTINS_LOADED = True


def list_platforms() -> list[dict]:
    _ensure_builtins()
    return [
        {"name": name, "display_name": getattr(cls, "display_name", name) or name}
        for name, cls in _ADAPTERS.items()
    ]


def get_adapter(name: str, settings_store) -> PlatformAdapter:
    _ensure_builtins()
    with _LOCK:
        key = (settings_store, name)
        inst = _INSTANCES.get(key)
        if inst is not None:
            return inst
        cls = _ADAPTERS.get(name)
        if cls is None:
            raise KeyError(f"未注册的平台适配器：{name}")
        inst = cls(settings_store)
        _INSTANCES[key] = inst
        return inst


def reset_adapters() -> None:
    with _LOCK:
        _INSTANCES.clear()
