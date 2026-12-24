"""Things that repeat (12.12).

What you do every few weeks or months without a repeating task for it: a haircut, the water filter, the car's
service, cleaning the gutters. Found in two places:

- **Tasks** you've ticked off three or more times under much the same name, at a steady gap (10 days to 6 months).
- **Shops** in your bank files you go back to at a steady gap of 3 weeks to 6 months (a barber, the vet, the
  mechanic). Fixed charges (subscriptions, bills) are left out: Budget already has those.

Each is offered once as a repeating task, with the gap it learned and the next date: **Make it repeating** adds
it; **Not a thing** stops it being offered. Kept in repeats.json (SIRISOS_REPEATS_PATH).
"""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from datetime import date, datetime, timedelta
from statistics import median
from typing import Any

from app import quiet
from app.services import json_store

MIN_TIMES = 3
TASK_GAP = (10, 183)
SHOP_GAP = (21, 183)
STEADY = 0.35     # each gap within 35% of the usual gap
_NUMBERS = re.compile(r"\b\d+[a-z]*\b")
_WORDS = re.compile(r"[a-z][a-z']+")
SKIP_WORDS = {"the", "a", "an", "to", "for", "and", "of", "on", "at", "my", "in", "with", "again"}


def _path():
    return json_store.data_path("SIRISOS_REPEATS_PATH", "repeats.json")


def _doc() -> dict[str, Any]:
    doc = json_store.read(_path(), {}) or {}
    doc.setdefault("dismissed", [])
    doc.setdefault("made", [])
    doc.setdefault("pushed", [])
    return doc


def key_of(title: str) -> str:
    """'Haircut (Jan)' and 'haircut' are the same thing; dates and numbers don't count."""
    words = [w for w in _WORDS.findall(_NUMBERS.sub(" ", title.lower())) if w not in SKIP_WORDS]
    return " ".join(words[:6])


def _id(source: str, key: str) -> str:
    return hashlib.sha256(f"{source}:{key}".encode()).hexdigest()[:12]


def steady_gap(days: list[date], lo: int, hi: int) -> int | None:
    """The usual gap in days if the visits are steady (and within lo..hi), else None."""
    days = sorted(set(days))
    if len(days) < MIN_TIMES:
        return None
    gaps = [(b - a).days for a, b in zip(days, days[1:], strict=False)]
    usual = median(gaps)
    if not lo <= usual <= hi:
        return None
    if any(abs(g - usual) > STEADY * usual for g in gaps[-4:]):
        return None
    return int(usual + 0.5)


def _from_tasks() -> list[dict[str, Any]]:
    from app.tasks import store

    doc = store.load()
    repeating = {key_of(t.title) for t in doc.tasks if t.repeat != "none" and not t.done_at}
    done: dict[str, list[tuple[date, str]]] = defaultdict(list)
    for t in doc.tasks:
        if t.done_at and not t.dropped and t.repeat == "none":
            done[key_of(t.title)].append((date.fromisoformat(t.done_at[:10]), t.title))
    for r in store.done_log():
        if r.get("done_at") and not r.get("dropped"):
            done[key_of(r["title"])].append((date.fromisoformat(r["done_at"][:10]), r["title"]))
    out = []
    for key, rows in done.items():
        if not key or key in repeating:
            continue
        gap = steady_gap([d for d, _ in rows], *TASK_GAP)
        if gap:
            rows.sort()
            out.append({"source": "tasks", "key": key, "title": rows[-1][1], "every_days": gap, "last": rows[-1][0].isoformat(),
                        "times": len(rows), "why": f"You've done it {len(rows)} times, about every {_gap_words(gap)}."})
    return out


def _from_bank() -> list[dict[str, Any]]:
    from app.budget import actuals, forecast

    doc = actuals.load()
    fixed = {r["key"] for r in forecast.recurring(doc=doc)}
    visits: dict[str, list[date]] = defaultdict(list)
    names: dict[str, str] = {}
    for t in doc["transactions"]:
        if t["amount"] >= 0 or t.get("ignored"):
            continue
        key = actuals.merchant(t["description"])
        if key and key not in fixed:
            visits[key].append(date.fromisoformat(t["date"]))
            names[key] = key
    out = []
    for key, days in visits.items():
        gap = steady_gap(days, *SHOP_GAP)
        if gap:
            last = max(days)
            out.append({"source": "bank", "key": key, "title": f"{names[key].title()} again", "every_days": gap,
                        "last": last.isoformat(), "times": len(set(days)),
                        "why": f"You've been {len(set(days))} times, about every {_gap_words(gap)} (from your bank files)."})
    return out


def _gap_words(days: int) -> str:
    if days % 7 == 0 or days >= 21:
        weeks = round(days / 7)
        return f"{weeks} weeks" if days < 75 else f"{round(days / 30.44)} months"
    return f"{days} days"


def suggestions(today: date | None = None) -> list[dict[str, Any]]:
    """What repeats and isn't a repeating task yet (not dismissed or already made)."""
    from app.tasks import service

    today = today or service.today()
    doc = _doc()
    gone = set(doc["dismissed"]) | set(doc["made"])
    found = []
    for get in (_from_tasks, _from_bank):
        try:
            found += get()
        except Exception:  # noqa: BLE001 - one source missing (no bank files yet) never hides the other
            quiet.note()
            continue
    out = []
    for s in found:
        sid = _id(s["source"], s["key"])
        if sid in gone:
            continue
        last = date.fromisoformat(s["last"])
        if (today - last).days > 2.5 * s["every_days"]:
            continue  # stopped doing it
        nxt = last + timedelta(days=s["every_days"])
        out.append({**s, "id": sid, "next": max(nxt, today).isoformat(), "gap": _gap_words(s["every_days"])})
    return sorted(out, key=lambda s: s["next"])


def make(sid: str, title: str | None = None, today: date | None = None) -> dict[str, Any]:
    """Make it a repeating task, due next time."""
    from app.tasks import service, store

    s = next((x for x in suggestions(today) if x["id"] == sid), None)
    if s is None:
        raise KeyError(sid)
    task = service.add(store.Task(title=(title or s["title"]).strip()[:300], due=s["next"], repeat="every", every_days=s["every_days"],
                                  area="personal", notes=s["why"]))
    doc = _doc()
    doc["made"] = [*doc["made"], sid][-500:]
    json_store.write(_path(), doc)
    return {"task": f"sirisos:{task.id}", "text": f"{task.title}: repeats every {s['gap']}, next on {s['next']}"}


def dismiss(sid: str) -> None:
    doc = _doc()
    if sid not in doc["dismissed"]:
        doc["dismissed"] = [*doc["dismissed"], sid][-500:]
        json_store.write(_path(), doc)


async def push_messages(hub: Any, local: datetime) -> list[dict[str, Any]]:
    """Once for each new one found, on a Saturday morning."""
    if local.weekday() != 5 or local.hour < 9:
        return []
    doc = _doc()
    new = [s for s in suggestions(local.date()) if s["id"] not in doc["pushed"]]
    if not new:
        return []
    doc["pushed"] = [*doc["pushed"], *(s["id"] for s in new)][-500:]
    json_store.write(_path(), doc)
    from app.push.notifier import message

    first = new[0]
    more = f" and {len(new) - 1} more" if len(new) > 1 else ""
    return [message(f"repeats:{local.date().isoformat()}", "brief", "Things you do every so often",
                    f"{first['title']} about every {first['gap']}{more}: make {'them' if more else 'it'} repeating tasks?", "/tasks?view=repeats")]
