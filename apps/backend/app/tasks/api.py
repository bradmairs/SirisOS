"""Tasks API (2.9).

    GET    /api/v1/tasks                  the list, grouped: overdue, today, week, later, someday
    POST   /api/v1/tasks                  {title, due?, time?, repeat?, notes?} or {text: "remind me to…"}
    POST   /api/v1/tasks/many             several at once: done, delete, move, area, project
    PATCH  /api/v1/tasks/{id}             change a SirisOS task
    DELETE /api/v1/tasks/{id}             remove a SirisOS task
    POST   /api/v1/tasks/{id}/done        tick it (in its note, for Siris tasks; cancels a reminder)
    GET    /api/v1/tasks/reminders         Apple Reminders: connected, last sync, what's waiting, how the move went
    POST   /api/v1/tasks/reminders/sync    the iPhone app: everything in Reminders in, what to change there out (reminders.py)
    POST   /api/v1/tasks/reminders/lost    the iPhone app: it isn't allowed to use Reminders any more
    POST   /api/v1/tasks/reminders/undo    back to SirisOS's own list
    POST   /api/v1/tasks/reminders/checked the move went well: put its card away
    POST   /api/v1/tasks/reminders/held    many reminders went at once: {action: remove | restore}
    POST   /api/v1/tasks/{id}/snooze      {until: "tomorrow" | "weekend" | "next-week" | YYYY-MM-DD, time?: HH:MM}
"""

from __future__ import annotations

import re
from typing import Any, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from app.auth import device_of, require_user
from app.hub import sirisai_api
from app.hub.service import Hub, get_hub
from app.tasks import reminders, service, sorting, store
from app.services.inputs import IsoDay

router = APIRouter(prefix="/api/v1/tasks", tags=["tasks"], dependencies=[Depends(require_user)])


class NewTask(BaseModel):
    text: str | None = Field(default=None, max_length=400, description="Free text like 'remind me to pay rego on Friday'.")
    title: str | None = Field(default=None, max_length=300)
    # 8.21: a new task is due today unless it says when, or `due` is sent: a date, or null for no date ("someday").
    due: IsoDay | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    time: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    repeat: store.Repeat = "none"
    notes: str = Field(default="", max_length=2000)
    area: Literal["work", "personal"] | None = None


