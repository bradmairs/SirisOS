"""11.3: SirisOS doing more of the thinking.

    POST /api/v1/capture/route     {text}: file one line where it belongs (or {handled: false}: a note for Siris)
    POST /api/v1/capture/undo      {undo}: take back what route did
    GET  /api/v1/plan/today        today's tasks fitted into the calendar's free time
    GET  /api/v1/home/usage        what Home has learned about the cards you use, by part of the day
    POST /api/v1/home/usage        {events: [{phase, widget, kind: seen|tap|visit, interactive?}]}  (11.10: visit, a section opened)
    PUT  /api/v1/home/usage        {on}: learn from what I use, or not
    PUT  /api/v1/home/usage/menu   {hidden: [section ids]}: sections the side menu leaves out (11.11)
    GET  /api/v1/features          sections and cards not used in three months, and the ones removed (12.19)
    GET  /api/v1/features/parts    every tool, tab and page inside a section, and how many days each was used (12.67)
    POST /api/v1/features/seen     {present: [{id, kind, label, section?}], used: [ids]}
    POST /api/v1/features/decide   {id, choice: keep | remove | later | restore}
    GET  /api/v1/patterns          patterns across sections (?fresh=1 to work them out again now)
    GET  /api/v1/goals/steer       each yearly goal's pace, projected finish and, if it's behind, a step this week
    GET  /api/v1/away              after 20 hours away, what changed and what's waiting ({away: false} otherwise)
    POST /api/v1/away/done         {keys}: got it (marks them seen)
    GET  /api/v1/facts?topic=      SirisOS's own data for SirisAI: spending, budget, subscriptions, meals, goals, plan, walks, tasks

11.4, working offline:

    POST /api/v1/assistant/ask-later  {prompt, conversation_id?, asked_at?}: a question asked offline (answered in the background, pushed)
    GET  /api/v1/assistant/asked      the questions asked offline and their answers
    GET  /api/v1/brain/recent         the most recently updated Siris notes, for Get ready for offline
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field

from app.assist import away, capture, dayplan, facts, featureuse, goals_steer, homeuse, patterns
from app.auth import require_user
from app.hub.service import Hub, get_hub

router = APIRouter(prefix="/api/v1", tags=["assist"], dependencies=[Depends(require_user)])


def _now() -> datetime:
    from app.brief.service import zone

    return datetime.now(zone())


class CaptureIn(BaseModel):
    text: str = Field(min_length=1, max_length=300)


class UndoIn(BaseModel):
    undo: dict[str, Any]


class UsageEvent(BaseModel):
    phase: str = Field(max_length=20)
    widget: str = Field(min_length=1, max_length=80)
    kind: Literal["seen", "tap", "visit"]  # 11.10: visit, a section opened (widget is its path)
    interactive: bool = False


class UsageIn(BaseModel):
    events: list[UsageEvent] = Field(max_length=200)


class OnIn(BaseModel):
    on: bool


class KeysIn(BaseModel):
    keys: list[str] = Field(default_factory=list, max_length=200)


@router.post("/capture/route")
async def route_capture(body: CaptureIn, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    return await capture.route(hub, body.text, _now())


@router.post("/capture/undo")
async def undo_capture(body: UndoIn) -> dict[str, Any]:
    return {"undone": await capture.undo(body.undo)}


@router.get("/plan/today")
async def plan_today(hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    return await dayplan.today(hub, _now())


@router.get("/home/usage")
def get_usage() -> dict[str, Any]:
    return homeuse.learned(_now().date())


@router.post("/home/usage")
def post_usage(body: UsageIn) -> dict[str, Any]:
    from app.home import context

    now = _now()
    phase = context.phase(now)  # 11.10: a visit's part of the day is the server's, from Times of day
    homeuse.record([{**e.model_dump(), **({"phase": phase} if e.kind == "visit" else {})} for e in body.events], now.date())
    visits = [e.widget for e in body.events if e.kind == "visit"]
    if visits:  # 12.19: opening a section is using it
        featureuse.record([], visits, now.date())
    return {"ok": True}


class FeatureIn(BaseModel):
    id: str = Field(min_length=1, max_length=160)
    kind: Literal["section", "sub", "tab", "page"] = "sub"
    label: str = Field(default="", max_length=120)
    section: str | None = Field(default=None, max_length=120)


class FeaturesSeen(BaseModel):
    present: list[FeatureIn] = Field(default_factory=list, max_length=300)
    used: list[str] = Field(default_factory=list, max_length=300)


class FeatureChoice(BaseModel):
    id: str = Field(min_length=1, max_length=160)
    choice: Literal["keep", "remove", "later", "restore"]


@router.get("/features")
def features() -> dict[str, Any]:
    return featureuse.overview(_now().date())


@router.get("/features/parts")
def feature_parts() -> dict[str, Any]:
    return featureuse.parts(_now().date())


@router.post("/features/seen")
def features_seen(body: FeaturesSeen) -> dict[str, bool]:
    featureuse.record([p.model_dump() for p in body.present], [u[:160] for u in body.used], _now().date())
    return {"ok": True}


@router.post("/features/decide")
def features_decide(body: FeatureChoice) -> dict[str, Any]:
    try:
        return featureuse.decide(body.id, body.choice, _now().date())
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="SirisOS doesn't know that one.") from exc


class MenuIn(BaseModel):
    hidden: list[str] = Field(default_factory=list, max_length=40)


@router.put("/home/usage/menu")
def put_menu(body: MenuIn) -> dict[str, Any]:
    """11.11: the sections the side menu leaves out (Home can't be)."""
    homeuse.set_menu_hidden(body.hidden)
    return homeuse.learned(_now().date())


@router.put("/home/usage")
def put_usage(body: OnIn) -> dict[str, Any]:
    homeuse.set_on(body.on)
    return homeuse.learned(_now().date())


@router.get("/patterns")
async def get_patterns(fresh: bool = False, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    doc = await patterns.current(hub, _now(), fresh=fresh)
    return {k: doc.get(k) for k in ("at", "patterns", "days", "sources")}


@router.get("/goals/steer")
async def steer(hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    return await goals_steer.overview(hub, _now().date())


@router.get("/away")
async def get_away(hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    return await away.summary(hub, _now())


@router.post("/away/done")
def away_done(body: KeysIn) -> dict[str, Any]:
    away.done(body.keys, _now())
    return {"ok": True}


@router.post("/away/touch")
def away_touch() -> dict[str, Any]:
    """The app is open (no summary showing): the clock starts again."""
    away.touch(_now())
    return {"ok": True}


@router.get("/facts")
async def get_facts(topic: str, q: str | None = None, period: str | None = None, start: str | None = None, end: str | None = None,
                    hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    now = _now()
    try:
        return {"topic": topic, **(await facts.answer(hub, topic, now.date(), now, q, period, start, end))}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


# 11.4: working offline.

class AskLaterIn(BaseModel):
    prompt: str = Field(min_length=1, max_length=4000)
    conversation_id: str | None = Field(default=None, max_length=80)
    asked_at: str | None = Field(default=None, max_length=40)


@router.post("/assistant/ask-later", status_code=202)
async def ask_later(body: AskLaterIn, background: BackgroundTasks, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    """A question asked offline: SirisAI answers it in the background and the answer comes as a notification."""
    from app.assist import asklater

    background.add_task(asklater.answer, hub, body.prompt, body.conversation_id, body.asked_at)
    return {"asking": True}


@router.get("/assistant/asked")
def asked() -> dict[str, Any]:
    from app.assist import asklater

    return {"asked": list(reversed(asklater.history()))[:20]}


@router.get("/brain/recent")
async def brain_recent(limit: int = 30, hub: Hub = Depends(get_hub)) -> list[dict[str, Any]]:
    """The most recently updated Siris notes (titles), for Get ready for offline."""
    from app.hub import sirisai_api

    found = await sirisai_api.get(hub, "/siris/brain/recent", params={"limit": max(1, min(30, limit))}, timeout=15.0)
    return [{"title": n.get("title")} for n in (found or []) if isinstance(n, dict) and n.get("title")]
