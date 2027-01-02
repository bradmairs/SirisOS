"""A glance for an iPhone Home Screen widget (9.4). A web app can't make a widget, but Scriptable (or Shortcuts) can
draw one from a small feed. The feed is read-only and opens with its own key, not your sign-in: make one in Settings,
paste it into the widget script, and make a new one (which stops the old) if a phone is lost.

    GET    /api/v1/glance?key=     the next event, tasks today, readiness, the next workout, habits, a rest running,
                                   a renewal due within 30 days
    GET    /api/v1/glance/app      the same, for the iPhone app's own widgets (12.49), signed in with its device's
                                   session; adds the year's goals that are tracked, and (12.50) the last 7 days of
                                   health, today's agenda, each habit and the gym week, for the app's charts; and
                                   (12.87.0) the tasks themselves, energy, the plants to water and the next bins
    GET    /api/v1/glance/key      whether a key is set (signed in)
    POST   /api/v1/glance/key      a new key, shown once (signed in)
    DELETE /api/v1/glance/key      stop the widget (signed in)
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import secrets
import time
from datetime import datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from app import quiet
from app.auth import require_user
from app.hub.service import Hub, get_hub
from app.services import json_store

router = APIRouter(prefix="/api/v1/glance", tags=["glance"])


def _path():
    return json_store.data_path("SIRISOS_GLANCE_PATH", "glance.json")


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def _stored() -> dict[str, Any]:
    return json_store.read(_path(), {})


@router.get("/key", dependencies=[Depends(require_user)])
def key_status() -> dict[str, Any]:
    s = _stored()
    return {"set": bool(s.get("hash")), "created": s.get("created")}


@router.post("/key", dependencies=[Depends(require_user)])
def new_key() -> dict[str, Any]:
    key = "glance_" + secrets.token_urlsafe(24)
    json_store.write(_path(), {"hash": _hash(key), "created": datetime.now().isoformat(timespec="seconds")})
    return {"key": key}


@router.delete("/key", dependencies=[Depends(require_user)])
def drop_key() -> dict[str, Any]:
    json_store.write(_path(), {})
    return {"set": False}


async def _quiet(coro, seconds: float = 5.0):
    try:
        return await asyncio.wait_for(coro, seconds)
    except Exception:  # noqa: BLE001 - a widget shows what it can
        quiet.note()
        return None


def _safe(fn):
    try:
        return fn()
    except Exception:  # noqa: BLE001
        quiet.note()
        return None


@router.get("")
async def glance(key: str = Query(default="", max_length=100), hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    stored = _stored().get("hash")
    if not stored or not key or not hmac.compare_digest(stored, _hash(key)):
        raise HTTPException(status_code=401, detail="Make a widget key in SirisOS Settings.")
    return await _feed(hub)


@router.get("/app", dependencies=[Depends(require_user)])
async def app_glance(hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    """12.49: the iPhone app's Home Screen and Lock Screen widgets. No widget key: the app signs in as its device."""
    out = await _feed(hub, energy=True)
    goals_now, days, agenda, task_list, plants = await asyncio.gather(
        _quiet(_goals(hub), 8.0), _quiet(_days(hub), 8.0), _quiet(_agenda(hub)), _quiet(_task_list(hub)), _quiet(_plants(hub)))
    out.update(goals=goals_now, days=days, agenda=agenda, habit_list=_safe(_habit_list), gym_week=_safe(_gym_week), sleep_goal=8,
               task_list=task_list, plants=plants, bins=_safe(_bins))
    return out


# 12.87.0: the Tasks, Energy, Plants and Bin night widgets.
async def _task_list(hub: Hub) -> list[dict[str, Any]]:
    """What's overdue, then today's, then the rest of the week's, at most 8: enough to tick one off from a widget."""
    from app.tasks import service as tasks

    groups = (await tasks.collect(hub))["groups"]
    return [{"id": t["id"], "title": t["title"], "due": t["due"], "time": t["time"], "group": g}
            for g in ("overdue", "today", "week") for t in groups[g]][:8]


