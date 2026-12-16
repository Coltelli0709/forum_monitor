from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from typing import Literal

from backend.accounts.github import ProfileLookupError, read_public_profile
from backend.accounts.public import PLATFORMS, PublicAccounts, validated_profile
from backend.core.jobs import JobBusy, JobSlot
from backend.core.settings import SettingsStore
from backend.output.account_report import save_account_report
from backend.observations.web import SourceError
from backend.platforms.registry import get_adapter
from backend.platforms.sessions import cookie_path, cookies_for, session_for


class ProfileRequest(BaseModel):
    handle: str = Field(min_length=1, max_length=39)


class ReportRequest(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    markdown: str = Field(min_length=1, max_length=100_000)


class ProfileTarget(BaseModel):
    id: str = Field(max_length=1000)
    platform: Literal["github", "rednote", "douyin", "weibo"]
    url: str = Field(max_length=1000)
    name: str = Field(default="", max_length=300)
    activities: list[dict] = Field(default_factory=list, max_length=15)


class LookupRequest(BaseModel):
    kind: Literal["search", "profiles", "relations"]
    keyword: str = Field(default="", max_length=100)
    platforms: list[str] = Field(default_factory=list, max_length=4)
    profiles: list[ProfileTarget] = Field(default_factory=list, max_length=10)
    auto_login: bool = False
    days: int = Field(default=30, ge=1, le=90)


def accounts_router(settings: SettingsStore) -> APIRouter:
    router = APIRouter(prefix="/api/accounts", tags=["accounts"])
    accounts = PublicAccounts(settings)
    job = JobSlot()

    sessions = {key: session_for(settings, key) for key in ("douyin", "weibo")}

    @router.get("/session/{platform}")
    def login_status(platform: Literal["rednote", "douyin", "weibo"]):
        if platform == "rednote":
            return get_adapter("xiaohongshu", settings).login_status().to_dict()
        helper = sessions[platform]
        status = helper.snapshot().to_dict()
        if status["state"] in {"idle", "success"}:
            if cookies_for(settings, platform):
                status.update(logged_in=True, state="success", message="已保存本机会话")
            elif status["logged_in"]:
                status.update(logged_in=False, state="idle", message="会话已过期，请重新登录")
        return status

    @router.post("/session/{platform}/{action}")
    def control_session(platform: Literal["rednote", "douyin", "weibo"], action: Literal["start", "logout"]):
        if platform == "rednote":
            adapter = get_adapter("xiaohongshu", settings)
            return (adapter.start_login() if action == "start" else adapter.logout()).to_dict()
        helper = sessions[platform]
        if action == "start":
            return helper.start().to_dict()
        helper.cancel()
        cookie_path(settings, platform).unlink(missing_ok=True)
        return helper.snapshot().to_dict()

    def execute(request, operation, token):
        if request.auto_login:
            targets = request.platforms if request.kind == "search" else [row.platform for row in request.profiles]
            for platform in dict.fromkeys(targets):
                token.check()
                if platform == "github":
                    continue
                status = login_status(platform)
                if status["logged_in"]:
                    continue
                if status["state"] != "pending":
                    status = control_session(platform, "start")
                while status["state"] == "pending":
                    if token.event.wait(0.35):
                        if platform == "rednote":
                            get_adapter("xiaohongshu", settings).cancel_login()
                        else:
                            sessions[platform].cancel_pending()
                        token.check()
                    status = login_status(platform)
                if not status["logged_in"]:
                    raise SourceError(PLATFORMS[platform] + "登录未完成，" + status["message"])
        return operation(request.model_dump(), token)

    @router.post("/start")
    def start(request: LookupRequest):
        if request.kind == "search" and (not request.keyword.strip() or not request.platforms or set(request.platforms) - PLATFORMS.keys()):
            raise HTTPException(status_code=400, detail="请填写关键词并选择平台")
        if request.kind != "search" and not request.profiles:
            raise HTTPException(status_code=400, detail="请先勾选公开主页")
        try:
            for profile in request.profiles:
                validated_profile(profile.platform, profile.url)
            operation = {"search": accounts.search, "profiles": accounts.profiles, "relations": accounts.relations}[request.kind]
            return job.start(lambda token: execute(request, operation, token))
        except SourceError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except JobBusy as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @router.get("/job")
    def status():
        return job.status()

    @router.post("/stop")
    def stop():
        return job.stop()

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
