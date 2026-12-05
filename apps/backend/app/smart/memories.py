"""Looking back (12.14): on this day a year ago, and how decisions turned out.

**One year ago this week** (Sunday and Monday on Home): the week a year ago from the timeline (walks, trips,
workouts, what got done, what was spent) and Siris's notes and updates from then (SirisAI 4.38's on-this-day; while
the vault is young, 1, 3 or 6 months back), each linking back.

**How did it turn out?** Decisions in Siris's Decision Log ("- **2026-09-02** Removed Authentik. *Why:* ...") come
back three months on, and again at six: a card asks how it turned out. The answer goes under the decision in the
Decision Log ("*How it turned out (3 months on, 4 Dec 2026):* ..."), written as Brad's own edit, so it's in the
note's history. **Not now** asks again next week; **Skip** doesn't ask at that stage again. Kept in decisions.json.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any

from app.hub import sirisai_api
from app.services import json_store

DECISION_LOG = "Decision Log"
STAGES = ((90, "3 months"), (180, "6 months"))
STAGE_WINDOW = 45           # days after a stage it's still asked
LINE = re.compile(r"^- \*\*(\d{4}-\d{2}-\d{2})\*\* (.+)$")


# -- one year ago this week ---------------------------------------------------------------------------------------------

def _summary(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The year-ago week in a few lines, by kind."""
    by: dict[str, list[dict[str, Any]]] = {}
    for e in events:
        by.setdefault(e["kind"], []).append(e)
    out = []
    for e in by.get("trip", []):
        out.append({"kind": "trip", "text": e["title"], "day": e["day"], "url": e.get("url") or "/travel"})
    walks = by.get("walk", [])
    if walks:
        out.append({"kind": "walk", "text": "Walked " + ", ".join(dict.fromkeys(w["title"] for w in walks[:3])) + (f" and {len(walks) - 3} more" if len(walks) > 3 else ""),
                    "day": walks[0]["day"], "url": "/trails"})
    gym = by.get("workout", [])
    if gym:
        out.append({"kind": "workout", "text": f"{len(gym)} workout{'s' if len(gym) != 1 else ''}", "day": gym[0]["day"], "url": "/gym"})
    tasks = by.get("task", [])
    if tasks:
        out.append({"kind": "task", "text": "Got done: " + "; ".join(t["title"] for t in tasks[:3]) + (f" and {len(tasks) - 3} more" if len(tasks) > 3 else ""),
                    "day": tasks[0]["day"], "url": "/timeline"})
    return out


async def year_ago(hub: Any, today: date) -> dict[str, Any]:
    from app import timeline

    try:
        then = today.replace(year=today.year - 1)
    except ValueError:  # 29 February
        then = today - timedelta(days=365)
    start, end = then - timedelta(days=3), then + timedelta(days=3)
    events = timeline.events(start, end, include_private=False)
    notes = []
    try:
        body = await sirisai_api.get(hub, "/siris/hub/v1/on-this-day", params={"limit": 5}, timeout=15.0) or {}
        # 12.18: only a year or more ago. While the vault is young, SirisAI's on-this-day also gives 1, 3 and 6 months
        # back, and those showed under "One year ago this week" as "a month ago".
        notes = [n for n in body.get("notes") or [] if n.get("title") and "year" in str(n.get("ago") or "")]
    except sirisai_api.SirisAIError:
        pass
    decided = []
    try:
        decided = [d for d in await decisions(hub) if start.isoformat() <= d["date"] <= end.isoformat()]
    except sirisai_api.SirisAIError:
        pass
    return {"from": start.isoformat(), "to": end.isoformat(), "lines": _summary(events), "notes": notes,
            "decisions": [{"date": d["date"], "text": d["text"]} for d in decided]}


def show_year_ago(local: datetime) -> bool:
    return local.weekday() in (6, 0)


# -- how decisions turned out -------------------------------------------------------------------------------------------

def _path():
    return json_store.data_path("SIRISOS_DECISIONS_PATH", "decisions.json")


def _load() -> dict[str, Any]:
    doc = json_store.read(_path(), {}) or {}
    doc.setdefault("done", {})     # "<date> <text[:60]>|<stage>" -> "answered" | "skipped"
    doc.setdefault("later", {})    # same key -> ISO date to ask again from
    return doc


def _id(d: dict[str, Any]) -> str:
    return f"{d['date']} {d['text'][:60]}"


def parse(body: str) -> list[dict[str, Any]]:
    out = []
    for line in body.splitlines():
        m = LINE.match(line.strip())
        if m:
            text = re.sub(r"\s*\*Source:.*$", "", m.group(2)).strip()
            text = re.sub(r"\[\[([^\]|]+)\|?([^\]]*)\]\]", lambda x: x.group(2) or x.group(1), text)
            out.append({"date": m.group(1), "text": text, "line": line.strip()})
    return out


async def decisions(hub: Any) -> list[dict[str, Any]]:
    note = await sirisai_api.get(hub, "/siris/brain/note", params={"title": DECISION_LOG}, timeout=15.0)
    return parse((note or {}).get("body") or "")


def due(found: list[dict[str, Any]], today: date, doc: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    doc = doc or _load()
    out = []
    for d in found:
        age = (today - date.fromisoformat(d["date"])).days
        for days, label in STAGES:
            key = f"{_id(d)}|{label}"
            if days <= age < days + STAGE_WINDOW and key not in doc["done"] and doc["later"].get(key, "") <= today.isoformat():
                out.append({"id": key, "date": d["date"], "text": d["text"], "stage": label,
                            "question": f"{label} ago you decided: {d['text'].split(' *Why:*')[0]} How did it turn out?"})
                break
    return out[:3]


async def follow_ups(hub: Any, today: date) -> list[dict[str, Any]]:
    try:
        return due(await decisions(hub), today)
    except sirisai_api.SirisAIError:
        return []


async def answer(hub: Any, key: str, text: str, today: date) -> dict[str, Any]:
    """Write how it turned out under the decision, in the Decision Log."""
    note = await sirisai_api.get(hub, "/siris/brain/note", params={"title": DECISION_LOG}, timeout=15.0) or {}
    body = note.get("body") or ""
    found = next((d for d in parse(body) if key.startswith(_id(d) + "|")), None)
    if found is None:
        raise KeyError(key)
    stage = key.rsplit("|", 1)[1]
    line = f"  - *How it turned out ({stage} on, {today.day} {today:%b %Y}):* {text.strip()}"
    lines = body.splitlines()
    at = next(i for i, ln in enumerate(lines) if ln.strip() == found["line"])
    while at + 1 < len(lines) and lines[at + 1].startswith("  - "):  # after any earlier follow-ups
        at += 1
    lines.insert(at + 1, line)
    await sirisai_api.post(hub, "/siris/brain/edit", json={"title": DECISION_LOG, "body": "\n".join(lines) + "\n", "version": note.get("version")},
                           timeout=30.0)
    doc = _load()
    doc["done"][key] = "answered"
    json_store.write(_path(), doc)
    return {"text": "Saved in the Decision Log."}


def later(key: str, today: date, skip: bool = False) -> dict[str, Any]:
    doc = _load()
    if skip:
        doc["done"][key] = "skipped"
    else:
        doc["later"][key] = (today + timedelta(days=7)).isoformat()
    json_store.write(_path(), doc)
    return {"ok": True}
