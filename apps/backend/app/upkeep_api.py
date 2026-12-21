"""Changes and Speed (12.64), both under Server.

    GET  /api/v1/changes                 saves in the last 30 days, newest first (?area= &by=me|SirisAI|SirisOS &q= &before=)
    POST /api/v1/changes/{id}/undo       put back one change, or everything in one save
    GET  /api/v1/speed                   this week's slowest screens and requests, and errors
    POST /api/v1/speed/report            the web app: how long screens took, and errors it hit
"""

from __future__ import annotations

import re
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import changes, speed
from app.auth import require_user

router = APIRouter(prefix="/api/v1", tags=["upkeep"], dependencies=[Depends(require_user)])


@router.get("/changes")
def list_changes(area: str | None = None, by: str | None = None, q: str | None = None, before: str | None = None, limit: int = 40) -> dict[str, Any]:
    changes.settle()
    return changes.listing(area, by, q, before, max(1, min(limit, 100)))


@router.post("/changes/{change_id}/undo")
def undo_change(change_id: str) -> dict[str, Any]:
    try:
        return changes.undo(change_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="That can't be undone: it already was, or what it was part of has gone.") from None


class ScreenTime(BaseModel):
    screen: str = Field(min_length=1, max_length=80, pattern=r"^/[A-Za-z0-9/:_-]*$")
    ms: float = Field(ge=0, le=120_000)


class WebError(BaseModel):
    screen: str = Field(min_length=1, max_length=80, pattern=r"^/[A-Za-z0-9/:_-]*$")
    what: str = Field(min_length=1, max_length=220)


class Report(BaseModel):
    screens: list[ScreenTime] = Field(default_factory=list, max_length=60)
    errors: list[WebError] = Field(default_factory=list, max_length=20)


@router.get("/speed")
def get_speed() -> dict[str, Any]:
    return speed.overview()


@router.post("/speed/report")
def report(body: Report) -> dict[str, Any]:
    for s in body.screens:
        speed.timed("screens", s.screen, s.ms)
    for e in body.errors:
        speed.error(e.screen, re.sub(r"\s+", " ", e.what), on="screen")
    return {"ok": True}
