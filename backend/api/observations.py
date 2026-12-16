from dataclasses import asdict
from datetime import date
from threading import Lock
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.core.jobs import JobBusy, JobSlot
from backend.observations.catalog import OrganizationCatalog
from backend.observations.people import SOURCES
from backend.observations.runner import ObservationBusy, Observations
from backend.observations.web import SourceError

Mode = Literal["funds", "people"]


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
    organizations: list[str] = Field(min_length=1, max_length=12)
    signals_only: bool = False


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
    edit_lock = Lock()

    @router.get("/catalog")
    def list_catalog():
        return {"organizations": [asdict(row) for row in catalog.entries()],
                "platforms": [{"id": key, "label": value[0]} for key, value in SOURCES.items()]}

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
            return jobs[mode].start(lambda token: observations.run(mode, request.model_dump(mode="json"), token))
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
