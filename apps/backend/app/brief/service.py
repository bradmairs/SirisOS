"""The daily brief: one call that gathers the start of Brad's day from every
app SirisOS knows about, and decides whether it should open by itself.

Sources (each best-effort, with its own timeout; a dead one blanks only its
own section, and is listed in `unavailable`):

- SirisAI: its hub contract's brief (`GET /siris/hub/v1/brief`, ADR 110) --
  weather, calendar, to-dos, email, health, car, parcels, power, the Second
  Brain's tasks and links, and the attention count -- as data, in one call,
  in a shape both repos test against (tests/contracts/sirisai-hub-v1/). An
  older SirisAI without the contract (404) gets the previous path: its HUD
  plus its read-only tools run by name, and brain insights. The
  `daily_briefing` skill is never used: it clears SirisAI's queued
  notifications.
- Siris (via SirisAI): the notes that shape the news (see news.py).
- Guest mode (SirisAI's): personal sections arrive empty and the brief says so.
- Hub: any app that's down or needs attention.
- News: see news.py.

Shown automatically from SIRISOS_BRIEF_FROM_HOUR (4) until
SIRISOS_BRIEF_UNTIL_HOUR (9) local time, until dismissed for the day; the
dismissal is stored server-side so dismissing on the phone also clears the
desktop.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from datetime import date, datetime
from pathlib import Path
from typing import Any, Awaitable
from zoneinfo import ZoneInfo

import httpx

from app import quiet
from app.services import json_store
from app.brief import history
from app.brief.news import news_service
from app.hub.connectors.sirisai import SirisAIConnector
from app.hub.service import Hub, shared_client

logger = logging.getLogger(__name__)

CACHE_SECONDS = 10 * 60
SOURCE_TIMEOUT = 12.0


def _top3(day: date) -> list[str]:
    """Today's top 3, picked in last night's wrap-up (app/wrapup)."""
    from app.wrapup import service as wrapup

    try:
        return wrapup.top3_for(day)
    except Exception:  # noqa: BLE001 - never stop the brief
        quiet.note()
        return []


def zone() -> ZoneInfo:
    try:
        return ZoneInfo(os.getenv("SIRISOS_TIMEZONE", "Australia/Melbourne"))
    except Exception:  # noqa: BLE001 - an unknown zone name falls back rather than breaking the brief
        quiet.note()
        return ZoneInfo("Australia/Melbourne")


def now_local() -> datetime:
    return datetime.now(zone())


def window() -> tuple[int, int]:
    def hour(key: str, default: int) -> int:
        try:
            return max(0, min(23, int(os.getenv(key, str(default)))))
        except ValueError:
            return default
    return hour("SIRISOS_BRIEF_FROM_HOUR", 4), hour("SIRISOS_BRIEF_UNTIL_HOUR", 9)


def _state_path() -> Path:
    return Path(os.getenv("SIRISOS_BRIEF_STATE_PATH", "/app/data/brief-state.json"))


def _read_state() -> dict[str, Any]:
    try:
        value = json_store.read(_state_path(), {})
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def dismiss(day: str | None = None) -> dict[str, Any]:
    day = day or now_local().date().isoformat()
    json_store.write(_state_path(), {**_read_state(), "dismissed": day})
    return status()


def status(at: datetime | None = None) -> dict[str, Any]:
    at = at or now_local()
    start, until = window()
    today = at.date().isoformat()
    dismissed = _read_state().get("dismissed") == today
    in_window = start <= at.hour < until
    return {"date": today, "show": in_window and not dismissed, "dismissed_today": dismissed,
            "from": f"{start:02d}:00", "until": f"{until:02d}:00"}


def greeting(at: datetime) -> str:
    h = at.hour
    return "Good night" if h < 5 else "Good morning" if h < 12 else "Good afternoon" if h < 18 else "Good evening"


def _time(value: Any) -> str:
    if not isinstance(value, str) or len(value) <= 10:
        return "All day"
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(zone()).strftime("%-I:%M %p").lower()
    except ValueError:
        return value[11:16]


class SirisAISource:
    def __init__(self, connector: SirisAIConnector) -> None:
        self.c = connector

    async def get(self, path: str, **params: Any) -> Any:
        r = await shared_client().get(f"{self.c.base_url}{path}", headers=self.c.headers(), params=params or None,
                                      timeout=SOURCE_TIMEOUT)
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return r.json()

    async def tool(self, name: str, **arguments: Any) -> Any:
        """A read-only SirisAI tool, run directly. None when that tool isn't configured."""
        r = await shared_client().post(f"{self.c.base_url}/siris/tools/{name}/run", headers=self.c.headers(),
                                       json={"arguments": arguments}, timeout=SOURCE_TIMEOUT)
        if r.status_code == 404:
            return None
        r.raise_for_status()
        body = r.json()
        if body.get("confirmation_required"):
            return None
        return (body.get("tool_call") or {}).get("result")

    async def note_body(self, title: str) -> str | None:
        try:
            note = await self.get("/siris/brain/note", title=title)
        except httpx.HTTPError:
            return None
        return note.get("body") if isinstance(note, dict) else None


