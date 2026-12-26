"""Your week, together (12.78.0): recovery, training, sleep and body measurements side by side, and what only shows
when they are (the waist coming down while the lifts go up). Rules decide what's pointed out; no model does.

Weeks are the last 7 days, the 7 before, and so on, so a week is never half finished. Each part is this week against the
4 weeks before. The daily figures are SirisAI's, the workouts and measurements SirisOS's own (My SETSTRA syncs them).
Guidance, not diagnosis: it says what moved together, never why for certain."""

from __future__ import annotations

import asyncio
from datetime import date, timedelta
from statistics import median
from typing import Any

from app.gym import service as gym, store
from app.health import service as health
from app.hub import sirisai_api
from app.hub.service import Hub
from app.tasks import service as tasks

WEEKS = 8
BEFORE = 4  # weeks this one is compared with
NIGHTS = 3  # days a week needs before its average counts
# What a change has to pass to be more than noise: a tape measure is good to about a centimetre.
STEADY = {"weight": 0.5, "body_fat": 0.7}
STEADY_CM = 0.9
TOOL = "health_week"


def _mean(xs: list[float]) -> float | None:
    return sum(xs) / len(xs) if xs else None


def weekly(values: dict[str, float], today: date, least: int = NIGHTS) -> list[float | None]:
    """Each week's average, oldest first."""
    out = []
    for w in range(WEEKS - 1, -1, -1):
        got = [v for i in range(7) if (v := values.get((today - timedelta(days=7 * w + i)).isoformat())) is not None]
        out.append(_mean(got) if len(got) >= least else None)
    return out


def _against(points: list[float | None]) -> tuple[float | None, float | None]:
    """This week, and the average of the weeks before it (two at least)."""
    before = [p for p in points[-1 - BEFORE:-1] if p is not None]
    return points[-1], _mean(before) if len(before) >= 2 else None


def _direction(change: float | None, steady: float) -> str | None:
    if change is None:
        return None
    return "steady" if abs(change) < steady else "up" if change > 0 else "down"


def _part(points: list[float | None], digits: int, steady: float) -> dict[str, Any] | None:
    now, before = _against(points)
    if now is None:
        return None
    change = now - before if before is not None else None
    return {"value": round(now, digits), "before": round(before, digits) if before is not None else None,
            "change": round(change, digits) if change is not None else None, "direction": _direction(change, steady),
            "points": [round(p, digits) if p is not None else None for p in points]}


def lifts(doc: store.GymDoc, today: date) -> dict[str, Any] | None:
    """How the lifts moved: each exercise's best estimated 1RM in the last 4 weeks against the 4 before, the middle one."""
    recent, earlier = (today - timedelta(days=27)).isoformat(), (today - timedelta(days=55)).isoformat()
    known = gym.exercises(doc)
    best: dict[str, list[float]] = {}
    for s in store.counted(doc):
        day = gym.day_of(s.started_at)
        if not earlier <= day <= today.isoformat():
            continue
        for e in s.entries:
            info = known.get(e.exercise) or {}
            if info.get("assisted") or info.get("kind") == "bodyweight":
                continue  # its weight is the help, or only what's added to you: a percentage of it says little
            est = [v for x in gym.working(e.sets) if (v := gym.e1rm(x.weight, x.reps))]
            if est:
                pair = best.setdefault(e.exercise, [0.0, 0.0])
                i = 1 if day >= recent else 0
                pair[i] = max(pair[i], *est)
    moved = {ex: (b - a) / a * 100 for ex, (a, b) in best.items() if a and b}
    if len(moved) < 2:
        return None
    pct = median(moved.values())
    top = max(moved, key=lambda ex: moved[ex])
    return {"change_pct": round(pct, 1), "exercises": len(moved), "direction": _direction(pct, 2),
            "best": {"name": (known.get(top) or {}).get("name", top), "change_pct": round(moved[top], 1)} if moved[top] >= 2 else None}


def training(doc: store.GymDoc, today: date) -> dict[str, Any] | None:
    first = (today - timedelta(days=7 * WEEKS - 1)).isoformat()
    sessions, sets = [0] * WEEKS, [0] * WEEKS
    counted = store.counted(doc)
    for s in counted:
        day = gym.day_of(s.started_at)
        if first <= day <= today.isoformat():
            w = WEEKS - 1 - (today - date.fromisoformat(day)).days // 7
            sessions[w] += 1
            sets[w] += sum(len(gym.working(e.sets)) for e in s.entries)
    if not any(sessions):
        return None
    # Weeks before the first workout ever aren't weeks off.
    began = min(gym.day_of(s.started_at) for s in counted)
    points = [n if (today - timedelta(days=7 * (WEEKS - 1 - i))).isoformat() >= began else None for i, n in enumerate(sets)]
    now, before = _against(points)
    pct = (now - before) / before * 100 if before else None
    return {"sessions": sessions[-1], "value": sets[-1], "before": round(before) if before is not None else None,
            "change_pct": round(pct) if pct is not None else None, "direction": _direction(pct, 15), "points": points, "lifts": lifts(doc, today)}


