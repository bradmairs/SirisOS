"""The Jobs page (12.7). See jobs.py.

    GET  /api/v1/jobs          every background job (state, last run, last error) and every feed (how old its data is)
    GET  /api/v1/jobs/feeds    just the feeds, for the "as of" on cards
    PUT  /api/v1/jobs/{id}     {"on": false}: turn one off, or back on (12.69)
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app import jobs
from app.auth import require_user

router = APIRouter(prefix="/api/v1/jobs", tags=["jobs"], dependencies=[Depends(require_user)])


@router.get("")
def overview() -> dict[str, Any]:
    return jobs.overview()


@router.get("/feeds")
def feeds() -> list[dict[str, Any]]:
    return jobs.feeds()


class JobSwitch(BaseModel):
    on: bool


@router.put("/{job_id}")
def switch(job_id: str, body: JobSwitch) -> dict[str, Any]:
    """Turn a background job off, or back on. It stays that way through restarts and updates."""
    try:
        jobs.switch(job_id, body.on)
    except KeyError:
        raise HTTPException(status_code=404, detail="There's no background job called that.") from None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    return jobs.overview()
