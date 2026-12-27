"""Receipts from Apple Photos (NEXT_VERSION): what the iPhone app sends and asks, and the list on Life Admin."""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from app.auth import require_user
from app.hub.service import Hub, get_hub
from app.photo_receipts import service

router = APIRouter(prefix="/api/v1/photo-receipts", tags=["life"], dependencies=[Depends(require_user)])


@router.get("")
def overview() -> dict[str, Any]:
    """What came from photos lately: where each was filed, and the ones left in Photos with why."""
    return service.overview()


@router.get("/phone")
async def phone(album: bool = False, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    """For the app: the photos SirisOS has had already, and those that may now be deleted, each checked as you ask."""
    return await service.for_phone(hub, album)


@router.post("")
async def send(photo: UploadFile = File(...), apple: str = Form(...), taken: str = Form(...)) -> dict[str, Any]:
    """One photo that reads like a receipt, to be read and filed in the next few minutes."""
    data = await photo.read(service.MAX_BYTES + 1)
    try:
        item = await asyncio.to_thread(service.add, data, apple, datetime.fromisoformat(taken.replace("Z", "+00:00")))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except OverflowError as exc:
        raise HTTPException(status_code=429, detail="A lot of photos are waiting to be read already. Send the rest later.") from exc
    return {"id": item["id"], "state": item["state"], "skipped": bool(item.get("skipped"))}


class Gone(BaseModel):
    apple: list[str] = Field(max_length=500)


@router.post("/gone")
def gone(body: Gone) -> dict[str, int]:
    """These are no longer in Apple Photos."""
    return {"deleted": service.gone(body.apple)}


@router.post("/{item_id}/leave")
def leave(item_id: str) -> dict[str, bool]:
    """Keep the photo in Apple Photos: the receipt stays filed, and the photo isn't offered for deletion again."""
    try:
        service.leave(item_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="No such photo waiting to be deleted.") from exc
    return {"ok": True}
