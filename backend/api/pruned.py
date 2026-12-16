from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from backend.cleaning.archive import PrunedArchive


class SamplePrune(BaseModel):
    title: str = Field(max_length=180)
    url: str = Field(default="", max_length=1000)
    source: str = Field(max_length=45)
    reason: str = Field(max_length=200)
    captured: dict = Field(default_factory=dict, max_length=16)


class SamplePruneBatch(BaseModel):
    stage: Literal["示例候选匹配", "示例互动筛选"]
    rows: list[SamplePrune] = Field(max_length=100)


def pruned_router(settings) -> APIRouter:
    router = APIRouter(prefix="/api/pruned", tags=["pruned"])

    @router.get("")
    def list_pruned(mode: Literal["all", "topics", "accounts", "funds", "people"] = "all",
                    source: str | None = Query(None, max_length=100),
                    limit: int = Query(100, ge=1, le=500)):
        archive = PrunedArchive(settings.storage_root_path())
        rows, total = archive.list(mode, source, limit)
        return {"items": rows, "total": total}

    @router.post("/accounts")
    def archive_samples(request: SamplePruneBatch):
        config = settings.load()
        archive = PrunedArchive(settings.storage_root_path(config), config)
        try:
            for row in request.rows:
                archive.save("accounts", row.source, row.title, row.url, reason=row.reason, stage=request.stage,
                             captured=row.captured, key=f"{request.stage}:{row.url or row.title}")
        except OSError as exc:
            raise HTTPException(status_code=400, detail=f"无法写入剪枝记录：{exc}") from exc
        return {"saved": len(request.rows)}

    return router
