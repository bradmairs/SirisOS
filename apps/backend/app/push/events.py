"""More things worth a notification (12.89.0): what happens in SirisOS that nothing told you about.

Each source below is checked with the rest every minute (push/notifier.collect), has its own switch on the Jobs page and
its own line in Inbox → Notifications, and goes through the same rules (push/smart.py): seen already, asleep, busy, the
daily cap and the roundups. A key is sent once, so each source only has to say what's true now.

- **Security** (urgent): a passkey added or removed, a device paired or removed, the password turned back on, and too many wrong sign-ins.
- **SirisOS**: an update that's gone in, a newer version waiting (once a week), an app that's answering again.
- **Health**: last night's sleep and readiness once they're in, and sleep owed building up (weekly).
- **Habits**: what's left this evening, with Done, and a run or a goal reached.
- **SETSTRA**: new bests, a planned day that didn't happen, a lighter week that's due.
- **Goals**: one you've reached.  **Walks**: a hike that's come in, or your longest yet.
- **Trips**: what's left to pack.  **Work**: a long stretch on one thing, a site visit left open.
- **Money**: a budget line that's gone over, spending waiting to be sorted.
- **Home**: tonight's dinner, today's tasks, a day that used far more power, and this week a year ago.
- **Decisions**: how one turned out, answered in the notification.  **Career**: CPD behind pace.

Bills aren't here on purpose: warnings before a bill were offered and passed over (CLAUDE.md). SirisAI's own alerts
(water, doors, parcels, birthdays, getting sick) come through the inbox. Kept in push-events.json: security events
waiting to be sent, the goals already reached and the version last seen.
"""

from __future__ import annotations

import asyncio
import logging
import secrets
import time
from collections.abc import Awaitable, Callable
from datetime import date, datetime, timedelta, timezone
from statistics import median
from typing import Any

from app.services import json_store

logger = logging.getLogger(__name__)

SLEEP_OWED_H = 7
BREAK_MINUTES = 150
STREAKS = (7, 14, 21, 50, 100, 200, 365)
RECENT = timedelta(hours=24)
APP_AWAY_MINUTES = 10
POWER_TIMES, POWER_MORE_KWH, POWER_DAYS = 1.5, 3.0, 10

_last: dict[str, float] = {}


def reset() -> None:
    """Forget when each slow source last ran (tests)."""
    _last.clear()


def _every(name: str, seconds: float) -> bool:
    """True when `name` hasn't run in the last `seconds`: for the sources that ask SirisAI or read a lot."""
    now = time.monotonic()
    if name in _last and now - _last[name] < seconds:
        return False
    _last[name] = now
    return True


def _path():
    return json_store.data_path("SIRISOS_PUSH_EVENTS_PATH", "push-events.json")


def _load() -> dict[str, Any]:
    doc = json_store.read(_path(), {})
    return doc if isinstance(doc, dict) else {}


def _message(*args: Any, **kwargs: Any) -> dict[str, Any]:
    from app.push.notifier import message

    return message(*args, **kwargs)


def _sent(key: str) -> bool:
    from app.push import store

    return key in store.sent()


def _when(value: Any) -> datetime | None:
    try:
        at = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)


def _s(n: float, word: str) -> str:
    return f"{n:g} {word}{'' if n == 1 else 's'}"


def _hours(hours: float) -> str:
    mins = round(hours * 60)
    return f"{mins // 60} h {mins % 60:02d}" if mins >= 60 else f"{mins} min"


# -- security ----------------------------------------------------------------------------------------------------------

