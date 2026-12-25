"""Things that usually come together (12.14).

From the timeline's last year, the pairs where one thing is usually followed by another within a couple of days:
a Bunnings trip before a garden task, a fuel stop after a walk out of town, groceries after a dinner plan. "Things"
are tasks done (by their words), shops paid (from the bank data), walks, workouts and dinners.

A pair counts when A happened at least MIN_TIMES times, B followed it within WINDOW_DAYS at least MIN_TIMES times,
and on at least SURE of A's days; B mustn't be something that happens most days anyway (the usual is that B is on
under COMMON of all days). When A happened today or yesterday and B hasn't followed yet, Home says so ("You usually
go to Bunnings after 'garden' tasks: 4 of 5 times") with **Add it as a task** or **Not related** (never offered again).
Kept in together.json.
"""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any

from app.services import json_store

LOOKBACK_DAYS = 365
WINDOW_DAYS = 2
MIN_TIMES = 3
SURE = 0.6
COMMON = 0.3
_STOP = {"the", "a", "an", "to", "for", "of", "and", "on", "in", "at", "my", "up", "get", "do", "with", "from", "new", "some"}


def _path():
    return json_store.data_path("SIRISOS_TOGETHER_PATH", "together.json")


def load() -> dict[str, Any]:
    doc = json_store.read(_path(), {}) or {}
    doc.setdefault("dismissed", [])
    doc.setdefault("added", {})
    doc.setdefault("pushed", [])
    return doc


def save(doc: dict[str, Any]) -> None:
    doc["pushed"] = doc["pushed"][-200:]
    json_store.write(_path(), doc)


def _words(title: str) -> str:
    words = [w for w in re.findall(r"[a-z']+", title.lower()) if w not in _STOP and len(w) > 2]
    return " ".join(words[:2])


def things(events: list[dict[str, Any]]) -> dict[str, set[str]]:
    """{thing: days it happened}. Things are named so they read well: "shop:bunnings", "task:mow lawn", "walk:merri creek"."""
    out: dict[str, set[str]] = defaultdict(set)
    for e in events:
        kind, day = e["kind"], e["day"]
        if kind == "spending":
            for shop in e.get("shops") or []:
                if shop:
                    out[f"shop:{shop}"].add(day)
        elif kind in ("task", "walk", "dinner"):
            key = _words(e["title"])
            if key:
                out[f"{kind}:{key}"].add(day)
        elif kind == "workout":
            out["workout:gym"].add(day)
    return out


def label(thing: str) -> str:
    kind, _, name = thing.partition(":")
    return {"shop": f"paying at {name.title()}", "task": f"\"{name}\" tasks", "walk": f"walking {name.title()}",
            "dinner": f"{name} for dinner", "workout": "the gym"}.get(kind, name)


def rules(events: list[dict[str, Any]], days_seen: int) -> list[dict[str, Any]]:
    seen = things(events)
    common = {t for t, ds in seen.items() if len(ds) > COMMON * max(days_seen, 1)}
    out = []
    for a, a_days in seen.items():
        if len(a_days) < MIN_TIMES:
            continue
        for b, b_days in seen.items():
            if b == a or b in common or len(b_days) < MIN_TIMES:
                continue
            followed = sum(1 for d in a_days
                           if any(0 <= (date.fromisoformat(x) - date.fromisoformat(d)).days <= WINDOW_DAYS for x in b_days))
            if followed >= MIN_TIMES and followed / len(a_days) >= SURE:
                out.append({"id": f"{a}->{b}", "a": a, "b": b, "times": followed, "of": len(a_days)})
    return sorted(out, key=lambda r: (-r["times"] / r["of"], -r["times"]))


def suggestions(today: date | None = None, events: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Pairs where A happened today or yesterday and B hasn't followed yet."""
    from app import timeline
    from app.tasks import service as tasks

    today = today or tasks.today()
    start = today - timedelta(days=LOOKBACK_DAYS)
    if events is None:
        events = timeline.events(start, today, include_private=False)
    doc = load()
    seen = things(events)
    recent = {(today - timedelta(days=n)).isoformat() for n in (0, 1)}
    past = [e for e in events if e["day"] < min(recent)]
    out = []
    for r in rules(past, LOOKBACK_DAYS):
        if r["id"] in doc["dismissed"]:
            continue
        last_a = max((d for d in seen.get(r["a"], set()) if d in recent), default=None)
        if not last_a:
            continue
        if any(d >= last_a for d in seen.get(r["b"], set())) or doc["added"].get(r["id"]) == last_a:
            continue
        kind, _, name = r["b"].partition(":")
        task = {"shop": f"Go to {name.title()}", "task": name.capitalize(), "walk": f"Walk {name.title()}", "dinner": f"Plan {name} for dinner",
                "workout": "Go to the gym"}.get(kind, name)
        out.append({**r, "on": last_a, "task": task,
                    "text": f"You usually follow {label(r['a'])} with {label(r['b'])}: {r['times']} of {r['of']} times."})
    return out[:5]


def add_task(rule_id: str, today: date | None = None) -> dict[str, Any]:
    from app.tasks import service as tasks, store

    today = today or tasks.today()
    found = next((s for s in suggestions(today) if s["id"] == rule_id), None)
    if found is None:
        raise KeyError(rule_id)
    t = tasks.add(store.Task(title=found["task"], due=today.isoformat(), notes=found["text"]))
    doc = load()
    doc["added"][rule_id] = found["on"]
    save(doc)
    return {"text": f"Added \"{t.title}\" for today.", "task": f"sirisos:{t.id}"}


def not_related(rule_id: str) -> dict[str, Any]:
    doc = load()
    if rule_id not in doc["dismissed"]:
        doc["dismissed"].append(rule_id)
    save(doc)
    return {"ok": True}


async def push_messages(hub: Any, local: datetime) -> list[dict[str, Any]]:
    """Once per pair and day, from 4pm (time to still do it)."""
    if local.hour < 16:
        return []
    doc = load()
    found = [s for s in suggestions(local.date()) if f"{s['id']}@{s['on']}" not in doc["pushed"]]
    if not found:
        return []
    from app.push.notifier import message

    doc["pushed"] += [f"{s['id']}@{s['on']}" for s in found]
    save(doc)
    s = found[0]
    return [message(f"together:{s['id']}@{s['on']}", "nudges", "Usually comes next", s["text"], "/?view=together")]
