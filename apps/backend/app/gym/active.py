"""The workout in progress, shared between every screen that shows it (12.26).

Until now a workout being logged lived only in the browser that started it, so one started on the iPhone didn't show
on the PC, and the Watch app and the phone each had their own. This keeps one copy on the server: whoever changes it
puts the whole workout back with the number of the copy they changed (`base`). If someone else changed it first the
put is refused with the newer copy, and the sender merges and tries again. Live heart rate and calories from the
Watch ride along, in memory only.
"""
from __future__ import annotations

import json
import threading
import time
from typing import Any

from pydantic import BaseModel, Field

from app.services import json_store
from app.gym import store

MAX_BYTES = 600_000
VITALS_FRESH_S = 30
_vitals: dict[str, Any] | None = None
_changing = threading.Lock()


class ActivePut(BaseModel):
    session: dict[str, Any]
    plan: dict[str, Any] | None = None
    rest: dict[str, Any] | None = None
    base: int | None = Field(default=None, ge=0)  # the copy this was changed from; None: just take it
    by: str = Field(default="", max_length=40)  # "web", "watch": who changed it, so they needn't read their own change back


class Vitals(BaseModel):
    session: str = Field(max_length=40)
    hr: float | None = Field(default=None, ge=0, le=300)
    kcal: float | None = Field(default=None, ge=0, le=20000)


def _path():
    return store._path().parent / "gym-active.json"


def _empty() -> dict[str, Any]:
    return {"session": None, "plan": None, "rest": None, "rev": 0, "updated_at": None, "by": "", "ended": None}


def _read() -> dict[str, Any]:
    try:
        doc = json_store.read(_path(), {})
        return {**_empty(), **doc} if isinstance(doc, dict) else _empty()
    except (OSError, ValueError):
        return _empty()


def _write(doc: dict[str, Any]) -> None:
    json_store.write(_path(), doc, merge=False)  # `rev` settles two at once (put): a mix of two copies would be neither


def load() -> dict[str, Any]:
    doc = _read()
    v = _vitals
    live = v if v and doc["session"] and v["session"] == doc["session"].get("id") and time.time() - v["t"] < VITALS_FRESH_S else None
    return {**doc, "vitals": {"hr": live["hr"], "kcal": live["kcal"], "at": live["at"]} if live else None}


class Conflict(Exception):
    pass


def put(body: ActivePut) -> dict[str, Any]:
    sid = body.session.get("id")
    if not isinstance(sid, str) or not sid or len(sid) > 40 or not isinstance(body.session.get("started_at"), str):
        raise ValueError("A workout needs an id and a start time.")
    if not isinstance(body.session.get("entries", []), list):
        raise ValueError("A workout's entries are a list.")
    if len(json.dumps(body.model_dump())) > MAX_BYTES:
        raise ValueError("That workout is too big.")
    with _changing:  # 12.63: checking the copy and saving the new one are one step
        return _put(body, sid)


def _put(body: ActivePut, sid: str) -> dict[str, Any]:
    doc = _read()
    ended = doc.get("ended") or {}
    if doc["session"] is None and ended.get("id") == sid:
        raise Conflict()  # finished or discarded somewhere else: don't bring it back
    if doc["session"] is not None and body.base is not None and body.base != doc["rev"]:
        raise Conflict()
    same = doc["session"] is not None and doc["session"].get("id") == sid
    doc = {"session": body.session, "plan": body.plan if body.plan is not None else (doc["plan"] if same else None),
           "rest": body.rest, "rev": doc["rev"] + 1, "updated_at": store.now(), "by": body.by, "ended": doc.get("ended")}
    _write(doc)
    return load()


def end(session_id: str | None, how: str, by: str) -> dict[str, Any]:
    """Finished or discarded: nothing is in progress any more. The id is remembered so a screen that still holds the
    workout knows to let go of it, not to put it back."""
    with _changing:
        return _end(session_id, how, by)


def _end(session_id: str | None, how: str, by: str) -> dict[str, Any]:
    doc = _read()
    if doc["session"] is not None and session_id and doc["session"].get("id") != session_id:
        return load()  # that one already went; a different workout is in progress now
    sid = session_id or (doc["session"] or {}).get("id")
    doc = {**_empty(), "rev": doc["rev"] + 1, "updated_at": store.now(), "by": by,
           "ended": {"id": sid, "how": how, "at": store.now()} if sid else doc.get("ended")}
    _write(doc)
    return load()


def set_vitals(v: Vitals) -> None:
    global _vitals
    _vitals = {"session": v.session, "hr": v.hr, "kcal": v.kcal, "at": store.now(), "t": time.time()}
