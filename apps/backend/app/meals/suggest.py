"""A week of dinners, suggested (12.12).

For each night of the week with nothing planned, a dinner picked from the ones you have often and your Mealie
recipes:

- **Not again so soon**: a dinner you've had in the last 14 days isn't suggested, and none twice in a week.
- **Quick on busy nights**: a night with something in the calendar from 4:30pm gets a quick one (Mealie's time
  30 minutes or less, or a dinner that's quick by name: stir-fry, tacos, pasta, wraps...).
- **Less waste**: a dinner that shares ingredients with the rest of the week, or with what's already on the shopping
  list, ranks higher.

Accept them all with one tap, or one at a time (they go in the plan, and in Mealie, like any other).
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any

from app import quiet
from app.hub import sirisai_api
from app.hub.service import Hub
from app.meals import mealie, service

AGAIN_DAYS = 14
QUICK_MIN = 30
QUICK_WORDS = re.compile(r"stir[- ]?fry|taco|pasta|spaghetti|wrap|toastie|sandwich|omelette|burger|noodle|fried rice|quesadilla|"
                         r"salad|nachos|pizza|soup|eggs|leftover", re.I)
BUSY_FROM = 16 * 60 + 30
BUSY_TO = 20 * 60


def _minutes(text: Any) -> int | None:
    """Mealie's time ("30 minutes", "1 hour 15 minutes", "PT45M") in minutes."""
    if not text:
        return None
    t = str(text).lower()
    h = re.search(r"(\d+)\s*h", t)
    m = re.search(r"(\d+)\s*m", t)
    if not h and not m:
        n = re.search(r"\d+", t)
        return int(n.group()) if n else None
    return (int(h.group(1)) * 60 if h else 0) + (int(m.group(1)) if m else 0)


def quick(dish: dict[str, Any]) -> bool:
    mins = _minutes(dish.get("time"))
    if mins is not None:
        return mins <= QUICK_MIN
    return bool(QUICK_WORDS.search(dish.get("title") or ""))


def busy_nights(events: list[dict[str, Any]], start: date, days: int, tz: Any) -> set[str]:
    out = set()
    for e in events:
        if e.get("all_day") or not e.get("start"):
            continue
        try:
            s = datetime.fromisoformat(str(e["start"]).replace("Z", "+00:00")).astimezone(tz)
            f = datetime.fromisoformat(str(e.get("end") or e["start"]).replace("Z", "+00:00")).astimezone(tz)
        except ValueError:
            continue
        a, b = s.hour * 60 + s.minute, f.hour * 60 + f.minute if f.date() == s.date() else 24 * 60
        if a < BUSY_TO and b > BUSY_FROM and start <= s.date() < start + timedelta(days=days):
            out.add(s.date().isoformat())
    return out


def _words(items: list[str] | None) -> set[str]:
    return {service.norm(i) for i in items or [] if service.norm(i)}


def pick(dishes: list[dict[str, Any]], empty: list[str], busy: set[str], recent: dict[str, str], planned: list[dict[str, Any]],
         on_list: set[str], today: date) -> list[dict[str, Any]]:
    """For each empty night, the best dinner (score: how often you have it, shared ingredients, quick when busy)."""
    taken = {(p.get("slug") or p.get("title") or "").lower() for p in planned}
    week_words = set().union(*(_words(p.get("ingredients")) for p in planned)) if planned else set()
    out = []
    for night in empty:
        best, best_score, why = None, -1e9, ""
        for d in dishes:
            key = (d.get("slug") or d["title"]).lower()
            if key in taken:
                continue
            last = recent.get(key)
            if last and (date.fromisoformat(night) - date.fromisoformat(last)).days < AGAIN_DAYS:
                continue
            score = min(d.get("times") or 0, 10) * 1.0
            shared = len(_words(d.get("ingredients")) & (week_words | on_list))
            score += 2.0 * min(shared, 3)
            is_quick = quick(d)
            if night in busy:
                score += 8 if is_quick else -12
            if last:
                score += min((date.fromisoformat(night) - date.fromisoformat(last)).days, 60) / 20
            else:
                score += 1.5  # one you haven't had for a while
            if score > best_score:
                best, best_score = d, score
                bits = []
                if night in busy:
                    bits.append("quick, for a busy evening" if is_quick else "")
                if d.get("times"):
                    bits.append(f"you've had it {d['times']} times")
                if last:
                    bits.append(f"last on {date.fromisoformat(last).strftime('%-d %b')}")
                if shared:
                    bits.append("shares ingredients with the week")
                why = ", ".join(b for b in bits if b)
        if best:
            key = (best.get("slug") or best["title"]).lower()
            taken.add(key)
            week_words |= _words(best.get("ingredients"))
            out.append({"date": night, "title": best["title"], "slug": best.get("slug"), "recipe_id": best.get("recipe_id"),
                        "ingredients": best.get("ingredients"), "quick": quick(best), "why": why[:1].upper() + why[1:] if why else ""})
    return out


async def suggest(hub: Hub, start: date) -> dict[str, Any]:
    from app.brief.service import zone

    doc = service.load()
    wk = await service.week(start)
    empty = [d["date"] for d in wk["days"] if not d["dinner"] and d["date"] >= service.date.today().isoformat()]  # noqa: DTZ011
    planned = [d["dinner"] for d in wk["days"] if d["dinner"]]
    recent: dict[str, str] = {}
    for day, p in sorted(doc["plan"].items()):
        recent[(p.get("slug") or p.get("title") or "").lower()] = day
    dishes: dict[str, dict[str, Any]] = {}
    for key, row in doc["counts"].items():
        local = next((p for p in reversed(list(doc["plan"].values())) if (p.get("slug") or p.get("title") or "").lower() == key), {})
        dishes[key] = {"title": row["title"], "slug": row.get("slug"), "recipe_id": row.get("recipe_id"), "times": row["n"],
                       "ingredients": local.get("ingredients")}
    if mealie.configured():
        try:
            for r in await mealie.search("", limit=60):
                key = (r.get("slug") or r["name"]).lower()
                dishes.setdefault(key, {"title": r["name"], "slug": r.get("slug"), "recipe_id": r.get("id"), "times": 0})["time"] = r.get("time")
        except mealie.MealieError:
            pass
    try:
        cal = await sirisai_api.get(hub, "/siris/hub/v1/calendar", params={"start": start.isoformat(), "end": (start + timedelta(days=service.DAYS)).isoformat()},
                                    timeout=8.0) or {}
        busy = busy_nights(cal.get("events") or [], start, service.DAYS, zone())
    except Exception:  # noqa: BLE001
        quiet.note()
        busy = set()
    on_list = {service.norm(i) for i in ((doc.get("list") or {}).get("items") or []) if isinstance(i, str)}
    picks = pick(list(dishes.values()), empty, busy, recent, planned, on_list, start)
    return {"start": start.isoformat(), "suggestions": picks, "busy": sorted(busy),
            "why": None if dishes else "Plan a few dinners first (or connect Mealie): suggestions come from what you have."}


async def accept(items: list[dict[str, Any]], start: date) -> dict[str, Any]:
    out = None
    for i in items:
        out = await service.plan(date.fromisoformat(i["date"]), i["title"], i.get("slug"), i.get("recipe_id"), i.get("ingredients"), start=start)
    return out or await service.week(start)
