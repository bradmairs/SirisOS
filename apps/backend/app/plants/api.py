"""Plants and their watering (12.81.0). See service.py.

    GET    /api/v1/plants                   each plant with its cycle and when it's due, soonest first; settings; the cycles
    POST   /api/v1/plants                   {name, place: inside|outside, species?, thirst?, every_days?, rain?, light?, notes?, last_watered?}
    PATCH  /api/v1/plants/{id}              any of those (every_days null follows the recommendation)
    DELETE /api/v1/plants/{id}
    POST   /api/v1/plants/scan              a photo: what plant SirisAI thinks it is, and how thirsty. Nothing is saved
    GET    /api/v1/plants/lookup?name=      how thirsty a plant is, by name (for adding one without a photo)
    POST   /api/v1/plants/watered           {ids, on?}  (today unless `on`)
    POST   /api/v1/plants/damp              {ids}: the soil's still damp, ask again in two days
    PUT    /api/v1/plants/settings          {on?, at?: "HH:MM"}
    POST   /api/v1/plants/{id}/photo        a JPEG
    GET    /api/v1/plants/photos/{photo}
    DELETE /api/v1/plants/{id}/photos/{photo}   one of the kept photos
    POST   /api/v1/plants/{id}/check-up     (NEXT_VERSION) a JPEG of it looking unwell: kept with its photos, and SirisAI's reading
                                            in `check`: looks, seen, problems, and `every_days`, a watering cycle to take or leave
    DELETE /api/v1/plants/{id}/check-up     done with that reading
"""

from __future__ import annotations

import json
from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, File, HTTPException, Path, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.auth import require_user
from app.hub import sirisai_api
from app.hub.service import Hub, get_hub
from app.plants import service, species
from app.services.inputs import IsoDay, change
from app.tasks import service as tasks

router = APIRouter(prefix="/api/v1/plants", tags=["plants"], dependencies=[Depends(require_user)])

DateStr = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
PlantId = Annotated[str, Path(max_length=40)]


class NewPlant(BaseModel):
    name: str = Field(min_length=1, max_length=80, pattern=r"\S")
    place: service.Place
    species: str = Field(default="", max_length=120)
    thirst: service.Thirst = "medium"
    every_days: int | None = Field(default=None, ge=1, le=180)
    rain: bool = True
    light: str = Field(default="", max_length=120)
    notes: str = Field(default="", max_length=1000)
    last_watered: IsoDay | None = DateStr


class PlantChange(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80, pattern=r"\S")
    place: service.Place | None = None
    species: str | None = Field(default=None, max_length=120)
    thirst: service.Thirst | None = None
    every_days: int | None = Field(default=None, ge=1, le=180)
    check: Literal["taken", "left"] | None = Field(default=None, description="The check-up's watering suggestion was taken or left")
    rain: bool | None = None
    light: str | None = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=1000)
    last_watered: IsoDay | None = DateStr


class Which(BaseModel):
    ids: list[Annotated[str, Field(max_length=40)]] = Field(min_length=1, max_length=service.MOST)


class Watered(Which):
    on: IsoDay | None = DateStr


class SettingsIn(BaseModel):
    on: bool | None = None
    at: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")


def _today() -> date:
    return tasks.today()


def _missing() -> HTTPException:
    return HTTPException(status_code=404, detail="No such plant.")


def _not_ahead(day: str | None) -> None:
    if day and day > _today().isoformat():
        raise HTTPException(status_code=422, detail="That day hasn't come yet.")


