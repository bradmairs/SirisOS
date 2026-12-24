"""GET /api/v1/updates (?fresh=1): the running version, main's on GitHub, and the last update's log (11.11).
Updating runs through the Terminal: POST /api/v1/terminal/run with the builtin:update-sirisos shortcut."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path
from fastapi.responses import FileResponse

from app.auth import require_user
from app.updates import news, service

router = APIRouter(prefix="/api/v1/updates", tags=["updates"], dependencies=[Depends(require_user)])


@router.get("")
def get_updates(fresh: bool = False) -> dict[str, Any]:
    """The running version against main's on GitHub, and the last update's log."""
    return service.status(force=fresh)


@router.get("/new")
def get_whats_new() -> dict[str, Any]:
    """What arrived since you last pressed "Got it": each version's headline, points and pictures (Home's What's new card)."""
    return news.whats_new()


@router.get("/new/pictures/{name}")
def whats_new_picture(name: str = Path(pattern=news.PICTURE)) -> FileResponse:
    """A picture from a release note, by its name in What's new."""
    path = news.picture(name)
    if path is None:
        raise HTTPException(status_code=404, detail="That picture isn't here.")
    return FileResponse(path, headers={"Cache-Control": "private, max-age=86400"})


@router.post("/new/seen")
def seen_whats_new() -> dict[str, Any]:
    """Got it: the card goes, on every device, until the next update."""
    return news.mark_seen()
