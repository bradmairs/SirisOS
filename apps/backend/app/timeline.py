"""The timeline (12.9): what happened each day, from every section, in one place.

Each section adds a provider: a function from (start, end) to events
`{at, day, kind, section, title, detail, url}`. The Timeline page shows a day (or searches a year), the monthly recap
and SirisAI read it, and a new section becomes visible, searchable and askable just by adding its provider here.

`private` providers (the journal) show on the Timeline page but are never sent to SirisAI. Clarity is never included.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any, Callable

logger = logging.getLogger(__name__)

Event = dict[str, Any]
PROVIDERS: list[tuple[str, str, bool, Callable[[date, date], list[Event]]]] = []  # (kind, label, private, fn)
MAX_DAYS = 400


def provider(kind: str, label: str, private: bool = False):  # noqa: ANN201
    def wrap(fn: Callable[[date, date], list[Event]]) -> Callable[[date, date], list[Event]]:
        PROVIDERS.append((kind, label, private, fn))
        return fn
    return wrap


def _zone():
    from app.brief.service import zone

    return zone()


def _local(stamp: str) -> datetime:
    dt = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    return dt.astimezone(_zone()) if dt.tzinfo else dt.replace(tzinfo=_zone())


def _in(day: str, start: date, end: date) -> bool:
    return start.isoformat() <= day <= end.isoformat()


def _ev(at: str | None, day: str, kind: str, title: str, detail: str = "", url: str = "/", **extra: Any) -> Event:
    return {"at": at, "day": day, "kind": kind, "title": title, "detail": detail, "url": url, **extra}


# -- providers -----------------------------------------------------------------------------------------------------

@provider("walk", "Walks")
def _walks(start: date, end: date) -> list[Event]:
    from app.trails import service as trails

    out = []
    for w in trails.load()["walks"]:
        tz = trails.with_tz(w).get("tz")
        try:
            from zoneinfo import ZoneInfo

            local = datetime.fromisoformat(w["start"]).astimezone(ZoneInfo(tz)) if tz else datetime.fromisoformat(w["start"])
        except Exception:  # noqa: BLE001
            local = datetime.fromisoformat(w["start"])
        day = local.date().isoformat()
        if not _in(day, start, end):
            continue
        wx = w.get("weather") or {}
        bits = [f"{w['km']:g} km" if w.get("km") else None, f"{round(w['minutes'])} min" if w.get("minutes") else None,
                f"↑{w['ascent_m']} m" if w.get("ascent_m") else None, w.get("place"),
                f"{wx.get('icon', '')} {round(wx['temp_c'])}°".strip() if wx.get("temp_c") is not None else None]
        out.append(_ev(local.isoformat(timespec="minutes"), day, "walk", w["name"], " · ".join(b for b in bits if b), "/trails", id=w["id"]))
    return out


@provider("workout", "Workouts")
def _gym(start: date, end: date) -> list[Event]:
    from app.gym import service as gs, store as gym_store

    doc = gym_store.load()
    out = []
    for s in gym_store.counted(doc):
        day = gs.day_of(s.started_at)
        if not _in(day, start, end):
            continue
        sm = gs.summary(doc, s)
        detail = " · ".join(x for x in (f"{sm['minutes']} min" if sm.get("minutes") else None, f"{sm['exercises']} exercises",
                                         f"{round(sm['volume']):,} kg" if sm.get("volume") else None, ", ".join(sm["names"][:4])) if x)
        out.append(_ev(s.started_at[:16], day, "workout", sm.get("title") or "Workout", detail, "/gym"))
    return out


@provider("spending", "Spending")
def _spending(start: date, end: date) -> list[Event]:
    from app.budget import actuals

    by_day: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for t in actuals.load().get("transactions") or []:
        if t.get("amount", 0) < 0 and _in(t["date"], start, end):
            by_day[t["date"]].append(t)
    out = []
    for day, txs in by_day.items():
        total = -sum(t["amount"] for t in txs)
        biggest = sorted(txs, key=lambda t: t["amount"])[:3]
        detail = ", ".join(f"{actuals.merchant(t['description'])} ${-t['amount']:,.2f}" for t in biggest)
        out.append(_ev(None, day, "spending", f"Spent ${total:,.2f}" + (f" in {len(txs)} purchases" if len(txs) > 1 else ""), detail, "/budget",
                       shops=[actuals.merchant(t["description"]) for t in txs]))
    return out


@provider("dinner", "Dinners")
def _meals(start: date, end: date) -> list[Event]:
    from app.meals import service as meals

    return [_ev(None, d, "dinner", p.get("title") or "Dinner", "Dinner", "/meals") for d, p in meals.load()["plan"].items()
            if _in(d, start, end) and isinstance(p, dict) and p.get("title")]


@provider("task", "Tasks done")
def _tasks(start: date, end: date) -> list[Event]:
    from app.tasks import store as tasks

    out = []
    for t in tasks.load().tasks:
        if not t.done_at:
            continue
        local = _local(t.done_at)
        day = local.date().isoformat()
        if _in(day, start, end):
            out.append(_ev(local.isoformat(timespec="minutes"), day, "task", t.title, "Done", "/tasks"))
    for r in tasks.done_log():  # 12.14: done more than 60 days ago (cleared from the list, kept by name and date)
        if not r.get("done_at") or r.get("dropped"):
            continue
        local = _local(r["done_at"])
        day = local.date().isoformat()
        if _in(day, start, end):
            out.append(_ev(local.isoformat(timespec="minutes"), day, "task", r["title"], "Done", "/tasks"))
    return out


@provider("trip", "Trips")
def _trips(start: date, end: date) -> list[Event]:
    from app.travel import service as travel

    out = []
    for t in travel.load():
        for day, what in ((t.get("start"), "Off to"), (t.get("end"), "Back from")):
            if day and _in(day, start, end):
                out.append(_ev(None, day, "trip", f"{what} {t.get('destination') or 'a trip'}", "", "/travel"))
    return out


@provider("place", "Places you've been")
def _places(start: date, end: date) -> list[Event]:  # 12.18
    from app.everyday import places

    return places.visit_events(start, end)


@provider("habit", "Habits")
def _habits(start: date, end: date) -> list[Event]:
    from app.mind import service as mind

    by_day: dict[str, list[str]] = defaultdict(list)
    for h in mind.load().get("habits") or []:
        for d in h.get("done") or []:
            if _in(d, start, end):
                by_day[d].append(h["name"])
    return [_ev(None, d, "habit", "Habits kept", ", ".join(names), "/mind") for d, names in by_day.items()]


@provider("journal", "Journal", private=True)
def _journal(start: date, end: date) -> list[Event]:
    from app.mind import service as mind

    out = []
    for j in mind.load().get("journal") or []:
        local = _local(j["at"])
        day = local.date().isoformat()
        if _in(day, start, end):
            text = (j.get("text") or "").strip()
            out.append(_ev(local.isoformat(timespec="minutes"), day, "journal", {"gratitude": "Grateful for"}.get(j.get("kind"), "Journal"),
                           text[:160] + ("…" if len(text) > 160 else ""), "/mind"))
    return out


# -- reading it ----------------------------------------------------------------------------------------------------

def events(start: date, end: date, include_private: bool = True, kinds: set[str] | None = None) -> list[Event]:
    if (end - start).days > MAX_DAYS:
        start = end - timedelta(days=MAX_DAYS)
    out: list[Event] = []
    for kind, _, private, fn in PROVIDERS:
        if (private and not include_private) or (kinds and kind not in kinds):
            continue
        try:
            out += fn(start, end)
        except Exception as exc:  # noqa: BLE001 - one section failing never hides the rest
            logger.info("Timeline %s failed: %s", kind, exc)
    out.sort(key=lambda e: (e["day"], e["at"] or e["day"] + "T23:59"))
    return out


def day(on: date, include_private: bool = True) -> dict[str, Any]:
    evs = events(on, on, include_private)
    return {"day": on.isoformat(), "events": evs, "kinds": sorted({e["kind"] for e in evs})}


def search(q: str, today: date, days: int = 365, include_private: bool = True, limit: int = 60) -> dict[str, Any]:
    needle = q.lower().strip()
    found = [e for e in events(today - timedelta(days=days), today, include_private)
             if needle in e["title"].lower() or needle in (e.get("detail") or "").lower() or any(needle in s.lower() for s in e.get("shops") or [])]
    found.reverse()  # newest first
    return {"q": q, "count": len(found), "events": found[:limit], "last": found[0] if found else None}


def sources() -> list[dict[str, Any]]:
    return [{"kind": k, "label": label, "private": private} for k, label, private, _ in PROVIDERS]