async def _plants(hub: Hub) -> dict[str, Any]:
    """The plants to water today, and the next one after them. `of` is how many there are: 0 is none added yet."""
    from app.plants import service as plants
    from app.tasks import service as tasks

    every = (await plants.overview(hub, tasks.today()))["plants"]
    waiting = next((p for p in every if p["state"] != "due" and p["days"] > 0), None)
    return {"of": len(every), "due": [{"id": p["id"], "name": p["name"], "late": max(0, -p["days"])} for p in every if p["state"] == "due"],
            "next": {"name": waiting["name"], "days": waiting["days"]} if waiting else None}


def _bins() -> dict[str, Any] | None:
    """The next collection: which bins, and how many days away. None when no bins are set."""
    from app.brief.service import zone
    from app.household import bins

    today = datetime.now(zone()).date()
    found = bins.next_collection(today)
    if not found:
        return None
    day, kinds = found
    return {"date": day.isoformat(), "days": (day - today).days, "kinds": kinds, "text": bins.words(kinds).capitalize()}


# 12.50: the series the app's widgets draw. Each part is None when its source didn't answer in time.
DAY_KEYS = ("steps", "sleep_hours", "exercise_minutes", "mindful_minutes", "active_energy", "resting_heart_rate", "rested")


async def _days(hub: Hub) -> list[dict[str, Any]] | None:
    """The last 7 days, oldest first, today last (so far): the numbers the Sleep and Activity widgets chart."""
    from app.brief.service import zone
    from app.hub import sirisai_api

    today = datetime.now(zone()).date()
    body = await sirisai_api.get(hub, "/siris/hub/v1/health/days", params={"days": 8})
    if body is None:
        return None
    by_date = {str(d.get("date"))[:10]: d.get("metrics") or {} for d in body.get("days") or []}
    out = []
    for i in range(6, -1, -1):
        day = (today - timedelta(days=i)).isoformat()
        m = by_date.get(day, {})
        out.append({"date": day, **{k: (float(m[k]) if isinstance(m.get(k), (int, float)) else None) for k in DAY_KEYS}})
    return out


async def _agenda(hub: Hub) -> list[dict[str, Any]] | None:
    """What's left on today's calendar (and anything still running), at most 6."""
    from app.brief.service import zone
    from app.calendar import service as calendar

    now = datetime.now(zone())
    today = now.date()
    cal = await calendar.events(hub, today, today + timedelta(days=1))
    if cal.get("events") is None:
        return None
    timed = [e for e in cal["events"] if len(str(e.get("start", ""))) > 10 and str(e["start"])[:10] == today.isoformat()]
    left = [e for e in timed if str(e.get("end") or e["start"]) >= now.isoformat()[:16]]
    left.sort(key=lambda e: str(e["start"]))
    return [{"title": e.get("summary") or "Busy", "start": e["start"], "end": e.get("end"), "location": e.get("location") or None}
            for e in left[:6]]


def _habit_list() -> list[dict[str, Any]] | None:
    from app.mind import service as mind

    today = mind.today()
    hs = [h for h in mind.habits(today) if h.get("due_today", True) or h["today"]]
    return [{"name": h["name"], "done": bool(h["today"]), "streak": int(h.get("streak") or 0)} for h in hs[:8]]


def _gym_week() -> dict[str, Any] | None:
    """This week, Monday first: which days had a workout, and how many the routine has a week."""
    from app.brief.service import zone
    from app.gym import service as gym, store as gym_store

    doc = gym_store.load()
    today = datetime.now(zone()).date()
    monday = today - timedelta(days=today.weekday())
    trained = {gym.day_of(s.started_at) for s in gym_store.counted(doc)}
    active = next((r for r in doc.routines if r.active), None)
    return {"days": [(monday + timedelta(days=i)).isoformat() in trained for i in range(7)], "today": today.weekday(),
            "per_week": len(active.days) if active and active.days else None}


