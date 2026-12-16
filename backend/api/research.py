"""Local analysis jobs, saved watchlist and export of the exact displayed run."""

from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import ValidationError

from backend.core.io_utils import read_json, write_json
from backend.core.jobs import JobBusy, JobSlot
from backend.output.research import export_result
from backend.research.analysis import analyze
from backend.research.query import Query, Watchlist
from backend.research.sources import SOURCES


def research_router(settings):
    router = APIRouter(prefix="/api/research", tags=["research"])
    config = settings.config_dir / "watchlist.json"
    slot = JobSlot()

    @router.get("/watchlist")
    def catalog():
        try:
            data = Watchlist.model_validate(read_json(config) if config.exists() else {"watches": []})
            return {**data.model_dump(), "channels": SOURCES}
        except ValidationError as exc:
            raise HTTPException(400, "本机观察清单格式有误，请检查 config/watchlist.json") from exc

    @router.put("/watchlist")
    def save(data: Watchlist):
        try:
            write_json(config, data.model_dump())
            return data
        except OSError as exc:
            raise HTTPException(400, "写入观察清单失败，" + str(exc)) from exc

    @router.post("/start")
    def start(query: Query):
        root = settings.storage_root_path()
        try:
            return slot.start(lambda token: {**analyze(root, query, token), "root": str(root)})
        except JobBusy as exc:
            raise HTTPException(409, str(exc)) from exc

    @router.get("/job")
    def job():
        state = slot.status()
        if state.get("result") and state["result"]["root"] != str(settings.storage_root_path()):
            return {"id": "", "state": "idle"}
        return state

    @router.post("/stop")
    def stop():
        return slot.stop()

    @router.post("/export/{ticket}")
    def export(ticket: str):
        state = job()
        if state["state"] != "done" or state["id"] != ticket:
            raise HTTPException(409, "目录或分析结果已变化，请重新分析")
        try:
            return export_result(Path(state["result"]["root"]), state["result"])
        except OSError as exc:
            raise HTTPException(400, "导出失败，" + str(exc)) from exc

    return router
