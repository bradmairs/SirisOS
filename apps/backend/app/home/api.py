"""Home layout API: GET and PUT the whole layout (it's small)."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel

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
    return schedule.save(body)


@router.get("/context")
async def get_context(hub: Hub = Depends(get_hub)) -> dict:
    """What part of the day it is (and whether anyone's home), so Home can put
    the right things first: morning, work, evening, night or weekend."""
    return await context.current(hub)


class WhereZones(BaseModel):
    gym: list[str] = []
    work: list[str] = []


@router.get("/where")
async def get_where(hub: Hub = Depends(get_hub)) -> dict:
    """12.31: Home Assistant's zones (from SirisAI 4.45's whereabouts), the ones you picked as the gym and work, and where
    you are now."""
    from app.smart import where

    now = await context._whereabouts(hub) or {}  # noqa: SLF001
    picked = where.chosen()
    zones = sorted({*(now.get("zones") or []), *picked["gym"], *picked["work"]}, key=str.lower)
    return {"zones": zones, **picked, "zone": now.get("zone"), "place": where.place(now),
            "available": bool(now) and now.get("available", True) and not now.get("guest_mode")}


@router.put("/where")
async def put_where(body: WhereZones) -> dict:
    from app.smart import where

    return where.choose(body.gym, body.work)
