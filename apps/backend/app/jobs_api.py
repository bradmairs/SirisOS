"""The Jobs page (12.7). See jobs.py.

    GET  /api/v1/jobs          every background job (state, last run, last error) and every feed (how old its data is)
    GET  /api/v1/jobs/feeds    just the feeds, for the "as of" on cards
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from app import jobs
from app.auth import require_user

router = APIRouter(prefix="/api/v1/jobs", tags=["jobs"], dependencies=[Depends(require_user)])


@router.get("")
def overview() -> dict[str, Any]:
    return jobs.overview()


@router.get("/feeds")
def feeds() -> list[dict[str, Any]]:
    return jobs.feeds()