async def _goals(hub: Hub) -> list[dict[str, Any]] | None:
    """The year's goals with a number to show, the ones that need a push first (behind, then on track), at most 4."""
    from app.goals import service as goals

    o = await goals.overview(hub)
    rank = {"behind": 0, "on_track": 1, "open": 2}
    shown = [g for g in o.get("goals") or [] if g.get("target") and not g.get("done") and g.get("state") in rank]
    shown.sort(key=lambda g: (rank[g["state"]], g.get("percent") or 0))
    # The widget shows "value of target unit" and has no words for a mood, so a mood goal goes as how close it is.
    shown = [{**g, "value": g.get("percent"), "target": 100, "unit": "%"} if g.get("kind") == "mood_avg" else g for g in shown[:4]]
    return [{"id": g["id"], "title": g["title"], "value": g.get("value"), "target": g.get("target"), "unit": g.get("unit") or "",
             "percent": g.get("percent") or 0, "state": g["state"], "per": g.get("per"),
             "today_logged": g.get("today_logged")} for g in shown]


async def _feed(hub: Hub, energy: bool = False) -> dict[str, Any]:
    from app.brief.service import zone

    now = datetime.now(zone())
    today = now.date()
    out: dict[str, Any] = {"at": now.isoformat(timespec="minutes"), **({"energy": None} if energy else {})}

    async def tasks_part():
        from app.tasks import service as tasks

        listing = await tasks.collect(hub, today)
        due = listing["groups"]["overdue"] + listing["groups"]["today"]
        return {"count": len(due), "next": (due[0].get("title") if due else None)}

    async def event_part():
        from app.calendar import service as calendar

        cal = await calendar.events(hub, today, today + timedelta(days=1))
        upcoming = sorted((e for e in cal.get("events") or [] if len(str(e.get("start", ""))) > 10 and str(e["start"]) >= now.isoformat()[:16]),
                          key=lambda e: str(e["start"]))
        return {"title": upcoming[0].get("summary"), "start": upcoming[0]["start"]} if upcoming else None

    async def readiness_part():
        from app.health import service as health

        body = await health.today(hub)  # readiness and energy come together: one ask of SirisAI for both
        r, e = body.get("readiness"), body.get("energy")
        if energy and e:
            out["energy"] = {"now": e.get("now"), "start": e.get("start"), "band": e.get("band"), "summary": e.get("summary"),
                             "timeline": e.get("timeline") or []}
        return {"score": r.get("score"), "band": r.get("band"), **({"without_sleep": True} if r.get("without_sleep") else {})} if r else None

    from app.mind import service as mind_service

    tasks_now, event, ready, _ = await asyncio.gather(_quiet(tasks_part()), _quiet(event_part()), _quiet(readiness_part()),
                                                      _quiet(mind_service.tick_from_health(hub)))
    out.update(tasks=tasks_now, event=event, readiness=ready)

    def gym_part():
        from app.gym import service as gym, store as gym_store

        doc = gym_store.load()
        active = next((r for r in doc.routines if r.active), None)
        if not active or not active.days:
            return None
        day = active.days[gym.next_day(doc, active.id, today) % len(active.days)]
        return {"next": day.name, "trained_today": any(gym.day_of(s.started_at) == today.isoformat() for s in doc.sessions)}

    def rest_part():
        from app.gym import api as gym_api

        until = gym_api.rest_info.get("until")
        return {"until": datetime.fromtimestamp(until, zone()).isoformat(timespec="seconds"), "next": gym_api.rest_info.get("next")} if until and until > time.time() else None

    def habits_part():
        from app.mind import service as mind

        hs = [h for h in mind.habits(today) if h.get("due_today", True) or h["today"]]  # 9.8: today's habits only
        return {"done": sum(1 for h in hs if h["today"]), "of": len(hs), "left": [h["name"] for h in hs if not h["today"]][:3]} if hs else None

    def renewal_part():
        from app.renewals import service as renewals

        soon = [r for r in renewals.listing(today) if r["days_left"] <= 30]
        return {"name": soon[0]["name"], "days_left": soon[0]["days_left"]} if soon else None

    out.update(gym=_safe(gym_part), rest=_safe(rest_part), habits=_safe(habits_part), renewal=_safe(renewal_part))
    return out
