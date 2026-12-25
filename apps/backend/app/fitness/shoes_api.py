"""Shoes and boots (NEXT_VERSION). See shoes.py. Every answer is the whole page.

    GET    /api/v1/shoes          each pair's distance and state (ok, nearly, worn), and the last workouts with their pair
    POST   /api/v1/shoes          {name, worn_for: [run|walk|hike], since?, start_km?, limit_km?}
    PATCH  /api/v1/shoes/{id}     any of those, or {retired: true|false}
    DELETE /api/v1/shoes/{id}
    PUT    /api/v1/shoes/worn     {key, shoe: id|null}: which pair one workout was in
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import BaseModel, Field

from app.auth import require_user
from app.fitness import shoes
from app.hub.service import Hub, get_hub
from app.services.inputs import IsoDay, change
from app.tasks import service as tasks

router = APIRouter(prefix="/api/v1/shoes", tags=["shoes"], dependencies=[Depends(require_user)])
ShoeId = Annotated[str, Path(max_length=40)]
DateStr = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")


class NewShoe(BaseModel):
    name: str = Field(min_length=1, max_length=80, pattern=r"\S")
    worn_for: list[shoes.Kind] = Field(max_length=3)
    since: IsoDay | None = DateStr
    start_km: float = Field(default=0, ge=0, le=20000)
    limit_km: float | None = Field(default=None, gt=0, le=20000)


class ShoeChange(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80, pattern=r"\S")
    worn_for: list[shoes.Kind] | None = Field(default=None, max_length=3)
    since: IsoDay | None = DateStr
    start_km: float | None = Field(default=None, ge=0, le=20000)
    limit_km: float | None = Field(default=None, gt=0, le=20000)
    retired: bool | None = None


class Worn(BaseModel):
    key: str = Field(max_length=200)
    shoe: str | None = Field(max_length=40)


def _missing() -> HTTPException:
    return HTTPException(status_code=404, detail="No such pair.")


def _not_ahead(day: str | None) -> None:
    if day and day > tasks.today().isoformat():
        raise HTTPException(status_code=422, detail="That day hasn't come yet.")


@router.get("")
async def get_all(hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    return await shoes.overview(hub)


@router.post("")
async def add(body: NewShoe, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    _not_ahead(body.since)
    if len(shoes.load().shoes) >= shoes.MOST:
        raise HTTPException(status_code=422, detail=f"That's {shoes.MOST} pairs already. Remove one first.")
    pair = shoes.add(body.name.strip(), body.worn_for, date.fromisoformat(body.since) if body.since else tasks.today(), body.start_km, body.limit_km)
    return {**await shoes.overview(hub), "added": pair.id}


@router.put("/worn")
async def worn(body: Worn, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    try:
        shoes.wear(body.key, body.shoe)
    except LookupError:
        raise HTTPException(status_code=404, detail="No such workout or pair.") from None
    return await shoes.overview(hub)


@router.patch("/{shoe_id}")
async def edit(shoe_id: ShoeId, body: ShoeChange, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    _not_ahead(body.since)
    doc = shoes.load()
    try:
        pair = shoes.find(doc, shoe_id)
    except LookupError:
        raise _missing() from None
    change(pair, body.model_dump(exclude_none=True, exclude={"worn_for", "retired"}))
    if body.retired is not None:
        pair.retired_on = tasks.today().isoformat() if body.retired else None
        if body.retired:
            pair.worn_for = []
    if body.worn_for is not None and not pair.retired_on:
        shoes.use_for(doc, pair, body.worn_for)
    shoes.save(doc)
    shoes.claim(doc)
    return await shoes.overview(hub)


@router.delete("/{shoe_id}")
async def remove(shoe_id: ShoeId, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    doc = shoes.load()
    if not any(s.id == shoe_id for s in doc.shoes):
        raise _missing()
    doc.shoes = [s for s in doc.shoes if s.id != shoe_id]
    shoes.save(doc)
    return await shoes.overview(hub)
