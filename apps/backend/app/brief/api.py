"""Daily brief API (ADR 108): the brief itself, whether it should open by
itself right now, and dismissing it for the day."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app.auth import require_user
from app.brief import history, service
from app.hub.service import Hub, get_hub

router = APIRouter(prefix="/api/v1/brief", tags=["brief"], dependencies=[Depends(require_user)])


@router.get("")
async def get_brief(
    fresh: bool = Query(False, description="Rebuild instead of serving the 10-minute cache."),
    hub: Hub = Depends(get_hub),
    user: str = Depends(require_user),
) -> dict[str, Any]:
    return await service.brief_service.build(hub, user, fresh=fresh)


@router.get("/status")
def get_status() -> dict[str, Any]:
    return service.status()


@router.post("/dismiss")
def dismiss() -> dict[str, Any]:
    return service.dismiss()


@router.get("/history")
def get_history() -> dict[str, Any]:
    """Every kept brief (60 days), newest first: date, weekday and headline."""
    return {"days": history.days()}


@router.get("/history/{day}")
def get_past_brief(day: str) -> dict[str, Any]:
    brief = history.load(day)
    if brief is None:
        raise HTTPException(status_code=404, detail="No brief kept for that day.")
    return {**brief, "changes": history.changes(history.previous(day), brief)}


class OpenedStory(BaseModel):
    title: str = Field(default="", max_length=300)
    topic: str = Field(default="", max_length=120)
    source: str = Field(default="", max_length=120)
    part: str | None = Field(default=None, max_length=40)
    matches: list[str] = Field(default_factory=list, max_length=10)


@router.post("/news/opened")
def news_opened(body: OpenedStory) -> dict[str, Any]:
    """12.12: a story opened from the brief, so similar ones rank higher."""
    from app.brief import news

    doc = news.opened(body.model_dump())
    return {"opened": doc.get("opened", 0)}
