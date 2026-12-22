"""Lift goals: one list, the same in My SETSTRA and on SirisOS's SETSTRA page (12.68).

They were two. My SETSTRA's goals went only to Your year (12.39), and the SETSTRA page showed its own `lift_goals`, so a
goal set in the app never showed on the page, and one set on the page never reached the app.

`GymDoc.lift_goals` is now the one list. My SETSTRA sends all of its goals each time (`PUT /api/v1/goals/setstra`), and
what it sent last is kept in `doc.setstra["goals"]`, so each goal is compared three ways: only what changed in the app
is changed here, and a goal added, changed or taken off on the page stands until the app has fetched it (from
`GET /api/v1/gym/export.json`). Your year follows the list (app/goals/service.py).
"""

from __future__ import annotations

from typing import Any

from app.gym.store import GymDoc

MOST = 100
KEYS = ("exercise", "target", "by", "reps")


def plain(g: dict[str, Any]) -> dict[str, Any]:
    """A goal as it's kept and compared: no `reps` when it's an estimated one-rep max."""
    return {k: g[k] for k in KEYS if g.get(k) is not None}


def sent(doc: GymDoc) -> dict[str, dict[str, Any]]:
    """What My SETSTRA last sent, by exercise, with the name it has there."""
    return doc.setstra.get("goals") or {}


def adopt(doc: GymDoc, yearly: list[dict[str, Any]]) -> bool:
    """Once: the goals My SETSTRA sent before 12.68, which only Your year kept, onto the list. True when it changed
    anything (save it). The app sends its goals only when they change, so they can't be waited for."""
    if "goals" in doc.setstra or not yearly:
        return False
    theirs: dict[str, dict[str, Any]] = {}
    for g in sorted(yearly, key=lambda g: str(g.get("by") or "")):  # one an exercise, as in the app: the latest day
        if g.get("exercise") and g.get("target") and g.get("by"):
            theirs[g["exercise"]] = {**plain(g), "name": g.get("name") or ""}
    doc.lift_goals = ([g for g in doc.lift_goals if g.get("exercise") not in theirs] + [plain(g) for g in theirs.values()])[-MOST:]
    doc.setstra["goals"] = theirs
    return True


def take(doc: GymDoc, incoming: list[dict[str, Any]]) -> None:
    """My SETSTRA's whole list: what it added, changed or took off since it last sent one."""
    before = sent(doc)
    now = {g["exercise"]: {**plain(g), "name": g.get("name") or ""} for g in incoming}
    changed = {ex: plain(g) for ex, g in now.items() if ex not in before or plain(before[ex]) != plain(g)}
    gone = set(before) - set(now)
    kept = [g for g in doc.lift_goals if g.get("exercise") not in changed and g.get("exercise") not in gone]
    doc.lift_goals = (kept + list(changed.values()))[-MOST:]
    doc.setstra["goals"] = now


def put(doc: GymDoc, goals: list[dict[str, Any]]) -> None:
    """The page's whole list. One an exercise, as in the app: the last one stands. A page from before 12.68 doesn't
    send `reps`, so a goal it didn't otherwise change keeps its own."""
    was = {g.get("exercise"): g for g in doc.lift_goals}
    out: dict[str, dict[str, Any]] = {}
    for g in goals:
        old = was.get(g["exercise"]) or {}
        if "reps" not in g and (old.get("target"), old.get("by")) == (g["target"], g["by"]):
            g = {**g, "reps": old.get("reps")}
        out.pop(g["exercise"], None)
        out[g["exercise"]] = plain(g)
    doc.lift_goals = list(out.values())[-MOST:]
