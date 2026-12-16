from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.accounts.github import ProfileLookupError, read_public_profile
from backend.core.settings import SettingsStore
from backend.output.account_report import save_account_report


class ProfileRequest(BaseModel):
    handle: str = Field(min_length=1, max_length=39)


class ReportRequest(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    markdown: str = Field(min_length=1, max_length=100_000)


def accounts_router(settings: SettingsStore) -> APIRouter:
    router = APIRouter(prefix="/api/accounts", tags=["accounts"])

    @router.post("/github/profile")
    def github_profile(request: ProfileRequest):
        try:
            return read_public_profile(request.handle)
        except ProfileLookupError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from exc

    @router.post("/report")
    def export_report(request: ReportRequest):
        try:
            path = save_account_report(settings.storage_root_path(), request.title, request.markdown)
        except OSError as exc:
            raise HTTPException(status_code=400, detail=f"无法写入当前保存路径：{exc}") from exc
        return {"path": str(path), "filename": path.name}

    return router
