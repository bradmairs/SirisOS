"""SirisOS 12.18's API: read later, return windows, appliances, site visits, gift ideas, places and breach watch.

    GET    /api/v1/read-later                      saved stories, unread first
    POST   /api/v1/read-later                      {url, title, source, topic}: save one (summarised)
    POST   /api/v1/read-later/{id}/read            {read}: read, or back to unread
    DELETE /api/v1/read-later/{id}
    GET    /api/v1/returns                         return windows from kept receipts
    POST   /api/v1/returns/{id}                    {by?, state?}: your own date, keeping or returned
    GET    /api/v1/appliances                      what's running
    GET    /api/v1/site-visit                      the visit on now, recent ones, and a suggestion from the calendar
    POST   /api/v1/site-visit/start                {project, lat?, lon?, where?}
    POST   /api/v1/site-visit/note                 {text}
    POST   /api/v1/site-visit/photo                multipart: photo (JPEG), lat?, lon?, caption?
    POST   /api/v1/site-visit/memo                 multipart: audio
    POST   /api/v1/site-visit/finish               draft the note and actions
    POST   /api/v1/site-visit/save                 {note, actions, due?}: into Siris, actions as tasks
    DELETE /api/v1/site-visit                      cancel the visit on now
    GET    /api/v1/site-visits?project=            a project's visits
    GET    /api/v1/site-visits/{visit}/photos/{photo}
    GET    /api/v1/gifts                           people, birthdays and ideas
    POST   /api/v1/gifts/ideas                     {person, idea}
    POST   /api/v1/gifts/birthday                  {person, birthday: MM-DD | null}
    POST   /api/v1/gifts/given                     {person, id, given}
    POST   /api/v1/gifts/remove                    {person, id?}
    GET    /api/v1/places                          places, cafés and restaurants from the bank, trips
    GET    /api/v1/places/last?q=                  when did I last go to...?
    POST   /api/v1/places/settings                 {osm}
    POST   /api/v1/places/{id}                     {name}: rename
    DELETE /api/v1/places/{id}
    GET    /api/v1/breach-watch                    addresses and their breaches
    POST   /api/v1/breach-watch/emails             {email}
    POST   /api/v1/breach-watch/emails/remove      {email}
    POST   /api/v1/breach-watch/check              check now
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Path, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.auth import require_user
from app.hub import sirisai_api
from app.hub.service import Hub, get_hub

router = APIRouter(prefix="/api/v1", tags=["everyday"], dependencies=[Depends(require_user)])
ID = r"^[0-9a-f]{12}$"


def _local() -> datetime:
    from app.brief.service import zone

    return datetime.now(zone())


def _bad(exc: Exception) -> HTTPException:
    return HTTPException(status_code=422, detail=str(exc))


def _gone(exc: KeyError) -> HTTPException:
    return HTTPException(status_code=404, detail=str(exc.args[0]) if exc.args else "That's gone already.")


# -- read later -----------------------------------------------------------------------------------------------------

class Story(BaseModel):
    url: str = Field(min_length=8, max_length=2000)
    title: str = Field(default="", max_length=400)
    source: str = Field(default="", max_length=120)
    topic: str = Field(default="", max_length=60)


class Read(BaseModel):
    read: bool = True


@router.get("/read-later")
def read_later() -> dict[str, Any]:
    from app.everyday import readlater

    return readlater.items(_local().date())


@router.post("/read-later")
async def save_story(body: Story, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    from app.everyday import readlater

    try:
        return await readlater.add(hub, body.model_dump())
    except ValueError as exc:
        raise _bad(exc) from exc


@router.post("/read-later/{item_id}/read")
def read_story(body: Read, item_id: str = Path(pattern=ID)) -> dict[str, Any]:
    from app.everyday import readlater

    try:
        return readlater.mark(item_id, body.read)
    except KeyError as exc:
        raise _gone(exc) from exc


@router.delete("/read-later/{item_id}")
def drop_story(item_id: str = Path(pattern=ID)) -> dict[str, bool]:
    from app.everyday import readlater

    readlater.remove(item_id)
    return {"ok": True}


# -- returns --------------------------------------------------------------------------------------------------------

class ReturnChange(BaseModel):
    by: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    state: str | None = Field(default=None, max_length=20)


@router.get("/returns")
async def return_windows(hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    from app.everyday import returns

    try:
        return {"windows": await returns.current(hub, _local().date())}
    except sirisai_api.SirisAIError:
        return {"windows": [], "unavailable": "SirisAI didn't answer, so the receipts couldn't be read."}


@router.post("/returns/{receipt_id}")
def change_return(body: ReturnChange, receipt_id: str = Path(pattern=r"^\d{1,12}$")) -> dict[str, Any]:
    from app.everyday import returns

    try:
        return returns.change(receipt_id, by=body.by, state=body.state)
    except ValueError as exc:
        raise _bad(exc) from exc


# -- appliances -----------------------------------------------------------------------------------------------------

@router.get("/appliances")
def appliance_status() -> dict[str, Any]:
    from app.everyday import appliances

    return appliances.status()


# -- site visits ----------------------------------------------------------------------------------------------------

class VisitStart(BaseModel):
    project: str = Field(min_length=1, max_length=120)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)
    where: str = Field(default="", max_length=200)


class VisitNote(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class VisitSave(BaseModel):
    note: str = Field(min_length=1, max_length=20000)
    actions: list[str] = Field(default_factory=list, max_length=30)
    due: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")


@router.get("/site-visit")
async def site_visit(hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    from app.calendar import service as calendar
    from app.everyday import sitevisit

    out = sitevisit.state()
    out["suggest"] = None
    if not out["active"]:
        now = _local()
        cal = await calendar.events(hub, now.date(), now.date())
        out["suggest"] = sitevisit.suggestion(cal.get("events") or [], now)
    return out


@router.post("/site-visit/start")
def start_visit(body: VisitStart) -> dict[str, Any]:
    from app.everyday import sitevisit

    try:
        return sitevisit.start(body.project, body.lat, body.lon, body.where)
    except ValueError as exc:
        raise _bad(exc) from exc


@router.post("/site-visit/note")
def visit_note(body: VisitNote) -> dict[str, Any]:
    from app.everyday import sitevisit

    try:
        return sitevisit.add_note(body.text)
    except KeyError as exc:
        raise _gone(exc) from exc
    except ValueError as exc:
        raise _bad(exc) from exc


@router.post("/site-visit/photo")
async def visit_photo(photo: UploadFile = File(...), lat: float | None = Form(None, ge=-90, le=90), lon: float | None = Form(None, ge=-180, le=180),
                      caption: str = Form("", max_length=300)) -> dict[str, Any]:
    from app.everyday import sitevisit

    data = await photo.read(sitevisit.MAX_PHOTO_BYTES + 1)
    try:
        return sitevisit.add_photo(data, lat, lon, caption)
    except KeyError as exc:
        raise _gone(exc) from exc
    except ValueError as exc:
        raise _bad(exc) from exc


@router.post("/site-visit/memo")
async def visit_memo(audio: UploadFile = File(...), hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    from app.everyday import sitevisit

    data = await audio.read(sitevisit.MAX_AUDIO_BYTES + 1)
    try:
        return await sitevisit.add_memo(hub, data, audio.filename or "memo.webm", audio.content_type or "audio/webm")
    except KeyError as exc:
        raise _gone(exc) from exc
    except ValueError as exc:
        raise _bad(exc) from exc


@router.post("/site-visit/finish")
async def finish_visit(hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    from app.everyday import sitevisit

    try:
        return await sitevisit.finish(hub)
    except KeyError as exc:
        raise _gone(exc) from exc


@router.post("/site-visit/save")
async def save_visit(body: VisitSave, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    from app.everyday import sitevisit

    try:
        return await sitevisit.save(hub, body.note, [a[:200] for a in body.actions], body.due)
    except KeyError as exc:
        raise _gone(exc) from exc


@router.delete("/site-visit")
def cancel_visit() -> dict[str, bool]:
    from app.everyday import sitevisit

    sitevisit.cancel()
    return {"ok": True}


@router.get("/site-visits")
def project_visits(project: str = Query(min_length=1, max_length=120)) -> dict[str, Any]:
    from app.everyday import sitevisit

    return {"visits": sitevisit.for_project(project)}


@router.get("/site-visits/{visit_id}/photos/{photo_id}")
def visit_photo_file(visit_id: str = Path(pattern=ID), photo_id: str = Path(pattern=ID)) -> FileResponse:
    from app.everyday import sitevisit

    try:
        return FileResponse(sitevisit.photo_path(visit_id, photo_id), media_type="image/jpeg", headers={"Cache-Control": "private, max-age=31536000, immutable"})
    except KeyError as exc:
        raise _gone(exc) from exc


# -- gifts ----------------------------------------------------------------------------------------------------------

class Idea(BaseModel):
    person: str = Field(min_length=1, max_length=60)
    idea: str = Field(min_length=1, max_length=200)


class Birthday(BaseModel):
    person: str = Field(min_length=1, max_length=60)
    birthday: str | None = Field(default=None, max_length=5)


class Given(BaseModel):
    person: str = Field(min_length=1, max_length=60)
    id: str = Field(pattern=ID)
    given: bool = True


class Remove(BaseModel):
    person: str = Field(min_length=1, max_length=60)
    id: str | None = Field(default=None, pattern=ID)


@router.get("/gifts")
def gift_people() -> dict[str, Any]:
    from app.everyday import gifts

    return {"people": gifts.people(_local().date())}


@router.post("/gifts/ideas")
def gift_idea(body: Idea) -> dict[str, Any]:
    from app.everyday import gifts

    try:
        gifts.add_idea(body.person, body.idea)
    except ValueError as exc:
        raise _bad(exc) from exc
    return {"people": gifts.people(_local().date())}


@router.post("/gifts/birthday")
def gift_birthday(body: Birthday) -> dict[str, Any]:
    from app.everyday import gifts

    try:
        gifts.set_birthday(body.person, body.birthday)
    except ValueError as exc:
        raise _bad(exc) from exc
    return {"people": gifts.people(_local().date())}


@router.post("/gifts/given")
def gift_given(body: Given) -> dict[str, Any]:
    from app.everyday import gifts

    try:
        gifts.given(body.person, body.id, body.given)
    except KeyError as exc:
        raise _gone(exc) from exc
    return {"people": gifts.people(_local().date())}


@router.post("/gifts/remove")
def gift_remove(body: Remove) -> dict[str, Any]:
    from app.everyday import gifts

    gifts.remove(body.person, body.id)
    return {"people": gifts.people(_local().date())}


# -- places ---------------------------------------------------------------------------------------------------------

class PlaceName(BaseModel):
    name: str | None = Field(default=None, max_length=120)


class PlaceSettings(BaseModel):
    osm: bool


@router.get("/places")
def all_places() -> dict[str, Any]:
    from app.everyday import places

    return places.overview(_local().date())


@router.get("/places/last")
def place_last(q: str = Query(min_length=1, max_length=120)) -> dict[str, Any]:
    from app.everyday import places

    return {"found": places.last_time(q, _local().date())}


@router.post("/places/settings")
def place_settings(body: PlaceSettings) -> dict[str, Any]:
    from app.everyday import places

    return places.set_osm(body.osm)


@router.post("/places/{place_id}")
def rename_place(body: PlaceName, place_id: str = Path(pattern=ID)) -> dict[str, Any]:
    from app.everyday import places

    try:
        return places.rename(place_id, body.name)
    except KeyError as exc:
        raise _gone(exc) from exc


@router.delete("/places/{place_id}")
def forget_place(place_id: str = Path(pattern=ID)) -> dict[str, bool]:
    from app.everyday import places

    places.forget(place_id)
    return {"ok": True}


# -- breach watch ---------------------------------------------------------------------------------------------------

class Email(BaseModel):
    email: str = Field(min_length=3, max_length=254)


@router.get("/breach-watch")
def breach_status() -> dict[str, Any]:
    from app.everyday import breach

    return breach.status()


@router.post("/breach-watch/emails")
def breach_add(body: Email) -> dict[str, Any]:
    from app.everyday import breach

    try:
        return breach.add_email(body.email)
    except ValueError as exc:
        raise _bad(exc) from exc


@router.post("/breach-watch/emails/remove")
def breach_remove(body: Email) -> dict[str, Any]:
    from app.everyday import breach

    return breach.remove_email(body.email)


@router.post("/breach-watch/check")
async def breach_check() -> dict[str, Any]:
    from app.everyday import breach

    new = await breach.check()
    return {**breach.status(), "new": len(new)}