class Change(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    due: IsoDay | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    time: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    repeat: store.Repeat | None = None
    notes: str | None = Field(default=None, max_length=2000)
    area: Literal["work", "personal"] | None = None
    project: str | None = Field(default=None, max_length=200, description="A Siris project's title, or null for none. In SirisOS only.")


class Held(BaseModel):
    action: Literal["remove", "restore"]


class Snooze(BaseModel):
    until: str = Field(pattern=r"^(tomorrow|weekend|next-week|\d{4}-\d{2}-\d{2})$")
    time: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$", description="A new time as well; left as it is without one.")


class Many(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=500)
    action: Literal["done", "delete", "move", "area", "project"]
    until: str | None = Field(default=None, pattern=r"^(tomorrow|weekend|next-week|\d{4}-\d{2}-\d{2})$", description="For move: when, or null for no date.")
    area: Literal["work", "personal"] | None = None
    project: str | None = Field(default=None, max_length=200, description="For project: its title, or null for none.")


class Done(BaseModel):
    note: str | None = Field(default=None, max_length=200)
    title: str | None = Field(default=None, max_length=500)


# -- Home Assistant lists (9.9, SirisAI 6.97) -------------------------------------------------------

_LIST_ID = re.compile(r"todo\.[a-z0-9_]{1,80}")  # Home Assistant's entity ids, and nothing else in the path


class ListItemIn(BaseModel):
    item: str = Field(min_length=1, max_length=200)
    done: bool = True


@router.get("/lists")
async def home_lists(hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    """Home Assistant's to-do lists (a shopping list, chores), through SirisAI."""
    try:
        body = await sirisai_api.get(hub, "/siris/hub/v1/lists", timeout=10.0)
    except sirisai_api.SirisAIError:
        body = None
    return body or {"guest_mode": False, "available": False, "lists": []}


@router.post("/lists/{entity_id}/items")
async def home_list_add(entity_id: str, body: ListItemIn, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    if not _LIST_ID.fullmatch(entity_id):
        raise HTTPException(status_code=404, detail="No such list.")
    try:
        return await sirisai_api.post(hub, f"/siris/hub/v1/lists/{entity_id}/items", json={"item": body.item.strip()}, timeout=10.0)
    except sirisai_api.SirisAIError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from None


@router.post("/lists/{entity_id}/done")
async def home_list_done(entity_id: str, body: ListItemIn, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    if not _LIST_ID.fullmatch(entity_id):
        raise HTTPException(status_code=404, detail="No such list.")
    try:
        return await sirisai_api.post(hub, f"/siris/hub/v1/lists/{entity_id}/items/done", json={"item": body.item, "done": body.done}, timeout=10.0)
    except sirisai_api.SirisAIError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from None


# -- your own lists, which SirisAI keeps (NEXT_VERSION, SirisAI 4.130.0): a packing list, a camping checklist --------------

_OWN_ID = re.compile(r"[a-z0-9]{1,40}")


class OwnListIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    items: list[str] = Field(default_factory=list, max_length=150)


async def _own_list(hub: Hub, method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    try:
        response = await sirisai_api.raw(hub, method, f"/siris/hub/v1/lists/own{path}", timeout=20.0, json=body)
    except sirisai_api.SirisAIError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from None
    try:
        found = response.json()
    except ValueError:
        found = {}
    if response.status_code >= 400:
        said = found.get("detail") if isinstance(found, dict) else None
        raise HTTPException(status_code=502 if response.status_code in (401, 500) else response.status_code,
                            detail=said if isinstance(said, str) else "SirisAI couldn't do that.")
    return found


def _own_id(list_id: str) -> str:
    if not _OWN_ID.fullmatch(list_id):
        raise HTTPException(status_code=404, detail="No such list.")
    return list_id


@router.post("/lists/own")
async def own_list_make(body: OwnListIn, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    """Start a list of your own. A packing list with nothing given starts with what the next trip needs."""
    return await _own_list(hub, "POST", "", body.model_dump())


@router.post("/lists/own/restore")
async def own_list_restore(hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    """Bring back the one deleted last."""
    return await _own_list(hub, "POST", "/restore")


@router.delete("/lists/own/{list_id}")
async def own_list_delete(list_id: str, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    return await _own_list(hub, "DELETE", f"/{_own_id(list_id)}")


@router.post("/lists/own/{list_id}/again")
async def own_list_again(list_id: str, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    """Untick everything, to use it another time."""
    return await _own_list(hub, "POST", f"/{_own_id(list_id)}/again")


@router.post("/lists/own/{list_id}/items")
async def own_list_add(list_id: str, body: ListItemIn, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    return await _own_list(hub, "POST", f"/{_own_id(list_id)}/items", {"item": body.item.strip()})


@router.post("/lists/own/{list_id}/done")
async def own_list_done(list_id: str, body: ListItemIn, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    """Tick an item, or untick it with `done` false."""
    return await _own_list(hub, "POST", f"/{_own_id(list_id)}/items/done", {"item": body.item, "done": body.done})


@router.post("/lists/own/{list_id}/remove")
async def own_list_remove(list_id: str, body: ListItemIn, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    return await _own_list(hub, "POST", f"/{_own_id(list_id)}/items/remove", {"item": body.item})


# -- Apple Reminders (12.91.0) ----------------------------------------------------------------------------------


def _phone(authorization: str | None = Header(default=None)) -> str:
    device = device_of(authorization)
    if device is None:
        raise HTTPException(status_code=403, detail="Only the SirisOS app on your iPhone can do that.")
    return device


@router.get("/reminders")
def reminders_status() -> dict[str, Any]:
    return reminders.status()


@router.post("/reminders/sync")
def reminders_sync(body: reminders.Snapshot, later: BackgroundTasks, device: str = Depends(_phone), hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    """The app sends everything in Reminders, does each of `ops`, and sends it all again until there are none."""
    from app.devices import service as devices

    label = next((d.name for d in devices.devices() if d.id == device), "")
    out = reminders.sync(body, device, label)
    if out["connected"] and not out["ops"]:
        later.add_task(sorting.quietly, hub)
    return out


@router.post("/reminders/lost")
def reminders_lost(device: str = Depends(_phone)) -> dict[str, Any]:
    reminders.lost(device)
    return {"ok": True}


@router.post("/reminders/undo")
def reminders_undo() -> dict[str, Any]:
    try:
        return reminders.undo()
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None


@router.post("/reminders/checked")
def reminders_checked() -> dict[str, Any]:
    reminders.checked()
    return reminders.status()


@router.post("/reminders/held")
def reminders_held(body: Held) -> dict[str, Any]:
    return reminders.settle_held(body.action)


@router.get("")
async def list_tasks(hub: Hub = Depends(get_hub), all: bool = False) -> dict[str, Any]:
    """At the weekend, work tasks are left out unless ?all=true (9.51). In your time off they stay on this page."""
    return await service.collect(hub, include_work=all or not service.weekend(service.today()))


@router.post("")
def add_task(body: NewTask) -> dict[str, Any]:
    if body.text and body.text.strip():
        task = service.parse(body.text)
        task.area = body.area
        if "due" in body.model_fields_set:
            task.due = body.due
    elif body.title and body.title.strip():
        task = store.Task(title=body.title.strip(), due=body.due, time=body.time, repeat=body.repeat, notes=body.notes, area=body.area)
    else:
        raise HTTPException(status_code=422, detail="Give the task a title.")
    if "due" not in body.model_fields_set or task.repeat != "none":
        service.due_today_unless_said(task)
    return service.add(task).model_dump()


@router.post("/many")
def change_many(body: Many) -> dict[str, Any]:
    """12.65: several at once: {ids, action: done | delete | move | area | project, until?, area?, project?}. One save, so Undo takes it all back."""
    if body.action == "area" and body.area is None:
        raise HTTPException(status_code=422, detail="Say work or personal.")
    try:
        until = service.snooze_target(body.until).isoformat() if body.until else None
    except ValueError:
        raise HTTPException(status_code=422, detail=f"{body.until} isn't a real date.") from None
    out = service.many(body.ids, body.action, until, body.area, (body.project or "").strip() or None)
    if not out["changed"]:
        raise HTTPException(status_code=404, detail="Those tasks have gone: they were done or deleted somewhere else.")
    # What to undo it with (/api/v1/changes/{id}/undo).
    from app import changes

    return {**out, "undo": changes.latest("tasks.json")}


@router.patch("/{task_id}")
def change_task(task_id: str, body: Change) -> dict[str, Any]:
    try:
        return service.update(task_id, body.model_dump(exclude_unset=True)).model_dump()
    except service.NotFound:
        raise HTTPException(status_code=404, detail="Only tasks added in SirisOS can be edited here.") from None


@router.delete("/{task_id}")
def delete_task(task_id: str) -> dict[str, Any]:
    try:
        service.delete(task_id)
    except service.NotFound:
        raise HTTPException(status_code=404, detail="No such task.") from None
    return {"removed": True}


@router.post("/{task_id}/done")
async def complete_task(task_id: str, body: Done | None = None, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    try:
        return await service.complete(hub, task_id, note=body.note if body else None, title=body.title if body else None)
    except service.NotFound:
        raise HTTPException(status_code=404, detail="No such task.") from None
    except sirisai_api.SirisAIError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from None


@router.post("/{task_id}/snooze")
def snooze_task(task_id: str, body: Snooze) -> dict[str, Any]:
    try:
        return service.snooze(task_id, service.snooze_target(body.until), body.time)
    except service.NotFound:
        raise HTTPException(status_code=404, detail="No such task.") from None
    except ValueError:
        raise HTTPException(status_code=422, detail=f"{body.until} isn't a real date.") from None
