"""The work register (NEXT_VERSION). See service.py.

    GET    /api/v1/register                     `kinds` (their fields), `entries`, and the `tray`: pictures and rows from the spreadsheet to place
    POST   /api/v1/register/import?look=true    the spreadsheet (.xlsx): what it would bring in; without `look`, bring it in
    POST   /api/v1/register/entries             {kind, fields}: a new entry (`entry`); a learning or advice is saved as a note in Siris (`note`)
    PATCH  /api/v1/register/entries/{id}        {fields?, date_ok?}: only the fields given change; an empty one is taken off
    DELETE /api/v1/register/entries/{id}
    POST   /api/v1/register/entries/{id}/pictures    a picture
    GET    /api/v1/register/pictures/{id}
    PUT    /api/v1/register/pictures/{id}       {entry}: on this entry, or null to take it off
    DELETE /api/v1/register/pictures/{id}
    POST   /api/v1/register/rows/{id}           {kind}: make a row that wasn't an entry into one, or null to put it aside
    GET    /api/v1/register/notes?q=            your notes in Siris on the same thing
    GET    /api/v1/register/drafts              what SirisAI noticed, to finish or turn down; `ask` is false on days off work, when Home doesn't
    POST   /api/v1/register/drafts/{id}         {kind, fields} to finish one, or {decline: true}
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Path, Query, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.auth import require_user
from app.brief.service import zone
from app.home import schedule
from app.hub import sirisai_api
from app.hub.service import Hub, get_hub
from app.register import service, sheet

router = APIRouter(prefix="/api/v1/register", tags=["register"], dependencies=[Depends(require_user)])
ID = r"^[\w-]{1,80}$"


def _today():
    return datetime.now(zone()).date()


def _page() -> dict[str, Any]:
    return service.overview(_today())


def _try(fn: Any, *args: Any) -> Any:
    try:
        return fn(*args)
    except (KeyError, LookupError):
        raise HTTPException(status_code=404, detail="That isn't in the register any more.") from None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


class NewEntry(BaseModel):
    kind: str = Field(max_length=60)
    fields: dict[str, str | None] = Field(max_length=80)


class Change(BaseModel):
    fields: dict[str, str | None] | None = Field(default=None, max_length=80)
    date_ok: bool | None = None


class Place(BaseModel):
    entry: str | None = Field(default=None, max_length=40)


class RowKind(BaseModel):
    kind: str | None = Field(default=None, max_length=60)


class Draft(BaseModel):
    decline: bool = False
    kind: str = Field(default="", max_length=60)
    fields: dict[str, str | None] = Field(default_factory=dict, max_length=80)


@router.get("")
def everything() -> dict[str, Any]:
    return _page()


@router.post("/import")
def bring_in(file: UploadFile = File(...), look: bool = False) -> dict[str, Any]:
    raw = file.file.read(sheet.MAX_BYTES + 1)
    report = _try(service.import_file, raw, service.now_utc(), look)
    return {"report": report, **({} if look else {"page": _page()})}


@router.post("/entries")
async def add(body: NewEntry, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    if service.KINDS.get(body.kind, {}).get("note"):
        return {**await _note(service.save_note(hub, body.kind, body.fields)), "page": _page()}
    e = _try(service.add, body.kind, body.fields, service.now_utc())
    return {"entry": e["id"], "page": _page()}


async def _note(work: Any) -> dict[str, Any]:
    try:
        return await work
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    except sirisai_api.SirisAIError as exc:
        raise HTTPException(status_code=502, detail=f"It isn't saved: your notes couldn't be reached. {exc}") from None


@router.patch("/entries/{entry_id}")
async def change(body: Change, entry_id: str = Path(pattern=ID), hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    _try(service.change, entry_id, body.fields, body.date_ok)
    await service.tell(hub)
    return _page()


@router.delete("/entries/{entry_id}")
async def remove(entry_id: str = Path(pattern=ID), hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    _try(service.remove, entry_id)
    await service.tell(hub)
    return _page()


@router.post("/entries/{entry_id}/pictures")
def add_picture(entry_id: str = Path(pattern=ID), file: UploadFile = File(...)) -> dict[str, Any]:
    _try(service.add_picture, entry_id, file.file.read(service.MAX_PICTURE + 1))
    return _page()


@router.get("/pictures/{picture_id}")
def picture(picture_id: str = Path(pattern=r"^[0-9a-f]{12}$")) -> Response:
    path, kind = _try(service.picture_file, picture_id)
    headers = {"Cache-Control": "private, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff"}
    if kind == "application/octet-stream":
        headers["Content-Disposition"] = f'attachment; filename="{path.name}"'
    return FileResponse(path, media_type=kind, headers=headers)


@router.put("/pictures/{picture_id}")
def place(body: Place, picture_id: str = Path(pattern=r"^[0-9a-f]{12}$")) -> dict[str, Any]:
    _try(service.place_picture, picture_id, body.entry)
    return _page()


@router.delete("/pictures/{picture_id}")
def drop_picture(picture_id: str = Path(pattern=r"^[0-9a-f]{12}$")) -> dict[str, Any]:
    _try(service.remove_picture, picture_id)
    return _page()


@router.post("/rows/{row_id}")
def settle(body: RowKind, row_id: str = Path(pattern=ID)) -> dict[str, Any]:
    _try(service.settle_row, row_id, body.kind, service.now_utc())
    return _page()


@router.get("/notes")
async def notes(q: str = Query(min_length=2, max_length=200), hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    got = await sirisai_api.get(hub, "/siris/brain/search", params={"q": q, "limit": 6}, timeout=15.0)
    if not isinstance(got, list):
        return {"notes": [], "reached": False}
    return {"notes": [{"title": str(n.get("title")), "snippet": str(n.get("snippet") or n.get("summary") or "")[:240], "work": str(n.get("path") or "").startswith("Work/")}
                      for n in got if isinstance(n, dict) and n.get("title")], "reached": True}


@router.get("/drafts")
async def drafts(hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    return {"drafts": await service.drafts(hub), "ask": not schedule.day_off(_today())}


@router.post("/drafts/{draft_id}")
async def settle_draft(body: Draft, draft_id: str = Path(pattern=ID), hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    if body.decline:
        await service.decline_draft(hub, draft_id)
        return {"declined": True}
    return await _note(service.finish_draft(hub, draft_id, body.kind, body.fields, service.now_utc()))
