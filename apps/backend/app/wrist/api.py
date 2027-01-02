"""SirisOS on the Apple Watch (NEXT_VERSION): one small answer for its screens and watch face, one way to log from it, and
asking SirisAI. The Watch never comes here itself: the iPhone app asks for it, signed in as its device.

    GET  /api/v1/watch                     readiness, battery, strain, today's habits, water so far and last night's sleep tags
    POST /api/v1/watch/log                 {id, kind: "habit" | "water" | "tag", date, ...}: one tap. The same id twice counts once.
    POST /api/v1/watch/ask                 {id, text, conversation_id?} -> the answer, or done: false to come back for it
    GET  /api/v1/watch/ask/{id}            the answer, when it's ready (waits up to 15 seconds)
    POST /api/v1/watch/ask/{id}/answer     {yes, pin?}: yes or no to what SirisAI wants to do
"""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import BaseModel, Field, SecretStr

from app import quiet
from app.auth import require_user
from app.hub import sirisai_api
from app.hub.service import Hub, get_hub
from app.services.inputs import IsoDay
from app.wrist import asks

router = APIRouter(prefix="/api/v1/watch", tags=["watch"], dependencies=[Depends(require_user)])

TAGS = "/siris/hub/v1/health/tags"
ID = r"^[A-Za-z0-9-]{8,64}$"


async def _tags(hub: Hub) -> dict[str, Any] | None:
    body = await sirisai_api.get(hub, TAGS, timeout=8.0)
    if not isinstance(body, dict) or not isinstance(body.get("tags"), list) or not body.get("date"):
        return None
    return {"date": body["date"], "list": [{"key": t["key"], "label": t["label"], "on": bool(t.get("on")), "front": bool(t.get("front", True)),
                                            "from_health": t.get("source") == "apple_health"} for t in body["tags"]]}


def _habits() -> list[dict[str, Any]]:
    from app.mind import service as mind

    return [{"id": h["id"], "name": h["name"], "done": bool(h["today"]), "streak": int(h.get("streak") or 0)}
            for h in mind.habits(mind.today()) if h.get("due_today", True) or h["today"]]


@router.get("")
async def watch(hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    from app.brief.service import zone
    from app.health import service as health
    from app.mind import service as mind

    async def part(coro):
        try:
            return await asyncio.wait_for(coro, 10.0)
        except Exception:  # noqa: BLE001 - the Watch shows what it can
            quiet.note()
            return None

    body, tags, _ = await asyncio.gather(part(health.overview(hub)), part(_tags(hub)), part(mind.tick_from_health(hub)))
    body = body or {}
    r, e, s = body.get("readiness") or {}, body.get("energy") or {}, body.get("strain") or {}
    now = datetime.now(zone())
    return {
        "at": now.isoformat(timespec="seconds"), "date": now.date().isoformat(),
        "readiness": {"score": r["score"], "band": r.get("band"), "without_sleep": bool(r.get("without_sleep"))} if r.get("score") is not None else None,
        "battery": {"now": e["now"], "band": e.get("band")} if e.get("now") is not None else None,
        "strain": {"today": s["today"], "target": s.get("target")} if s.get("today") is not None else None,
        "habits": _habits(),
        "water_ml": (body.get("logged") or {}).get("water_ml") if body.get("logged") else None,
        "can_log": bool(body.get("logged")),  # false in guest mode, and when SirisAI can't be reached
        "tags": tags,
    }


class LogIn(BaseModel):
    id: str = Field(pattern=ID)
    kind: Literal["habit", "water", "tag"]
    date: IsoDay = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")  # the day it was tapped; for a tag, the evening it's about
    item: str = Field(default="", max_length=80)  # the habit's id, or the tag's key
    on: bool = True
    amount: int = Field(default=0, ge=-1000, le=1000)  # water, in ml; less than 0 takes it back


_done: OrderedDict[str, None] = OrderedDict()  # the last taps, so one sent twice counts once
_water = asyncio.Lock()  # water adds up, so the same tap sent twice at once waits for the first


@router.post("/log")
async def log(body: LogIn, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    if body.kind == "water":
        async with _water:
            await _once(body, hub)
    else:
        await _once(body, hub)
    return {"ok": True}


async def _once(body: LogIn, hub: Hub) -> None:
    if body.id in _done:
        return
    await _log(body, hub)
    _done[body.id] = None
    while len(_done) > 500:
        _done.popitem(last=False)


async def _log(body: LogIn, hub: Hub) -> None:
    from app.health import service as health
    from app.mind import service as mind

    today = mind.today().isoformat()
    if body.date > today:
        raise HTTPException(status_code=422, detail="That day hasn't happened yet.")
    try:
        if body.kind == "habit":
            if mind.mark_habit(body.item, body.on, body.date) is None:
                raise HTTPException(status_code=404, detail="That habit isn't on your list any more.")
        elif body.kind == "water":
            if not body.amount:
                raise HTTPException(status_code=422, detail="How much water?")
            if body.date != today:  # water only ever goes on today: it waited too long
                raise HTTPException(status_code=409, detail="That water was for an earlier day, so it wasn't logged.")
            await health.tool(hub, "health_log", {"kind": "water", "amount": body.amount})
        else:
            resp = await sirisai_api.raw(hub, "PUT", TAGS, json={"date": body.date, "tags": {body.item: body.on}})
            if resp.status_code >= 400:
                raise HTTPException(status_code=422 if resp.status_code == 422 else 502, detail="SirisAI couldn't save that tag.")
    except sirisai_api.SirisAIError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from None


class AskIn(BaseModel):
    id: str = Field(pattern=ID)
    text: str = Field(min_length=1, max_length=2000)
    conversation_id: str | None = Field(default=None, max_length=200)


class AnswerIn(BaseModel):
    yes: bool
    pin: SecretStr | None = Field(default=None, max_length=32)


@router.post("/ask")
async def ask(body: AskIn, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    from app.everyday import gifts

    text = body.text.strip()
    if not text:
        raise HTTPException(status_code=422, detail="Nothing to ask.")
    if asks.get(body.id) is None:
        gifts.from_text(text, "chat")
    return await asks.state(asks.ask(hub, body.id, text, body.conversation_id))


def _found(ask_id: str) -> asks.Ask:
    found = asks.get(ask_id)
    if found is None:
        raise HTTPException(status_code=404, detail="SirisOS has restarted since. The answer may be in SirisAI's chats.")
    return found


@router.get("/ask/{ask_id}")
async def asked(ask_id: Annotated[str, Path(pattern=ID)]) -> dict[str, Any]:
    return await asks.state(_found(ask_id))


@router.post("/ask/{ask_id}/answer")
async def answer(ask_id: Annotated[str, Path(pattern=ID)], body: AnswerIn, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    found = _found(ask_id)
    asks.answer(hub, found, body.yes, body.pin.get_secret_value() if body.pin else None)
    return await asks.state(found)
