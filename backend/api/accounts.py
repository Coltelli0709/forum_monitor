from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from typing import Literal

from backend.accounts.github import ProfileLookupError, read_public_profile
from backend.accounts.public import PLATFORMS, PublicAccounts, validated_profile
from backend.core.jobs import JobBusy, JobSlot
from backend.core.settings import SettingsStore
from backend.output.account_report import save_account_report
from backend.observations.web import SourceError
from backend.platforms.browser_login import InteractiveCookieLogin
from backend.platforms.registry import get_adapter
from backend.platforms.social_topic import cookie_path, cookies_for
from backend.observations.web import same_site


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
    days: int = Field(default=30, ge=1, le=90)


def accounts_router(settings: SettingsStore) -> APIRouter:
    router = APIRouter(prefix="/api/accounts", tags=["accounts"])
    accounts = PublicAccounts(settings)
    job = JobSlot()

    def session(platform, url, cookie, host):
        def allowed(value):
            return same_site("https://" + value.get("domain", "").lstrip("."), "https://" + host)
        return InteractiveCookieLogin(platform, url, cookie_path(settings, platform),
                                      lambda rows: any(row["name"] == cookie and row["value"] and allowed(row) for row in rows),
                                      lambda rows: [row for row in rows if allowed(row)])

    sessions = {"douyin": session("douyin", "https://www.douyin.com/", "sessionid", "douyin.com"),
                "weibo": session("weibo", "https://weibo.com/", "SUB", "weibo.com")}

    @router.get("/session/{platform}")
    def login_status(platform: Literal["rednote", "douyin", "weibo"]):
        if platform == "rednote":
            return get_adapter("xiaohongshu", settings).login_status().to_dict()
        helper = sessions[platform]
        status = helper.snapshot().to_dict()
        if not helper.is_alive() and cookies_for(settings, platform):
            status.update(logged_in=True, state="success", message="已保存本机会话")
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
            return job.start(lambda token: operation(request.model_dump(), token))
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
