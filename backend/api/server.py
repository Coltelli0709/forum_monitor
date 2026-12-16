"""FastAPI 后端：给 Electron/Web 前端提供控制接口，同时托管 frontend/renderer 静态页面。

启动：python -m backend.api.server
"""
from __future__ import annotations

import logging
import os
import socket
from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.api.accounts import accounts_router
from backend.api.observations import observations_router
from backend.api.pruned import pruned_router
from backend.core.io_utils import read_json, read_jsonl
from backend.core.settings import PROJECT_ROOT, SettingsStore, validate_settings_patch
from backend.crawler.engine import CrawlEngine
from backend.storage.manager import StorageManager

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("monitor.api")

ROOT = PROJECT_ROOT
FRONTEND_DIR = ROOT / "frontend" / "renderer"


def create_app() -> FastAPI:
    settings_store = SettingsStore(ROOT)
    engine = CrawlEngine(settings_store)

    app = FastAPI(title="Monitor Console API", version="1.0.0")
    app.include_router(accounts_router(settings_store))
    app.include_router(observations_router(settings_store))
    app.include_router(pruned_router(settings_store))

    @app.middleware("http")
    async def same_origin_controls(request: Request, call_next):
        origin = request.headers.get("origin")
        if request.method not in {"GET", "HEAD", "OPTIONS"} and origin and origin != str(request.base_url).rstrip("/"):
            return JSONResponse({"detail": "操作必须来自 Monitor 控制台"}, status_code=403)
        return await call_next(request)
    app.state.settings_store = settings_store
    app.state.engine = engine

    # ---------- 辅助 ----------
    def platforms_payload() -> dict:
        from backend.platforms.registry import get_adapter, list_platforms

        result: dict[str, dict] = {}
        for item in list_platforms():
            name = item["name"]
            try:
                adapter = get_adapter(name, settings_store)
                login = adapter.login_status().to_dict()
            except Exception as exc:  # 平台初始化失败也要让前端能看到
                login = {
                    "platform": name,
                    "logged_in": False,
                    "state": "failed",
                    "message": str(exc),
                    "updated_at": 0,
                }
            result[name] = {
                "name": name,
                "display_name": item["display_name"],
                "login": login,
            }
        return result

    def require_platform(platform: str) -> None:
        from backend.platforms.registry import list_platforms

        names = [p["name"] for p in list_platforms()]
        if platform not in names:
            raise HTTPException(status_code=404, detail=f"未知平台：{platform}")

    def adapter_or_404(platform: str):
        from backend.platforms.registry import get_adapter

        require_platform(platform)
        try:
            return get_adapter(platform, settings_store)
        except Exception as exc:
            raise HTTPException(status_code=500, detail=str(exc))

    def current_storage() -> StorageManager:
        settings = settings_store.load()
        return StorageManager(settings_store.storage_root_path(settings))

    # ---------- 基础 ----------
    @app.get("/api/health")
    def health():
        return {"ok": True, "name": "monitor", "version": app.version}

    @app.get("/api/status")
    def status():
        settings = settings_store.load()
        return {
            "ok": True,
            "crawl": engine.snapshot(),
            "platforms": platforms_payload(),
            "storage": {
                "configured": settings.get("storage_root"),
                "resolved": str(settings_store.storage_root_path(settings)),
            },
        }

    # ---------- 设置 ----------
    @app.get("/api/settings")
    def get_settings():
        settings = settings_store.load()
        return {
            "ok": True,
            "settings": settings,
            "resolved_storage_root": str(settings_store.storage_root_path(settings)),
        }

    @app.put("/api/settings")
    def put_settings(patch: dict[str, Any] = Body(...)):
        try:
            validate_settings_patch(patch)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        try:
            settings = settings_store.update(patch)
        except (OSError, ValueError) as exc:
            detail = f"无法保存采集目录：{exc}" if "storage_root" in patch else f"保存设置失败：{exc}"
            raise HTTPException(status_code=400, detail=detail)
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"保存设置失败：{exc}")
        if {"storage_root", "tieba", "xiaohongshu", "qzone"}.intersection(patch) or {"guest_mode", "fid"}.intersection(patch.get("nga") or {}):
            engine.refresh_settings()
        return {
            "ok": True,
            "settings": settings,
            "resolved_storage_root": str(settings_store.storage_root_path(settings)),
        }

    # ---------- 登录 ----------
    @app.post("/api/login/{platform}/start")
    def login_start(platform: str):
        adapter = adapter_or_404(platform)
        login = adapter.start_login()
        return {"ok": True, "platform": platform, "login": login.to_dict()}

    @app.get("/api/login/{platform}/status")
    def login_status(platform: str):
        adapter = adapter_or_404(platform)
        return {"ok": True, "platform": platform, "login": adapter.login_status().to_dict()}

    @app.post("/api/login/{platform}/logout")
    def logout(platform: str):
        adapter = adapter_or_404(platform)
        login = adapter.logout()
        return {"ok": True, "platform": platform, "login": login.to_dict()}

    # ---------- 爬取控制 ----------
    @app.post("/api/crawl/start")
    def crawl_start(platform: str | None = Query(None)):
        if platform is not None:
            require_platform(platform)
        return {"ok": True, "crawl": engine.start(platform)}

    @app.post("/api/crawl/stop")
    def crawl_stop():
        return {"ok": True, "crawl": engine.stop()}

    @app.get("/api/crawl/status")
    def crawl_status():
        return {"ok": True, "crawl": engine.snapshot()}

    # ---------- 数据浏览 ----------
    @app.get("/api/data/overview")
    def data_overview(platform: str = Query("nga")):
        require_platform(platform)
        storage = current_storage()
        state = read_json(storage.state_path(platform), default={})
        state = state if isinstance(state, dict) else {}
        seen = state.get("seen") if isinstance(state.get("seen"), dict) else {}
        kept = sum(1 for v in seen.values() if isinstance(v, dict) and v.get("status") == "kept")
        skipped = sum(1 for v in seen.values() if isinstance(v, dict) and v.get("status") == "skipped")
        errors = sum(1 for v in seen.values() if isinstance(v, dict) and v.get("status") == "error")
        return {
            "ok": True,
            "platform": platform,
            "kept": kept,
            "skipped": skipped,
            "errors": errors,
            "seen": len(seen),
            "updated_at": state.get("updated_at", ""),
        }

    @app.get("/api/data/threads")
    def data_threads(platform: str = Query("nga"), limit: int = Query(50, ge=1, le=500)):
        require_platform(platform)
        storage = current_storage()
        indexed = {}
        for row in reversed(read_jsonl(storage.output_index_path(platform))):
            if row.get("tid") and not row.get("summary_only"):
                indexed.setdefault(str(row["tid"]), row)
        rows = list(indexed.values())
        return {
            "ok": True,
            "platform": platform,
            "total": len(rows),
            "threads": rows[:limit],
        }

    @app.get("/api/data/threads/{tid}")
    def data_thread_detail(tid: int, platform: str = Query("nga")):
        require_platform(platform)
        storage = current_storage()
        rows = read_jsonl(storage.output_index_path(platform))
        output_root = (storage.platform_root(platform) / "output").resolve()

        path: Path | None = None
        for row in reversed(rows):
            if str(row.get("tid")) == str(tid) and row.get("output_path") and not row.get("summary_only"):
                candidate = Path(row["output_path"]).resolve()
                if candidate.is_relative_to(output_root) and candidate.is_file() and candidate.suffix == ".md":
                    path = candidate
                    break

        if path is None:
            if output_root.exists():
                summaries = {
                    Path(row["output_path"]).resolve() for row in rows
                    if str(row.get("tid")) == str(tid) and row.get("summary_only") and row.get("output_path")
                }
                found = sorted(
                    p for p in output_root.glob(f"*/{tid}_*.md")
                    if p.is_file() and p.resolve().is_relative_to(output_root) and p.resolve() not in summaries
                )
                if found:
                    path = found[0]

        if path is None or not path.exists():
            raise HTTPException(status_code=404, detail="未找到该帖子")

        return {
            "ok": True,
            "tid": tid,
            "path": str(path),
            "markdown": path.read_text(encoding="utf-8"),
        }

    # ---------- 静态前端 ----------
    if FRONTEND_DIR.exists():
        app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")

    return app


app = create_app()


def main() -> None:
    import uvicorn

    if os.environ.get("MONITOR_DESKTOP") == "1":
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            listener.bind(("127.0.0.1", 0))
            host, port = listener.getsockname()
            print(f"MONITOR_PORT={port}", flush=True)
            server = uvicorn.Server(uvicorn.Config(app, host=host, port=port))
            server.run(sockets=[listener])
        return

    store = SettingsStore(ROOT)
    settings = store.load()
    server_cfg = settings.get("server") or {}
    host = str(server_cfg.get("host") or "127.0.0.1")
    port = int(server_cfg.get("port") or 8765)
    logger.info("Monitor API listening on http://%s:%s", host, port)
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    main()