def security(title: str, body: str, once: str | None = None) -> None:
    """Something changed about who can get in. Never raises: the sign-in or change itself always goes ahead.
    `once` names it, so the same thing isn't queued twice."""
    try:
        doc = _load()
        queue = [e for e in doc.get("security") or [] if isinstance(e, dict)]
        ident = once or secrets.token_hex(6)
        if any(e.get("id") == ident for e in queue):
            return
        queue.append({"id": ident, "at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "title": title[:120], "body": body[:250]})
        doc["security"] = queue[-50:]
        json_store.write(_path(), doc)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Couldn't queue a security notification: %s", exc)


async def security_messages(hub: Any, local: datetime) -> list[dict[str, Any]]:
    return [_message(f"security:{e['id']}", "apps", e["title"], e["body"], "/security", "high")
            for e in _load().get("security") or [] if (at := _when(e.get("at"))) and local - at < RECENT]


# -- SirisOS itself ------------------------------------------------------------------------------------------------------

async def updated(hub: Any, local: datetime) -> list[dict[str, Any]]:
    from app.main import API_VERSION
    from app.updates import news

    doc = _load()
    before = doc.get("version")
    if before != API_VERSION:
        doc["version"], doc["updated_from"] = API_VERSION, before
        doc["updated_at"] = local.astimezone(timezone.utc).isoformat(timespec="seconds")
        json_store.write(_path(), doc)
    at = _when(doc.get("updated_at"))
    key = f"updated:{API_VERSION}"
    if not doc.get("updated_from") or at is None or local - at > RECENT or _sent(key):  # the first run isn't an update
        return []
    items = news.whats_new()["items"]
    return [_message(key, "apps", f"SirisOS {API_VERSION} is in", (items[0]["headline"] if items else "It's up and running.")[:300], "/")]


async def update_ready(hub: Any, local: datetime) -> list[dict[str, Any]]:
    from app.hub.service import test_mode
    from app.updates import service as updates

    key = f"update-ready:{local.strftime('%G-W%V')}"
    if test_mode() or not 9 <= local.hour < 20 or _sent(key) or not _every("update-ready", 6 * 3600):
        return []
    s = await asyncio.to_thread(updates.status)
    return [_message(key, "apps", f"SirisOS {s['latest']} is ready", f"You're on {s['current']}. {s.get('headline') or ''}".strip()[:300], "/status")] if s["newer"] else []


async def app_back(hub: Any, local: datetime) -> list[dict[str, Any]]:
    """An app that had stopped answering for a while, and is back."""
    from app.hub import history

    now, down = local.timestamp(), history.CODES["down"]
    names = {k: c.name for k, c in (getattr(hub, "by_id", None) or {}).items()}
    out = []
    for app_id, samples in history.samples().items():
        i = len(samples) - 1
        while i >= 0 and samples[i][1] != down:
            i -= 1
        if i < 0 or i == len(samples) - 1:
            continue
        back = samples[i + 1][0]
        while i > 0 and samples[i - 1][1] == down:
            i -= 1
        away = (back - samples[i][0]) / 60
        if now - back <= 30 * 60 and away >= APP_AWAY_MINUTES:
            out.append(_message(f"app-back:{app_id}:{int(back)}", "apps", f"{names.get(app_id) or app_id} is back", f"It didn't answer for {_hours(away / 60)}.", "/status"))
    return out


# -- health --------------------------------------------------------------------------------------------------------------

async def night(hub: Any, local: datetime) -> list[dict[str, Any]]:
    """Last night, once it's in from the Watch."""
    from app.health import service as health

    key = f"night:{local.date().isoformat()}"
    if not 5 <= local.hour < 12 or _sent(key) or not _every("night", 300):
        return []
    h = await health.overview(hub)
    last = (h.get("sleep") or {}).get("last_night") or {}
    if not last.get("hours") or str(last.get("end") or last.get("date") or "")[:10] != local.date().isoformat():
        return []
    ready = h.get("readiness") or {}
    score = ready.get("score")
    body = f"Readiness {score:g}{', ' + str(ready['band']).lower() if ready.get('band') else ''}. " if score is not None else ""
    return [_message(key, "nudges", f"You slept {_hours(float(last['hours']))}", (body + str(ready.get("advice") or "")).strip()[:300], "/health?view=sleep", until=local.replace(hour=14, minute=0))]


async def sleep_owed(hub: Any, local: datetime) -> list[dict[str, Any]]:
    from app.health import service as health

    key = f"sleep-owed:{local.strftime('%G-W%V')}"
    if local.hour != 17 or _sent(key) or not _every("sleep-owed", 1200):
        return []
    owed = ((await health.overview(hub)).get("sleep") or {}).get("debt_h")
    if owed is None or owed < SLEEP_OWED_H:
        return []
    return [_message(key, "nudges", f"You're {_s(round(owed, 1), 'hour')} of sleep behind", "That's over the last two weeks. An earlier night or two brings it down.", "/health?view=sleep")]


# -- habits --------------------------------------------------------------------------------------------------------------

async def habits(hub: Any, local: datetime) -> list[dict[str, Any]]:
    from app.mind import service as mind

    today = local.date()
    items = mind.habits(today)
    out = []
    for h in items:
        if h["today"] and h["streak"] in STREAKS and h["streak"] != h["goal_days"]:
            out.append(_message(f"habit-run:{h['id']}:{h['streak']}:{today}", "nudges", f"{h['name']}: {h['streak']} in a row",
                                f"{h['to_go']} to go to your goal." if h["to_go"] else "Keep it going.", "/health?view=habits"))
    for a in mind.achieved_habits():
        if a["auto"] and a["current"] and a["on"] == today.isoformat():
            out.append(_message(f"habit-run:{a['id']}:done:{today}", "nudges", f"Habit kept: {a['name']}", f"{a['streak']} in a row, so it's in Achieved.", "/health?view=habits"))
    left = [h for h in items if h["due_today"] and not h["today"]]
    if left and (19, 30) <= (local.hour, local.minute) < (22, 0):
        one = len(left) == 1
        out.append(_message(f"habits:{today}", "nudges", left[0]["name"] if one else f"{len(left)} habits left today",
                            (f"Not ticked yet today.{' You are on ' + str(left[0]['streak']) + ' in a row.' if left[0]['streak'] > 1 else ''}" if one
                             else ", ".join(h["name"] for h in left))[:300], "/health?view=habits",
                            target=f"habits:{today}:{','.join(h['id'] for h in left)}", until=local.replace(hour=22, minute=30),
                            # NEXT_VERSION: a button only for one habit. "Done" on "4 habits left today" ticked all four at once.
                            actions=[{"id": "done", "title": "Tick it"}] if one else []))
    return out


# -- SETSTRA -------------------------------------------------------------------------------------------------------------

async def gym(hub: Any, local: datetime) -> list[dict[str, Any]]:
    if not _every("gym", 300):
        return []
    from app.gym import coach, service, smarter, store

    doc, today, out = store.load(), local.date(), []
    for s in store.counted(doc):
        ended = _when(s.ended_at or s.started_at)
        if ended is None or not timedelta(0) <= local - ended < RECENT or _sent(f"gym-record:{s.id}"):
            continue
        best: dict[str, str] = {}  # one line an exercise; a big session alone isn't a best
        for r in service.new_records(doc, s):
            if r["kind"] != "volume":
                best.setdefault(r["exercise"], r["text"])
        if best:
            lines = list(best.values())
            out.append(_message(f"gym-record:{s.id}", "gym", "New best" if len(lines) == 1 else f"{len(lines)} new bests",
                                ". ".join(lines[:4]) + (f", and {len(lines) - 4} more" if len(lines) > 4 else "") + ".", "/gym"))
    if 9 <= local.hour < 20:
        if missed := smarter.missed(doc, today):
            out.append(_message(f"gym-missed:{missed['date']}", "gym", missed["text"], f"{missed['impact']} Move it or let it go.", "/gym"))
        lighter = coach.deload(doc, today)
        if lighter["suggest"]:
            why = " and ".join(lighter["why"])
            out.append(_message(f"gym-lighter:{today:%Y-%m}", "gym", "A lighter week would help", f"{why[:1].upper()}{why[1:]}."[:300], "/gym"))
    return out


# -- goals, walks, trips ---------------------------------------------------------------------------------------------------

async def goals_reached(hub: Any, local: datetime) -> list[dict[str, Any]]:
    """A year goal that's measured (not one you ticked yourself) reaching its target. The ones already there the first
    time, or in a new year, aren't news."""
    if not 8 <= local.hour < 21 or not _every("goals-reached", 1800):
        return []
    from app.goals import service as goals

    o = await goals.overview(hub, today=local.date())
    there = {f"{g['id']}:{g.get('target')}": g for g in o["goals"] if g["state"] == "done" and g["kind"] != "done"}
    doc, year = _load(), str(o["year"])
    known = doc.get("goals")
    first = not isinstance(known, dict) or year not in known
    before = set() if first else set(known[year])
    if first or set(there) - before:
        doc["goals"] = {year: sorted(before | set(there))}
        json_store.write(_path(), doc)
    return [] if first else [_message(f"goal-reached:{year}:{k}", "brief", "Goal reached", str(g["title"])[:200], "/year") for k, g in there.items() if k not in before]


async def walks(hub: Any, local: datetime) -> list[dict[str, Any]]:
    if not _every("walks", 300):
        return []
    from app.trails import service as trails

    everything, out = trails.load()["walks"], []
    for w in everything:
        start, added = _when(w.get("start")), _when(w.get("added"))
        if not start or not added or local - start > timedelta(hours=48) or not timedelta(minutes=15) <= local - added < RECENT:  # 15 min: its name is looked up first
            continue
        others = [o for o in everything if o["id"] != w["id"]]
        firsts = [text for field, text in (("km", "Your longest yet."), ("ascent_m", "Your most climbing yet."))
                  if w.get(field) and len(others) >= 5 and w[field] > max((o.get(field) or 0) for o in others)]
        if w["kind"] != "hike" and not firsts:
            continue
        did = [f"{w['km']:g} km" if w.get("km") else "", _hours(w["minutes"] / 60) if w.get("minutes") else "", f"{w['ascent_m']:.0f} m up" if w.get("ascent_m") else ""]
        out.append(_message(f"walk:{w['id']}", "brief", w["name"], f"{', '.join(d for d in did if d)}. {' '.join(firsts)}".strip(), f"/trails/{w['id']}"))
    return out


async def packing(hub: Any, local: datetime) -> list[dict[str, Any]]:
    """From 6pm, two days out: what's still to pack."""
    from app.travel import service as travel

    out = []
    for t in travel.load():
        left = [p["item"] for p in t.get("packing") or [] if not p.get("done")]
        if left and local.hour >= 18 and (date.fromisoformat(t["start"]) - local.date()).days == 2:
            out.append(_message(f"travel:pack:{t['id']}", "brief", f"{t['destination']} in 2 days",
                                f"{_s(len(left), 'thing')} left to pack: {', '.join(left[:6])}{'…' if len(left) > 6 else ''}"[:300], "/travel"))
    return out


# -- work ------------------------------------------------------------------------------------------------------------------

async def work_break(hub: Any, local: datetime) -> list[dict[str, Any]]:
    from app.work import tracker

    r = tracker.running()
    started = _when(r["started"]) if r else None
    if not r or r.get("focus") or started is None or not 8 <= local.hour < 18 or local - started < timedelta(minutes=BREAK_MINUTES) or local - started > timedelta(hours=10):
        return []
    return [_message(f"work-break:{r['started']}", "nudges", "Time for a break?", f"You've been on {r['what']} for {_hours((local - started).total_seconds() / 3600)}.", "/work",
                     target=f"tracker:{r['started']}", actions=[{"id": "pause", "title": "Pause the timer"}], until=local + timedelta(hours=1))]


async def site_visit(hub: Any, local: datetime) -> list[dict[str, Any]]:
    from app.everyday import sitevisit

    v = sitevisit.state()["active"]
    started = _when(v["started"]) if v else None
    if not v or started is None or local.hour < 16 or local - started < timedelta(hours=2):
        return []
    return [_message(f"site-visit:{v['id']}:{local.date()}", "brief", f"Finish your site visit: {v['project']}"[:120],
                     "It's still open. Finish it to write up its notes and photos.", "/site-visit", until=local.replace(hour=20, minute=0))]


# -- money -----------------------------------------------------------------------------------------------------------------

async def budget(hub: Any, local: datetime) -> list[dict[str, Any]]:
    if not 9 <= local.hour < 20 or not _every("budget", 900):
        return []
    from app.budget import actuals

    m = actuals.month(local.strftime("%Y-%m"))
    out = [_message(f"budget-over:{m['month']}:{r['id']}", "brief", f"{r['name']} is over budget", f"${r['spent']:,.0f} so far this month, against ${r['plan']:,.0f}.", "/budget")
           for r in sorted(m["over"], key=lambda r: r["plan"] - r["spent"])[:5]]
    if local.weekday() == 6 and m["unsorted_count"] >= 5:
        out.append(_message(f"budget-sort:{local.date()}", "brief", f"{m['unsorted_count']} spends to sort", "A minute now keeps this month's budget right.", "/budget"))
    return out


# -- home ------------------------------------------------------------------------------------------------------------------

async def dinner(hub: Any, local: datetime) -> list[dict[str, Any]]:
    from app.meals import service as meals

    if not 16 <= local.hour < 19 or not (t := meals.tonight(local.date())):
        return []
    return [_message(f"dinner:{local.date()}", "home", f"Tonight: {t['title']}"[:120], "Anything to take out of the freezer?", "/meals", until=local.replace(hour=20, minute=0))]


async def tasks_today(hub: Any, local: datetime) -> list[dict[str, Any]]:
    """In the morning: what's due today with no time of its own (one with a time has its own notification), and that Apple
    Reminders won't tell you about itself (12.91.0)."""
    key = f"today-tasks:{local.date()}"
    if not 7 <= local.hour < 11 or _sent(key):
        return []
    from app.tasks import service as tasks

    listing = await tasks.collect(hub, local.date())
    groups = listing["groups"]
    due = [t for t in groups["today"] if not t.get("time") and (t.get("waiting") or not listing.get("reminders"))]
    if not due:
        return []
    late, evening = len(groups["overdue"]), local.replace(hour=20, minute=0)
    more = f" {_s(late, 'other')} overdue." if late else ""
    if len(due) == 1:
        return [_message(key, "brief", due[0]["title"][:120], f"Due today.{more}", "/tasks", target=f"task:{due[0]['id']}", actions=[{"id": "done", "title": "Done"}], until=evening)]
    return [_message(key, "brief", f"{len(due)} tasks today", (", ".join(t["title"] for t in due[:5]) + ("…" if len(due) > 5 else ".") + more)[:300], "/tasks", until=evening)]


async def wake_reminders(hub: Any, local: datetime) -> list[dict[str, Any]]:
    """Sends nothing: a task changed here is waiting for Reminders, so ask the iPhone app to sync."""
    from app.tasks import reminders

    reminders.wake_phone(time.time())
    return []


async def power_day(hub: Any, local: datetime) -> list[dict[str, Any]]:
    """The day after one that used far more power than usual."""
    if not 9 <= local.hour < 12 or not _every("power-day", 900):
        return []
    from app.power import service as power

    days, day = power.load()["days"], (local.date() - timedelta(days=1)).isoformat()
    since = (local.date() - timedelta(days=29)).isoformat()
    whole = power.whole_house(days.get(day) or {})
    usual = [float(d["kwh"]) for k, d in days.items() if since <= k < day and d.get("kwh") and power.whole_house(d) == whole]
    used = float((days.get(day) or {}).get("kwh") or 0)
    if len(usual) < POWER_DAYS or used < median(usual) * POWER_TIMES or used - median(usual) < POWER_MORE_KWH:
        return []
    top = power.top_devices(days[day], 1)
    return [_message(f"power-day:{day}", "home", "Yesterday used a lot of power", f"{used:.0f} kWh, when {median(usual):.0f} is usual."
                     + (f" Most of what's measured: {top[0]['name']}, {top[0]['kwh']:g} kWh." if top else ""), "/?view=energy")]


async def year_ago(hub: Any, local: datetime) -> list[dict[str, Any]]:
    key = f"memory:{local.date()}"
    if local.weekday() != 6 or not 9 <= local.hour < 12 or _sent(key) or not _every("memory", 1800):
        return []
    from app.smart import memories

    lines = [ln["text"] for ln in (await memories.year_ago(hub, local.date()))["lines"] if ln["kind"] != "task"]
    return [_message(key, "brief", "One year ago this week", ". ".join(lines)[:300] + ".", "/")] if lines else []


# -- decisions and career --------------------------------------------------------------------------------------------------

async def decisions(hub: Any, local: datetime) -> list[dict[str, Any]]:
    """One at a time, at lunch: how a decision turned out, three and six months on. Answer it in the notification."""
    if local.hour != 12 or not _every("decisions", 1200):
        return []
    from app.smart import memories

    key = f"decision:{local.date()}"
    if _sent(key):
        return []
    found = await memories.follow_ups(hub, local.date())
    week = local.strftime("%G-W%V")
    if not found or any(k.startswith("decision:") and _week(k) == week for k in _keys()):  # at most one a week
        return []
    d = found[0]
    return [_message(key, "brief", "How did it turn out?", d["question"][:300], "/", target=f"decision:{d['id']}",
                     actions=[{"id": "outcome", "title": "Answer", "input": {"placeholder": "How it turned out", "button": "Save"}}, {"id": "later", "title": "Next week"}])]


def _keys() -> set[str]:
    from app.push import store

    return store.sent()


def _week(key: str) -> str | None:
    try:
        return date.fromisoformat(key.split(":", 1)[1]).strftime("%G-W%V")
    except ValueError:
        return None


async def cpd_pace(hub: Any, local: datetime) -> list[dict[str, Any]]:
    """The 15th of the month, while CPD is behind what the next year needs."""
    if local.day != 15 or local.hour < 9:
        return []
    from app.career import cpd, store

    doc = store.load()
    if not cpd.summary(doc, local.date())["records"]:
        return []
    p = cpd.pacing(doc, local.date())
    if p["on_track"] or not p["gaps"]:
        return []
    g = p["gaps"][0]
    return [_message(f"career:pace:{local:%Y-%m}", "career", "CPD is behind pace", f"{g['label']}: {g['short']:g} hours short of what the next year needs. {g['tip']}".strip()[:300], "/career")]


async def photo_receipts(hub: Any, local: datetime) -> list[dict[str, Any]]:
    """In the morning: the receipts filed from Apple Photos overnight. The app opens its own page for it, where the photos go."""
    from app.photo_receipts import service

    m = service.message(local)
    return [_message(m["key"], "brief", m["title"], m["body"], "/life/photo-receipts")] if m else []


Source = Callable[[Any, datetime], Awaitable[list[dict[str, Any]]]]
# name (its switch on the Jobs page is reminder-<name>): what it's called, and the check
SOURCES: dict[str, tuple[str, Source]] = {
    "security": ("Sign-ins and devices", security_messages), "updated": ("SirisOS updated", updated), "update-ready": ("A new version waiting", update_ready),
    "app-back": ("Apps answering again", app_back), "night": ("Last night's sleep", night), "sleep-owed": ("Sleep owed", sleep_owed),
    "habits": ("Habits", habits), "gym-news": ("Bests, missed days and lighter weeks", gym), "goals-reached": ("Goals reached", goals_reached),
    "walks": ("New walks", walks), "packing": ("Packing for a trip", packing), "work-break": ("Time for a break", work_break),
    "site-visit": ("A site visit left open", site_visit), "budget": ("Budget lines gone over", budget), "dinner": ("Tonight's dinner", dinner),
    "tasks-today": ("Today's tasks", tasks_today), "reminders-sync": ("Task changes to Apple Reminders", wake_reminders), "power-day": ("A day of heavy power use", power_day), "memory": ("One year ago", year_ago),
    "decisions": ("How decisions turned out", decisions), "cpd-pace": ("CPD pace", cpd_pace),
    "photo-receipts": ("Receipts filed from your photos", photo_receipts),
}
