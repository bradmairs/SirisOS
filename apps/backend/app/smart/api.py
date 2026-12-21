"""SirisOS 12.12's API.

    GET  /api/v1/tasks/slipping              tasks that keep slipping, each with why and a first step
    POST /api/v1/tasks/{id}/triage           {action: today|smaller|drop, step?}
    GET  /api/v1/tasks/repeats               things you do every so often that aren't repeating tasks yet
    POST /api/v1/tasks/repeats/{id}          {title?}: make it a repeating task
    DELETE /api/v1/tasks/repeats/{id}        not a thing: don't offer it again
    GET  /api/v1/history?ref=&kind=          what changed (a task "sirisos:…", a budget line "budget:…"), newest first
    POST /api/v1/history/{id}/undo           put the old value back
    GET  /api/v1/brain/note/history?title=   a Siris note's changes (SirisAI 4.36)
    POST /api/v1/brain/note/restore          {title, commit}: put a note back as it was
    GET  /api/v1/home/watch                  something not right at home: the open alerts, and how many sensors are watched
    POST /api/v1/home/watch/normal           {key}: that's normal (raises the bar for that sensor)
    GET  /api/v1/meals/suggest?start=        a dinner for each empty night this week
    POST /api/v1/meals/suggest/accept        {start, items: [{date, title, slug?, recipe_id?, ingredients?}]}
"""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth import require_user
from app.hub import sirisai_api
from app.hub.service import Hub, get_hub
from app.services.inputs import IsoDay

router = APIRouter(prefix="/api/v1", tags=["smart"], dependencies=[Depends(require_user)])


def _today() -> date:
    from app.tasks import service

    return service.today()


# -- tasks that keep slipping, things that repeat --------------------------------------------------------------------

class TriageIn(BaseModel):
    action: Literal["today", "smaller", "drop"]
    step: str | None = Field(default=None, max_length=300)


@router.get("/tasks/slipping")
def slipping() -> dict[str, Any]:
    from app.smart import stale

    return {"items": stale.slipping()}


@router.post("/tasks/{task_id}/triage")
def triage(task_id: str, body: TriageIn) -> dict[str, Any]:
    from app.smart import stale
    from app.tasks import service

    try:
        return stale.triage(task_id, body.action, body.step)
    except service.NotFound:
        raise HTTPException(status_code=404, detail="Only tasks added in SirisOS can be triaged.") from None


class MakeIn(BaseModel):
    title: str | None = Field(default=None, max_length=300)


@router.get("/tasks/repeats")
def repeats_list() -> dict[str, Any]:
    from app.smart import repeats

    return {"items": repeats.suggestions()}


@router.post("/tasks/repeats/{sid}")
def repeats_make(sid: str, body: MakeIn | None = None) -> dict[str, Any]:
    from app.smart import repeats

    try:
        return repeats.make(sid, body.title if body else None)
    except KeyError:
        raise HTTPException(status_code=404, detail="That isn't offered any more.") from None


@router.delete("/tasks/repeats/{sid}")
def repeats_dismiss(sid: str) -> dict[str, Any]:
    from app.smart import repeats

    repeats.dismiss(sid)
    return {"ok": True}


# -- what changed ------------------------------------------------------------------------------------------------------

@router.get("/history")
def history(ref: str | None = None, kind: str | None = None, limit: int = 50) -> dict[str, Any]:
    from app.smart import history as h

    return {"items": h.changes(ref, kind, max(1, min(limit, 200)))}


@router.post("/history/{change_id}/undo")
def undo(change_id: str) -> dict[str, Any]:
    from app.smart import history as h

    try:
        return h.undo(change_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="That change can't be undone (it's gone, or it was an add or a removal).") from None


class RestoreIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    commit: str = Field(min_length=7, max_length=40, pattern=r"^[0-9a-f]+$")


@router.get("/brain/note/history")
async def note_history(title: str, hub: Hub = Depends(get_hub)) -> Any:
    try:
        return await sirisai_api.get(hub, "/siris/brain/note/history", params={"title": title}, timeout=20.0)
    except sirisai_api.SirisAIError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from None


@router.post("/brain/note/restore")
async def note_restore(body: RestoreIn, hub: Hub = Depends(get_hub)) -> Any:
    try:
        return await sirisai_api.post(hub, "/siris/brain/note/restore", json=body.model_dump(), timeout=30.0)
    except sirisai_api.SirisAIError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from None


# -- something not right at home ---------------------------------------------------------------------------------------

class KeyIn(BaseModel):
    key: str = Field(min_length=1, max_length=300)


@router.get("/home/watch")
def home_watch() -> dict[str, Any]:
    from app.smart import homewatch

    return homewatch.overview()


@router.post("/home/watch/normal")
def home_watch_normal(body: KeyIn) -> dict[str, Any]:
    from app.smart import homewatch

    if not homewatch.normal(body.key):
        raise HTTPException(status_code=404, detail="That alert has gone already.")
    return homewatch.overview()


# -- dinners -----------------------------------------------------------------------------------------------------------

def _start(start: str | None) -> date:
    if start:
        try:
            return date.fromisoformat(start)
        except ValueError:
            raise HTTPException(status_code=422, detail="start is a date (YYYY-MM-DD).") from None
    return _today()


class Dinner(BaseModel):
    date: IsoDay = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    title: str = Field(min_length=1, max_length=120)
    slug: str | None = Field(default=None, max_length=200)
    recipe_id: str | None = Field(default=None, max_length=80)
    ingredients: list[str] | None = Field(default=None, max_length=40)


class AcceptIn(BaseModel):
    start: str | None = None
    items: list[Dinner] = Field(min_length=1, max_length=7)


@router.get("/meals/suggest")
async def meals_suggest(start: str | None = None, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    from app.meals import suggest

    return await suggest.suggest(hub, _start(start))


@router.post("/meals/suggest/accept")
async def meals_accept(body: AcceptIn) -> dict[str, Any]:
    from app.meals import mealie, suggest

    try:
        return await suggest.accept([i.model_dump() for i in body.items], _start(body.start))
    except mealie.MealieError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from None