def _label(part: str) -> str:
    return part.replace("_", " ").capitalize()


def body(series: dict[str, list[tuple[str, float]]], today: date) -> list[dict[str, Any]]:
    """Each measurement's latest against about a month earlier. Weight is averaged over a week at each end, as it moves
    by a kilo in a day."""
    out = []
    for part, rows in series.items():
        rows = sorted(rows)
        if not rows or rows[-1][0] < (today - timedelta(days=35)).isoformat():
            continue
        last = date.fromisoformat(rows[-1][0])
        value = rows[-1][1]
        earlier = [(abs((last - date.fromisoformat(d)).days - 28), d, v) for d, v in rows if 14 <= (last - date.fromisoformat(d)).days <= 70]
        row: dict[str, Any] = {"part": part, "label": _label(part), "unit": {"weight": "kg", "body_fat": "%"}.get(part, "cm"), "date": rows[-1][0]}
        since = min(earlier)[1] if earlier else None
        was = min(earlier)[2] if earlier else None
        if part == "weight":
            def week_to(end: date) -> float | None:
                return _mean([v for d, v in rows if 0 <= (end - date.fromisoformat(d)).days < 7])
            value = week_to(last) or value
            was = week_to(date.fromisoformat(since)) if since else None
        change = value - was if was is not None else None
        out.append({**row, "value": round(value, 1), "before": round(was, 1) if was is not None else None, "since": since,
                    "change": round(change, 1) if change is not None else None, "direction": _direction(change, STEADY.get(part, STEADY_CM))})
    order = ["weight", "waist", "body_fat"]
    return sorted(out, key=lambda r: order.index(r["part"]) if r["part"] in order else len(order))


def body_series(doc: store.GymDoc, days: list[dict[str, Any]]) -> dict[str, list[tuple[str, float]]]:
    """What was measured or typed in, with Apple Health's weight and body fat first where it has the day."""
    parts = [n for n in store.Measurement.model_fields if n not in ("id", "date", "note")]
    found: dict[str, dict[str, float]] = {}
    for m in (x.by_side() for x in doc.measurements):
        for p in parts:
            if (v := getattr(m, p)) is not None:
                found.setdefault(p, {})[m.date] = float(v)
    for d in days:
        for metric, p in (("weight_kg", "weight"), ("body_fat_pct", "body_fat")):
            v = (d.get("metrics") or {}).get(metric)
            if isinstance(v, (int, float)) and v > 0:
                found.setdefault(p, {})[str(d.get("date"))] = float(v)
    return {p: list(rows.items()) for p, rows in found.items()}


def _hm(hours: float) -> str:
    minutes = round(abs(hours) * 60)
    return f"{minutes} minutes" if minutes < 60 else f"{minutes // 60} h {minutes % 60:02d} min"


