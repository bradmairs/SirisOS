"""The timeline (12.9). See timeline.py.

    GET  /api/v1/timeline?day=YYYY-MM-DD     what happened that day, from every section (today when left out)
    GET  /api/v1/timeline/search?q=          every time q comes up in the last year, newest first
    GET  /api/v1/timeline/sources            the sections that add to it
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from fastapi import APIRouter, Depends, Query

from app import timeline
from app.auth import require_user

router = APIRouter(prefix="/api/v1/timeline", tags=["timeline"], dependencies=[Depends(require_user)])


def _today() -> date:
    from app.brief.service import zone

    return datetime.now(zone()).date()


@router.get("")
def on_day(day: date | None = None) -> dict[str, Any]:
    return timeline.day(day or _today())


@router.get("/search")
def search(q: str = Query(min_length=2, max_length=80)) -> dict[str, Any]:
    return timeline.search(q, _today())


@router.get("/sources")
def sources() -> list[dict[str, Any]]:
    return timeline.sources()