async def _training_today(hub: Any) -> dict[str, Any] | None:
    """Today's session from the training plan, and why it changed (6.1); None without a plan."""
    from app.training import service as training

    if training.race() is None:
        return None
    o = await training.overview(hub)
    s = o.get("session")
    if not s:
        return None
    return {"title": s.get("title"), "kind": s.get("kind"), "km": s.get("km"), "changed": bool(s.get("changed")),
            "why": s.get("why"), "level": (o.get("recovery") or {}).get("level")}


async def _sleep_debt(hub: Hub) -> dict[str, Any] | None:
    """12.14: the day plan's early night, when last week's sleep debt asks for one."""
    from app.assist import dayplan
    from app.health import service as health_service
    from app.home import schedule

    h = await health_service.overview(hub)
    t = schedule.load()
    now = datetime.now(zone())
    winddown = t.weekend.winddown if now.weekday() >= 5 else t.weekday.winddown
    return dayplan._sleep(h, dayplan._m(winddown), [], now)  # noqa: SLF001


def _gym_today(day: date, readiness: dict[str, Any] | None) -> dict[str, Any] | None:
    """SirisGym's day (6.93): the next routine day with what to lift, adjusted for readiness or a deload."""
    from app.gym import coach, store as gym_store

    try:
        return coach.today_for_brief(gym_store.load(), day, readiness)
    except Exception:  # noqa: BLE001 - the brief stands without it
        quiet.note()
        return None


async def _safe(name: str, work: Awaitable[Any], failed: list[str]) -> Any:
    try:
        return await asyncio.wait_for(work, SOURCE_TIMEOUT + 2)
    except Exception as exc:  # noqa: BLE001 - one source never breaks the brief
        logger.info("Brief source %s unavailable: %s", name, exc)
        failed.append(name)
        return None


# Media schedules from Home Assistant aren't Brad's day (SirisAI filters
# them too; this covers an older SirisAI).
MEDIA_CALENDARS = ("sonarr", "radarr", "lidarr", "readarr")


def _calendar(events: Any) -> list[dict[str, Any]]:
    out = []
    for e in events if isinstance(events, list) else []:
        if not isinstance(e, dict):
            continue
        calendar = str(e.get("calendar") or "")
        if any(m in calendar.lower() for m in MEDIA_CALENDARS):
            continue
        title = e.get("summary") or e.get("title") or e.get("message") or "Event"
        start = e.get("start")
        if isinstance(start, dict):  # Home Assistant shape: {"dateTime"} or {"date"}
            start = start.get("dateTime") or start.get("date")
        out.append({"title": str(title), "time": _time(start), "start": start, "location": e.get("location"),
                    "calendar": calendar or None})
    return sorted(out, key=lambda e: (e["time"] != "All day", str(e.get("start") or "")))


