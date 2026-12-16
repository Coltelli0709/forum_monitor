from dataclasses import asdict
from datetime import date
from threading import Lock
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, model_validator
from backend.observations.filings import SYMBOL

from backend.core.jobs import JobBusy, JobSlot
from backend.observations.catalog import OrganizationCatalog
from backend.observations.people import SOURCES
from backend.observations.runner import ObservationBusy, Observations
from backend.observations.schedule import Schedule
from backend.observations.web import SourceError
from backend.output.observation_history import list_runs, load_run

Mode = Literal["funds", "people"]


class ScheduleRequest(BaseModel):
    identifier: str = Field(pattern=r"^[0-9a-f]{12}$")
    minutes: Literal[15, 30, 60, 180, 360, 1440]


class UnitRequest(BaseModel):
    name: str = Field(max_length=80)
    size: str = Field(max_length=40)
    industry: str = Field(max_length=50)
    ownership: str = Field(max_length=50)
    news_url: str = Field(max_length=1000)
    leaders_url: str = Field(default="", max_length=1000)


class DateRange(BaseModel):
    start: date
    end: date


class FundsRequest(DateRange):
    organizations: list[str] = Field(default_factory=list, max_length=12)
    signals_only: bool = False
    filings: list[str] = Field(default_factory=list, max_length=6)
    filing_keywords: str = Field(default="", max_length=120)
    filing_limit: int = Field(default=5, ge=1, le=10)

    @model_validator(mode="after")
    def validate_targets(self):
        self.filings = list(dict.fromkeys(value.strip().upper() for value in self.filings))
        if not self.organizations and not self.filings:
            raise ValueError("请勾选单位或填写股票代码")
        if not all(SYMBOL.fullmatch(value) for value in self.filings):
            raise ValueError("请检查股票代码和交易所，例如 002594.SZ")
        return self


class PeopleRequest(DateRange):
    industry: str = Field(default="", max_length=50)
    company: str = Field(default="", max_length=100)
    name: str = Field(default="", max_length=60)
    leader_url: str = Field(default="", max_length=1000)
    platforms: list[str] = Field(min_length=1, max_length=len(SOURCES))
    prune_namesakes: bool = True


def observations_router(settings) -> APIRouter:
    router = APIRouter(prefix="/api/observations", tags=["observations"])
    catalog = OrganizationCatalog(settings.config_dir)
    observations = Observations(settings, catalog)
    jobs = {mode: JobSlot() for mode in ("funds", "people")}
    schedules = {mode: Schedule(mode, settings, observations) for mode in jobs}
    edit_lock = Lock()

    @router.get("/{mode}/schedule")
    def schedule(mode: Mode):
        return schedules[mode].snapshot()

    @router.post("/{mode}/schedule")
    def set_schedule(mode: Mode, request: ScheduleRequest):
        root = settings.storage_root_path()
        result = load_run(root / "observations" / mode, request.identifier)
        if not result:
            raise HTTPException(404, "没有找到指定记录")
        try:
            model = FundsRequest if mode == "funds" else PeopleRequest
            query = model.model_validate(result["query"]).model_dump(mode="json")
            if mode == "people" and set(query["platforms"]) - SOURCES.keys():
                raise ValueError("请重新选择资讯平台")
            label = result.get("completed_at", "").replace("T", " ")
            return schedules[mode].arm(query, root, request.minutes, label)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @router.post("/{mode}/schedule/stop")
    def cancel_schedule(mode: Mode):
        return schedules[mode].stop()

    @router.post("/{mode}/schedule/now")
    def check_now(mode: Mode):
        try:
            return schedules[mode].trigger()
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    @router.get("/catalog")
    def list_catalog():
        return {
            "organizations": [asdict(row) for row in catalog.entries()],
            "platforms": [{"id": key, "label": value[0]} for key, value in SOURCES.items()],
        }

    @router.post("/catalog")
    def save_unit(request: UnitRequest):
        try:
            with edit_lock:
                return asdict(catalog.save(request.model_dump()))
        except (ValueError, SourceError, OSError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get("/{mode}/latest")
    def latest(mode: Mode):
        return {"result": observations.latest(mode)}

    @router.get("/{mode}/history")
    def history(mode: Mode):
        return {"runs": list_runs(settings.storage_root_path() / "observations" / mode)}

    @router.get("/{mode}/history/{identifier}")
    def history_detail(mode: Mode, identifier: str):
        result = load_run(settings.storage_root_path() / "observations" / mode, identifier)
        if not result:
            raise HTTPException(404, detail="未找到这次观察记录")
        return {"result": result}

    def execute(mode: Mode, request: DateRange):
        if request.start > request.end:
            raise HTTPException(status_code=400, detail="起始日期不能晚于结束日期")
        if not (1901 <= request.start.year and request.end.year <= 9998):
            raise HTTPException(status_code=400, detail="请输入有效日期")
        try:
            return observations.run(mode, request.model_dump(mode="json"))
        except ObservationBusy as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except (ValueError, OSError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    def start(mode: Mode, request: DateRange):
        if request.start > request.end or not (1901 <= request.start.year <= request.end.year <= 9998):
            raise HTTPException(status_code=400, detail="请输入有效的发布日期范围")
        try:
            return jobs[mode].start(
                lambda token: observations.run(mode, request.model_dump(mode="json"), token)
            )
        except JobBusy as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @router.get("/{mode}/job")
    def job(mode: Mode):
        return jobs[mode].status()

    @router.post("/{mode}/stop")
    def stop(mode: Mode):
        return jobs[mode].stop()

    @router.post("/funds/start")
    def start_funds(request: FundsRequest):
        return start("funds", request)

    @router.post("/people/start")
    def start_people(request: PeopleRequest):
        if set(request.platforms) - SOURCES.keys():
            raise HTTPException(status_code=400, detail="发现未知资讯平台")
        return start("people", request)

    @router.post("/funds/run")
    def funds(request: FundsRequest):
        return execute("funds", request)

    @router.post("/people/run")
    def people(request: PeopleRequest):
        if set(request.platforms) - SOURCES.keys():
            raise HTTPException(status_code=400, detail="发现未知资讯平台")
        return execute("people", request)

    return router