def notes(recovery: dict[str, Any] | None, train: dict[str, Any] | None, sleep: dict[str, Any] | None,
          measured: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """What stands out across the parts, most telling first: {"key", "text", "good"}."""
    out: list[dict[str, Any]] = []

    def say(key: str, text: str, good: bool | None) -> None:
        out.append({"key": key, "text": text, "good": good})

    def way(part: dict[str, Any] | None) -> str | None:
        return (part or {}).get("direction")

    by = {r["part"]: r for r in measured}
    waist, weight = by.get("waist"), by.get("weight")
    lift = (train or {}).get("lifts")
    up = f"your lifts are up about {abs(lift['change_pct']):g}%" if lift else ""
    if way(waist) == "down" and way(lift) == "up":
        say("waist-lifts", f"Your waist is down {abs(waist['change']):g} cm while {up}. Usually that's losing fat and keeping your muscle.", True)
    elif way(weight) == "down" and way(lift) == "up":
        say("weight-lifts", f"Your weight is down {abs(weight['change']):g} kg while {up}, so you're losing weight without losing strength.", True)
    elif way(weight) == "up" and way(lift) == "up" and way(waist) in ("steady", "down"):
        say("gaining", f"Your weight is up {weight['change']:g} kg and {up}, but your waist hasn't grown. That points to muscle.", True)
    elif way(waist) == "up" and way(lift) != "up":
        say("waist-up", f"Your waist is up {waist['change']:g} cm over the month and your lifts aren't climbing with it.", False)
    if way(lift) == "down" and way(weight) == "down":
        say("losing-strength", f"Your lifts are down about {abs(lift['change_pct']):g}% as your weight drops {abs(weight['change']):g} kg. "
            "Eating a little more, protein first, may hold on to your strength.", False)
    tired = way(recovery) == "down"
    if tired and way(sleep) == "down":
        say("sleep-recovery", f"You're sleeping {_hm(sleep['change'])} less a night, and your recovery is down {abs(recovery['change'])} points with it.", False)
    elif tired and way(train) == "up":
        say("training-recovery", f"You did {train['change_pct']}% more sets than usual and your recovery is down {abs(recovery['change'])} points. "
            "An easier few days would let it catch up.", False)
    elif tired:
        say("recovery-alone", f"Your recovery is down {abs(recovery['change'])} points, though your sleep and training look much as usual.", False)
    elif way(recovery) == "up" and way(sleep) == "up":
        say("sleep-helping", f"You're sleeping {_hm(sleep['change'])} more a night, and your recovery is up {recovery['change']} points with it.", True)
    elif way(train) == "up" and way(recovery) in ("steady", "up"):
        say("handling-it", f"You did {train['change_pct']}% more sets than usual and your recovery held up, so you're handling it.", True)
    return out


def build(today: date, days: list[dict[str, Any]], readiness: list[dict[str, Any]], need: float | None, doc: store.GymDoc) -> dict[str, Any]:
    scores = {str(r.get("date")): float(r["score"]) for r in readiness if isinstance(r.get("score"), (int, float))}
    slept = {str(d.get("date")): float(v) for d in days if isinstance(v := (d.get("metrics") or {}).get("sleep_hours"), (int, float)) and v > 0}
    recovery = _part(weekly(scores, today), 0, 4)
    if recovery:
        recovery = {k: ([None if p is None else int(p) for p in v] if k == "points" else int(v) if isinstance(v, float) else v) for k, v in recovery.items()}
    sleep = _part(weekly(slept, today), 2, 0.33)
    if sleep:
        sleep["target"] = need
    train = training(doc, today)
    measured = body(body_series(doc, days), today)
    found = notes(recovery, train, sleep, measured)
    out = {"today": today.isoformat(), "from": (today - timedelta(days=6)).isoformat(), "recovery": recovery, "training": train, "sleep": sleep,
           "body": measured, "notes": found}
    out["available"] = sum(bool(x) for x in (recovery, train, sleep, measured)) >= 2
    # Something to compare: without it, "nothing stands out" would be a claim it can't make.
    out["compared"] = any((p or {}).get("direction") for p in (recovery, train, sleep, *measured))
    out["text"] = text(out)
    return out


def text(w: dict[str, Any]) -> str:
    """The whole card in words, for SirisAI to answer from."""
    if not w["available"]:
        return "There isn't enough yet to put the week together: it needs a couple of weeks of recovery, sleep, training or measurements."
    lines = [n["text"] for n in w["notes"]]
    if not lines and w["compared"]:
        lines.append("Nothing stands out this week.")

    def than(part: dict[str, Any], unit: str = "") -> str:
        return f" (the 4 weeks before: {part['before']:g}{unit})" if part.get("before") is not None else ""

    if r := w["recovery"]:
        lines.append(f"Recovery averaged {r['value']} out of 100 over the last 7 days{than(r)}.")
    if t := w["training"]:
        lines.append(f"Training: {t['sessions']} workout{'' if t['sessions'] == 1 else 's'} and {t['value']} working sets{than(t, ' sets a week')}.")
        if x := t["lifts"]:
            best = f", most on {x['best']['name']} ({x['best']['change_pct']:+g}%)" if x["best"] else ""
            lines.append(f"Lifts over the last 4 weeks against the 4 before: {x['change_pct']:+g}% across {x['exercises']} exercises{best}.")
    if s := w["sleep"]:
        lines.append(f"Sleep averaged {s['value']:g} hours a night{than(s, ' hours')}" + (f", with a target of {s['target']:g}" if s.get("target") else "") + ".")
    for b in w["body"]:
        moved = f", {b['change']:+g} {b['unit']} since {b['since']}" if b["change"] is not None else ""
        lines.append(f"{b['label']}: {b['value']:g} {b['unit']} on {b['date']}{moved}.")
    return " ".join(lines)


async def week(hub: Hub) -> dict[str, Any]:
    span = {"days": 7 * WEEKS + 21}  # and enough before for a measurement to be compared with
    seen, daily, tools = await asyncio.gather(health.overview(hub), sirisai_api.get(hub, "/siris/hub/v1/health/days", params=span, timeout=8.0),
                                              sirisai_api.get(hub, "/siris/tools", timeout=5.0))
    if seen.get("guest_mode") or (daily or {}).get("guest_mode"):
        return {"available": False, "guest_mode": True}
    out = build(tasks.today(), (daily or {}).get("days") or [], seen.get("readiness_history") or [], (seen.get("sleep") or {}).get("need"), store.load())
    # SirisAI can be asked about it once it has the tool.
    out["ask"] = isinstance(tools, list) and any(isinstance(t, dict) and t.get("name") == TOOL for t in tools)
    return out
