"""Search, preview and count locally saved topic results."""

from datetime import date
from typing import Literal

from fastapi import APIRouter, HTTPException, Query

from backend.core.io_utils import read_json
from backend.storage.library import ThreadLibrary
from backend.storage.manager import StorageManager


def library_router(settings, require_platform):
    router = APIRouter(prefix="/api/data", tags=["data"])

    def storage_for(platform: str) -> StorageManager:
        require_platform(platform)
        return StorageManager(settings.storage_root_path())

    @router.get("/overview")
    def overview(platform: str = "nga"):
        storage = storage_for(platform)
        state = read_json(storage.state_path(platform), default={})
        state = state if isinstance(state, dict) else {}
        seen = state.get("seen") if isinstance(state.get("seen"), dict) else {}
        states = [v.get("status") for v in seen.values() if isinstance(v, dict)]
        return {
            "ok": True,
            "platform": platform,
            "kept": states.count("kept"),
            "skipped": states.count("skipped"),
            "errors": states.count("error"),
            "seen": len(seen),
            "updated_at": state.get("updated_at", ""),
        }

    @router.get("/threads")
    def threads(
        platform: str = "nga",
        limit: int = Query(50, ge=1, le=500),
        offset: int = Query(0, ge=0),
        q: str = Query("", max_length=100),
        kind: Literal["all", "real", "replies", "ocr", "updated"] = "all",
        since: date | None = None,
        until: date | None = None,
    ):
        if since and until and since > until:
            raise HTTPException(400, "起始日期不能晚于结束日期")
        library = ThreadLibrary(storage_for(platform), platform)
        return {
            "ok": True,
            **library.search(
                query=q,
                kind=kind,
                offset=offset,
                limit=limit,
                since=since.isoformat() if since else "",
                until=until.isoformat() if until else "",
            ),
        }

    @router.get("/threads/{tid}")
    def detail(tid: int, platform: str = "nga"):
        path, row = ThreadLibrary(storage_for(platform), platform).detail(tid)
        if not path:
            raise HTTPException(404, "找不到 Markdown 文件，请检查保存目录或重新采集")
        try:
            content = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            raise HTTPException(400, "无法读取 Markdown 文件，请检查文件权限和编码") from exc
        return {"ok": True, "tid": tid, "path": str(path), "markdown": content, "url": row.get("url", "")}

    return router
