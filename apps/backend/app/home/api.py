"""Home layout API: GET and PUT the whole layout (it's small)."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.auth import require_user
from app.home import context, schedule, store
from app.hub.service import Hub, get_hub

router = APIRouter(prefix="/api/v1/home", tags=["home"], dependencies=[Depends(require_user)])


@router.get("/layout")
async def get_layout() -> store.HomeLayout:
    return store.load()


@router.put("/layout")
async def put_layout(layout: store.HomeLayout) -> store.HomeLayout:
    return store.save(layout)


@router.get("/schedule")
async def get_schedule() -> schedule.Schedule:
    return schedule.load()


@router.put("/schedule")
async def put_schedule(body: schedule.Schedule) -> schedule.Schedule:
    if "time_off" not in body.model_fields_set:  # a page from before NEXT_VERSION doesn't send it: keep what's saved
        body.time_off = schedule.load().time_off
    return schedule.save(body)


@router.get("/context")
async def get_context(hub: Hub = Depends(get_hub)) -> dict:
    """What part of the day it is (and whether anyone's home), so Home can put
    the right things first: morning, work, evening, night or weekend."""
    return await context.current(hub)


class WhereZones(BaseModel):
    gym: list[str] = []
    work: list[str] = []
    person: str | None = Field(default=None, max_length=120, pattern=r"^(person\.[a-z0-9_]+)?$")  # 12.55: which person is you


@router.get("/where")
async def get_where(hub: Hub = Depends(get_hub)) -> dict:
    """12.31: Home Assistant's zones (from SirisAI 4.45's whereabouts), the ones you picked as the gym and work, and where
    you are now."""
    from app.smart import where, whereabouts

    now = await context._whereabouts(hub) or {}  # noqa: SLF001
    picked = where.chosen()
    zones = sorted({*(now.get("zones") or []), *picked["gym"], *picked["work"]}, key=str.lower)
    return {"zones": zones, **picked, "zone": now.get("zone"), "place": where.place(now),
            "person": now.get("person"), "people": now.get("people") or [], "driving": now.get("driving"), "source": now.get("source"),
            "problem": whereabouts.problem(now or None),  # 12.55: what stops it, in plain words
            "available": bool(now) and now.get("available", True) and not now.get("guest_mode")}


@router.put("/where")
async def put_where(body: WhereZones) -> dict:
    from app.smart import where

    return where.choose(body.gym, body.work, body.person)