def _career() -> dict[str, Any] | None:
    """CPD and the next career step (ADR 111), from SirisOS's own career file."""
    from app.career import api as career_api, store as career_store

    try:
        ov = career_api.overview(career_store.load())
    except Exception as exc:  # noqa: BLE001 - an unreadable file never breaks the brief
        logger.info("Brief career section unavailable: %s", exc)
        return None
    cpd = ov["cpd"]
    return {
        "cpd": {"total": cpd["total"], "required": cpd["required"], "records": cpd["records"], "expiring_90_days": cpd["expiring_90_days"]},
        "next_steps": ov["next_steps"][:3],
        "goals": [{"title": g["title"], "target_date": g["target_date"]} for g in ov["goals"][:3]],
    }
def parts_from_hub(brief: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """SirisAI's hub v1 brief, as the parts compose() reads (the same parts
    the older per-tool path produces), plus the sections it reported failed."""
    weather = brief.get("weather") or {}
    parts: dict[str, Any] = {
        "hud": {
            "weather": weather.get("now"),
            "parcels": brief.get("parcels") or [],
            "car": brief.get("car"),
        },
        "forecast": [weather["today"]] if weather.get("today") else None,
        "calendar": [{"summary": e.get("title"), "start": e.get("start"), "location": e.get("location"), "calendar": e.get("calendar")}
                     for e in brief.get("calendar") or []],
        "todo": [{"items": [{"summary": t.get("summary")} for t in brief.get("todo") or []]}],
        "email": None,
        "health": brief.get("health") or {},
        "energy": brief.get("energy"),
        "attention": brief.get("attention"),
        "guest_mode": bool(brief.get("guest_mode")),
    }
    email = brief.get("email")
    if isinstance(email, dict):
        important = [{"from": m.get("sender"), "subject": m.get("subject"), "important": True} for m in email.get("important") or []]
        others = [{"from": "", "subject": "", "important": False}] * max(0, int(email.get("unread") or 0) - len(important))
        parts["email"] = important + others
    brain = brief.get("brain")
    if isinstance(brain, dict):
        parts["insights"] = {
            "summary": {"inbox": brain.get("inbox", 0)},
            "overdue_tasks": brain.get("overdue_tasks") or [],
            "deadlines": brain.get("deadlines") or [],
            "auto_linked": [{}] * int(brain.get("auto_linked") or 0),
            "pending_auto_links": brain.get("pending_auto_links", 0),
            "suggested_links": [{}] * int(brain.get("unsure_links") or 0),
            "highlights": brain.get("highlights") or [],
            "topics": [{"tag": t} for t in brain.get("topics") or []],
        }
    return parts, list(brief.get("unavailable") or [])


def compose(at: datetime, user: str, parts: dict[str, Any], failed: list[str]) -> dict[str, Any]:
    hud = parts.get("hud") or {}
    forecast = parts.get("forecast")
    today_fc = forecast[0] if isinstance(forecast, list) and forecast else None
    now_wx = hud.get("weather") if isinstance(hud.get("weather"), dict) else None
    events = _calendar(parts.get("calendar"))
    insights = parts.get("insights") or {}
    apps = parts.get("apps") or []
    email = parts.get("email")
    health = parts.get("health") or {}

    tasks: list[dict[str, Any]] = []
    for t in insights.get("overdue_tasks") or []:
        tasks.append({"title": t.get("task"), "detail": f"{t.get('note')} · {t.get('days_late')} days late", "tone": "critical", "source": "Siris"})
    for d in insights.get("deadlines") or []:
        left = d.get("days_left", 0)
        if left <= 7:
            when = "due today" if left == 0 else "due tomorrow" if left == 1 else f"overdue by {-left} days" if left < 0 else f"due in {left} days"
            tasks.append({"title": d.get("title"), "detail": f"Project {when}", "tone": "critical" if left <= 0 else "warning", "source": "Siris"})
    from app.tasks import service as task_service

    on = task_service.today()
    for t in task_service.store.load().tasks:
        if t.done_at or not t.due or t.due > on.isoformat():
            continue
        late = (on - date.fromisoformat(t.due)).days
        tasks.append({"title": t.title, "detail": (f"{t.time} today" if t.time else "Today") if not late else f"{late} day{'s' if late != 1 else ''} late",
                      "tone": "critical" if late else "warning", "source": "Tasks"})
    todo = []
    for lst in parts.get("todo") or []:
        for item in (lst.get("items") or []) if isinstance(lst, dict) else []:
            if item.get("summary"):
                todo.append(item["summary"])

    important = []
    unread = 0
    if isinstance(email, list):
        unread = len(email)
        important = [{"from": (m.get("from") or "").split("<")[0].strip() or m.get("from"), "subject": m.get("subject")}
                     for m in email if m.get("important")][:5]

    attention = [{"name": a["name"], "state": a["status"]["state"], "detail": a["status"].get("detail", "")}
                 for a in apps if a.get("status", {}).get("state") in ("down", "degraded")]

    home = []
    for p in hud.get("parcels") or []:
        if isinstance(p, dict):
            home.append(f"Parcel: {p.get('label', 'parcel')} {p.get('status_text', '')}".strip())
    car = hud.get("car")
    if isinstance(car, dict) and car.get("summary"):
        home.append(car["summary"] + (" Low and not plugged in." if car.get("low_battery") else ""))
    energy = parts.get("energy")
    if isinstance(energy, dict) and energy.get("configured"):
        if energy.get("cheap_now"):
            home.append("Power is cheap right now" + (f": {energy['reasons'][0]}" if energy.get("reasons") else "") + ".")
        if energy.get("waiting_jobs"):
            n = energy["waiting_jobs"]
            home.append(f"{n} job{'s' if n != 1 else ''} waiting for cheap power.")

    health_lines = []
    metrics = health.get("metrics") or {}
    if "sleep_hours" in metrics:
        health_lines.append(f"Slept {metrics['sleep_hours']['latest']:.1f} h")
    health_lines += [str(n) for n in (health.get("notes") or [])][:2]
    debt = parts.get("sleep_debt")
    if debt:  # 12.14: a sleep debt protects an early night (assist/dayplan.py)
        health_lines.insert(0, f"{debt['debt_h']:g} h short on sleep this week: tonight's plan winds down at {debt['winddown']}"
                            + (f"; {debt['late'][0]['title']} runs past it, move it if you can" if debt.get("late") else "") + ".")

    summary = insights.get("summary") or {}
    brain = {
        "inbox": summary.get("inbox", 0),
        "auto_linked": len(insights.get("auto_linked") or []),
        "pending_links": insights.get("pending_auto_links", 0),
        "unsure_links": len(insights.get("suggested_links") or []),
        "highlights": (insights.get("highlights") or [])[:3],
    }

    # The headline: what Brad would want to know if he read nothing else.
    lines = []
    if today_fc:
        line = f"{round(today_fc['high_c'])}° today, {str(today_fc.get('conditions', '')).lower()}" if today_fc.get("high_c") is not None else str(today_fc.get("conditions", ""))
        if (today_fc.get("rain_chance_percent") or 0) >= 40:
            line += f", {round(today_fc['rain_chance_percent'])}% chance of rain: take a jacket"
        lines.append(line + ".")
        # 9.9 (SirisAI 6.97): high UV and heat.
        uv = today_fc.get("uv_index_max")
        if uv is not None and uv >= 6:
            when = f" from {today_fc['sun_protection_from']} to {today_fc['sun_protection_to']}" if today_fc.get("sun_protection_from") else ""
            lines.append(f"UV {round(uv)}{when}: sunscreen, hat and shade.")
        if (today_fc.get("high_c") or 0) >= 32:
            lines.append(f"Hot: {round(today_fc['high_c'])}°. Drink water and keep out of the afternoon sun.")
    elif now_wx and now_wx.get("temperature_c") is not None:
        lines.append(f"{round(now_wx['temperature_c'])}° and {str(now_wx.get('conditions', '')).lower()} right now.")
    timed = [e for e in events if e["time"] != "All day"]
    if events:
        first = timed[0] if timed else events[0]
        lines.append(f"{len(events)} thing{'s' if len(events) != 1 else ''} on today, starting with {first['title']}"
                     + (f" at {first['time']}." if first["time"] != "All day" else "."))
    else:
        lines.append("Nothing on the calendar today.")
    urgent = [t for t in tasks if t["tone"] == "critical"]
    if urgent:
        lines.append(f"{len(urgent)} task{'s' if len(urgent) != 1 else ''} overdue or due today, starting with {urgent[0]['title']}.")
    if important:
        lines.append(f"{len(important)} important email{'s' if len(important) != 1 else ''}, from {important[0]['from']}.")
    if attention:
        lines.append(f"{attention[0]['name']} needs a look ({attention[0]['state']}).")
    if brain["inbox"]:
        lines.append(f"{brain['inbox']} thing{'s' if brain['inbox'] != 1 else ''} waiting in Siris' inbox.")
    ready = parts.get("readiness")
    if isinstance(ready, dict) and ready.get("score") is not None:
        lines.insert(0, f"Readiness {ready['score']}, {ready['band'].lower()}: {ready['advice']}")
    attention_counts = parts.get("attention") if isinstance(parts.get("attention"), dict) else None
    if attention_counts and attention_counts.get("urgent"):
        n = attention_counts["urgent"]
        lines.insert(0, f"{n} urgent thing{'s' if n != 1 else ''} in your inbox.")

    return {
        "date": at.date().isoformat(),
        "weekday": at.strftime("%A"),
        "generated_at": at.isoformat(),
        "greeting": f"{greeting(at)}, {user.capitalize()}",
        "headline": lines,
        "weather": {"now": now_wx, "today": today_fc},
        "schedule": events,
        "tasks": tasks[:10],
        "top3": _top3(at.date()),
        "todo": todo[:8],
        "email": {"unread": unread, "important": important} if isinstance(email, list) else None,
        "health": health_lines,
        "readiness": parts.get("readiness"),
        "energy": parts.get("energy"),
        "training": parts.get("training"),
        "gym": parts.get("gym"),
        "year_goals": parts.get("year_goals"),
        "home": home,
        "apps_attention": attention,
        "brain": brain,
        "career": parts.get("career"),
        "news": parts.get("news") or {"topics": []},
        "attention": attention_counts,
        "guest_mode": bool(parts.get("guest_mode")),
        "unavailable": sorted(set(failed)),
        "status": status(at),
    }


class BriefService:
    def __init__(self) -> None:
        self._cache: tuple[float, str, dict[str, Any]] | None = None
        self._lock = asyncio.Lock()

    async def build(self, hub: Hub, user: str, fresh: bool = False) -> dict[str, Any]:
        at = now_local()
        async with self._lock:
            if not fresh and self._cache and self._cache[1] == at.date().isoformat() \
                    and time.monotonic() - self._cache[0] < CACHE_SECONDS:
                cached = self._cache[2]
                if not cached.get("guest_mode") and not (cached.get("readiness") or {}).get("locked"):
                    cached = await self._fresh_readiness(hub, at, cached)
                return {**cached, "status": status(at)}
            failed: list[str] = []
            connector = hub.get("sirisai")
            ai = SirisAISource(connector) if isinstance(connector, SirisAIConnector) and connector.configured else None
            if ai is None:
                failed.append("SirisAI")

            async def calendar() -> Any:
                found = await ai.tool("calendar_upcoming_events", days_ahead=1)
                return found if found is not None else await ai.tool("home_assistant_get_calendar_events", days=1)

            async def insights() -> Any:
                return await ai.get("/siris/brain/insights", days=7)

            hub_brief = None
            if ai:
                try:
                    hub_brief = await asyncio.wait_for(ai.get("/siris/hub/v1/brief"), SOURCE_TIMEOUT + 2)
                except Exception as exc:  # noqa: BLE001 - fall back to the per-tool path below
                    logger.info("SirisAI hub brief unavailable (%s); using its tools directly", exc)

            jobs: dict[str, Awaitable[Any]] = {"apps": hub.apps(with_widgets=True)}
            if ai and isinstance(hub_brief, dict):
                pass
            elif ai:
                jobs.update({
                    "hud": ai.get("/siris/hud/summary"),
                    "forecast": ai.tool("weather_forecast", days=1),
                    "calendar": calendar(),
                    "todo": ai.tool("home_assistant_get_todo_items"),
                    "email": ai.tool("email_list_unread", since_days=1),
                    "health": ai.tool("health_summary"),
                    "insights": insights(),
                })
            names = list(jobs)
            values = await asyncio.gather(*(_safe(n, jobs[n], failed) for n in names))
            parts = dict(zip(names, values))
            if isinstance(hub_brief, dict):
                from_hub, hub_failed = parts_from_hub(hub_brief)
                parts.update(from_hub)
                failed.extend(hub_failed)

            hot = [t["tag"] for t in ((parts.get("insights") or {}).get("topics") or []) if isinstance(t, dict)]

            async def no_note(_: str) -> str | None:
                return None

            parts["career"] = _career()
            from app.assist import goals_steer
            from app.health import service as health_service

            if not parts.get("guest_mode"):  # personal, like the rest of health
                now_health = await _safe("readiness", health_service.today(hub), failed) or {}
                parts["readiness"], parts["energy"] = now_health.get("readiness"), now_health.get("energy")
                parts["training"] = await _safe("training", _training_today(hub), failed)
                parts["gym"] = _gym_today(at.date(), parts.get("readiness"))
                parts["year_goals"] = await _safe("goals", goals_steer.for_brief(hub, at.date()), failed)  # 12.70
                parts["sleep_debt"] = await _safe("sleep", _sleep_debt(hub), failed)  # 12.14
            parts["news"] = await _safe(
                "news",
                news_service.stories(shared_client(), ai.note_body if ai else no_note, hot, fresh=fresh),
                failed,
            )
            if parts["news"] and parts["news"].get("feeds_failed") == parts["news"].get("feeds_total"):
                failed.append("news")

            brief = compose(at, user, parts, failed)
            brief["changes"] = history.changes(history.previous(brief["date"]), brief)
            try:
                history.save(brief)
            except OSError as exc:  # never lose today's brief over the archive
                logger.warning("Couldn't keep the brief in its history: %s", exc)
            self._cache = (time.monotonic(), at.date().isoformat(), brief)
            return brief


    async def _fresh_readiness(self, hub: Hub, at: datetime, cached: dict[str, Any]) -> dict[str, Any]:
        """12.30: until this morning's readiness is kept (locked), the cached brief reads it again, so it never shows an
        earlier score than Health does (the night's sleep and overnight HRV often arrive after the brief was built)."""
        from app.health import service as health_service

        try:
            ready = (await health_service.today(hub) or {}).get("readiness")
        except Exception:  # noqa: BLE001 - the cached one stands
            quiet.note()
            return cached
        if ready == cached.get("readiness"):
            return cached
        headline = [line for line in cached.get("headline") or [] if not str(line).startswith("Readiness ")]
        if isinstance(ready, dict) and ready.get("score") is not None:
            headline.insert(0, f"Readiness {ready['score']}, {str(ready.get('band') or '').lower()}: {ready.get('advice') or ''}")
        cached = {**cached, "readiness": ready, "headline": headline, "gym": _gym_today(at.date(), ready)}
        self._cache = (self._cache[0], self._cache[1], cached) if self._cache else None
        try:
            history.save(cached)
        except OSError:
            pass
        return cached


brief_service = BriefService()