@router.get("")
async def get_all(hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    return await service.overview(hub, _today())


@router.post("")
async def add(body: NewPlant, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    _not_ahead(body.last_watered)
    doc = service.load()
    if len(doc.plants) >= service.MOST:
        raise HTTPException(status_code=422, detail=f"That's {service.MOST} plants already. Remove one first.")
    plant = service.Plant.model_validate({**body.model_dump(), "added_on": _today().isoformat()})
    doc.plants.append(plant)
    service.save(doc)
    return {**await service.overview(hub, _today()), "added": plant.id}


async def _look(hub: Hub, path: str, data: bytes, kind: str | None, otherwise: str, to_do: str, about: dict[str, Any] | None = None) -> dict[str, Any]:
    """SirisAI's reading of a photo, or why there isn't one."""
    try:
        r = await sirisai_api.raw(hub, "POST", path, timeout=180.0, files={"file": ("plant.jpg", data, kind or "image/jpeg")},
                                  **({"data": {"about": json.dumps(about)}} if about else {}))
    except sirisai_api.SirisAIError:
        raise HTTPException(status_code=502, detail=f"SirisAI couldn't be reached to look at the photo. {otherwise}") from None
    if r.status_code in (404, 405):
        raise HTTPException(status_code=502, detail=f"SirisAI needs an update before it can {to_do}. {otherwise}")
    try:
        got = r.json()
    except ValueError:
        got = {}
    if r.status_code >= 400 or not isinstance(got, dict):
        detail = got.get("detail") if isinstance(got, dict) else None
        raise HTTPException(status_code=422 if r.status_code == 422 else 502,
                            detail=detail if isinstance(detail, str) else f"SirisAI couldn't read that photo. {otherwise}")
    return got


@router.post("/scan")
async def scan(file: UploadFile = File(...), hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    data = await file.read(service.MAX_PHOTO_BYTES + 1)
    if not data:
        raise HTTPException(status_code=422, detail="The photo is empty.")
    if len(data) > service.MAX_PHOTO_BYTES:
        raise HTTPException(status_code=413, detail="That photo is over 8 MB.")
    got = await _look(hub, "/siris/plants/identify", data, file.content_type, "Fill it in below.", "name plants")
    known = species.look_up(got.get("species"), got.get("name"))
    thirst = known["thirst"] if known else got.get("thirst")
    return {"name": got.get("name") or "", "species": got.get("species") or "", "sure": got.get("sure") or "low",
            "others": got.get("others") or [], "thirst": thirst if thirst in service.CYCLES else None,
            "light": got.get("light") or (known or {}).get("light") or "", "tip": got.get("tip") or ""}


@router.get("/lookup")
def lookup(name: str = Query(max_length=120)) -> dict[str, Any]:
    return {"found": species.look_up(name)}


@router.post("/watered")
async def watered(body: Watered, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    _not_ahead(body.on)
    try:
        service.water(body.ids, date.fromisoformat(body.on) if body.on else _today())
    except LookupError:
        raise _missing() from None
    return await service.overview(hub, _today())


@router.post("/damp")
async def damp(body: Which, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    try:
        service.still_damp(body.ids, _today())
    except LookupError:
        raise _missing() from None
    return await service.overview(hub, _today())


@router.put("/settings")
async def settings(body: SettingsIn, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    doc = service.load()
    change(doc.settings, body.model_dump(exclude_none=True))
    service.save(doc)
    return await service.overview(hub, _today())


@router.get("/photos/{photo}")
def photo(photo: str = Path(max_length=12)) -> FileResponse:
    try:
        path = service.photo_path(photo)
    except LookupError:
        raise HTTPException(status_code=404, detail="No such photo.") from None
    if not path.is_file():
        raise HTTPException(status_code=404, detail="No such photo.")
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=31536000, immutable"})


@router.patch("/{plant_id}")
async def edit(plant_id: PlantId, body: PlantChange, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    _not_ahead(body.last_watered)
    doc = service.load()
    try:
        plant = service.find(doc, plant_id)
    except LookupError:
        raise _missing() from None
    before = plant.last_watered
    change(plant, body.model_dump(exclude_unset=True, exclude={"check"}))
    if body.check and plant.check:
        plant.check.every_days = None
    if plant.last_watered != before:
        plant.snoozed_until = None
    service.save(doc)
    return await service.overview(hub, _today())


@router.delete("/{plant_id}")
async def remove(plant_id: PlantId, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    doc = service.load()
    if not any(p.id == plant_id for p in doc.plants):
        raise _missing()
    doc.plants = [p for p in doc.plants if p.id != plant_id]
    service.save(doc)
    service.tidy_photos(doc)
    return await service.overview(hub, _today())


@router.post("/{plant_id}/photo")
async def add_photo(plant_id: PlantId, file: UploadFile = File(...), hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    raw = await file.read(service.MAX_PHOTO_BYTES + 1)
    try:
        service.save_photo(plant_id, raw, _today())
    except LookupError:
        raise _missing() from None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    return await service.overview(hub, _today())


@router.delete("/{plant_id}/photos/{photo}")
async def remove_photo(plant_id: PlantId, photo: Annotated[str, Path(max_length=12)], hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    try:
        service.remove_photo(plant_id, photo)
    except LookupError:
        raise HTTPException(status_code=404, detail="No such photo.") from None
    return await service.overview(hub, _today())


@router.post("/{plant_id}/check-up")
async def check_up(plant_id: PlantId, file: UploadFile = File(...), hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    raw = await file.read(service.MAX_PHOTO_BYTES + 1)
    try:
        plant = service.find(service.load(), plant_id)
        service.check_photo(raw)
    except LookupError:
        raise _missing() from None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    got = await _look(hub, "/siris/plants/check-up", raw, "image/jpeg", "Try again in a while.", "check a plant", service.about(plant, _today()))
    try:
        service.save_photo(plant_id, raw, _today())  # only once it's been read: a photo of the cat isn't its growth
        service.keep_check(plant_id, got, _today())
    except LookupError:
        raise _missing() from None
    return await service.overview(hub, _today())


@router.delete("/{plant_id}/check-up")
async def check_done(plant_id: PlantId, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    doc = service.load()
    try:
        service.find(doc, plant_id).check = None
    except LookupError:
        raise _missing() from None
    service.save(doc)
    return await service.overview(hub, _today())
