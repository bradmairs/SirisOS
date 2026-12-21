"""The year in review (12.66): health, training, money, walks, goals, work and home on one page, for any year.

A year still going is shown so far. From 2 January last year's is ready: a notification says so once, and it's saved to
Siris as "2026 in Review", with a button to save it (again) whenever you like. The note leaves the health figures out,
as the monthly recap does: Brad doesn't want health numbers copied into his notes.

Kept in year-review.json (SIRISOS_YEAR_REVIEW_PATH): which years were announced and when each was saved.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date, datetime
from typing import Any

from app.hub import sirisai_api
from app.hub.service import Hub
from app.services import json_store

log = logging.getLogger(__name__)

HEALTH: list[tuple[str, str, str, int, bool]] = [  # metric, label, unit, decimals, more is better
    ("sleep_hours", "Sleep a night", "h", 1, True),
    ("resting_heart_rate", "Resting heart rate", "bpm", 0, False),
    ("heart_rate_variability", "HRV", "ms", 0, True),
    ("steps", "Steps a day", "", 0, True),
    ("exercise_minutes", "Exercise a day", "min", 0, True),
]
ANNOUNCE_DAY, ANNOUNCE_HOUR, ANNOUNCE_UNTIL = 2, 9, 31  # January


def _path():
    return json_store.data_path("SIRISOS_YEAR_REVIEW_PATH", "year-review.json")


def _state() -> dict[str, Any]:
    return json_store.read(_path(), {}) or {}


def _mark(year: int, **what: Any) -> None:
    state = _state()
    state.setdefault(str(year), {}).update(what)
    json_store.write(_path(), state)


def _quiet(fn, *args: Any) -> Any:
    """One part that can't be read leaves the rest of the page there."""
    try:
        return fn(*args)
    except Exception:  # noqa: BLE001
        log.exception("Year in review: %s", getattr(fn, "__name__", fn))
        return None


async def health(hub: Hub, year: int, today: date) -> dict[str, Any] | None:
    from app.health import period

    end = min(date(year, 12, 31), today)
    got = await period.days(hub, f"{year - 1}-01-01", end.isoformat())
    if got is None or not got[0]:
        return None
    data, workouts = got
    same = f"{year - 1}{end.isoformat()[4:]}" if end.isoformat()[5:] != "02-29" else f"{year - 1}-02-28"
    rows = []
    for key, label, unit, places, more in HEALTH:
        value = period.average(data, key, f"{year}-01-01", end.isoformat())
        if value is not None:
            before = period.average(data, key, f"{year - 1}-01-01", same)
            rows.append({"key": key, "label": label, "unit": unit, "places": places, "more_is_better": more,
                         "value": round(value, 2), "before": round(before, 2) if before is not None else None})
    weights = period.values(data, "weight_kg", f"{year}-01-01", end.isoformat())
    weight = {"start": round(weights[0][1], 1), "end": round(weights[-1][1], 1)} if len(weights) >= 2 else None
    ours = [w for w in workouts if w["workout_date"][:4] == str(year)]
    run = sum(float(w.get("km") or 0) for w in ours if "run" in w["name"].lower())
    if not rows and not weight and not ours:
        return None
    return {"rows": rows, "weight": weight, "runs_km": round(run, 1),
            "sleep_months": [round(v, 2) if (v := period.average(data, "sleep_hours", f"{year}-{m:02d}-01", f"{year}-{m:02d}-31")) is not None else None for m in range(1, 13)]}


def training(year: int) -> dict[str, Any] | None:
    from app.gym import coach, store

    y = coach.year(store.load(), year)
    return y if y["sessions"] or y["previous"]["sessions"] else None


def money(year: int, today: date) -> dict[str, Any] | None:
    from app.budget import actuals, service as budget

    names = {l["id"]: l.get("name") or "" for l in actuals._lines()}  # noqa: SLF001
    spent = [0.0] * 12
    before = 0.0
    income = 0.0
    by: dict[str, float] = {}
    upto = f"{year - 1}{today.isoformat()[4:]}" if year == today.year else f"{year - 1}-12-31"
    for t in actuals.load()["transactions"]:
        if t.get("ignored"):
            continue
        y = t["date"][:4]
        if y == str(year):
            if t["amount"] < 0:
                spent[int(t["date"][5:7]) - 1] -= t["amount"]
                name = names.get(t.get("line_id") or "")
                if name:
                    by[name] = by.get(name, 0.0) - t["amount"]
            else:
                income += t["amount"]
        elif y == str(year - 1) and t["amount"] < 0 and t["date"] <= upto:
            before -= t["amount"]
    worth = {s["month"]: s["net_worth"] for s in actuals.balances()["series"]}
    inside = [worth[m] for m in sorted(worth) if m[:4] == str(year)]
    opening = next((worth[m] for m in sorted(worth, reverse=True) if m[:4] < str(year)), inside[0] if inside else None)
    if not any(spent) and not income and not inside:
        return None
    return {"spent": round(sum(spent), 2), "spent_before": round(before, 2) or None, "income": round(income, 2), "months": [round(v, 2) for v in spent],
            "top": [{"name": n, "amount": round(a, 2)} for n, a in sorted(by.items(), key=lambda x: -x[1])[:5]],
            "net_worth": inside[-1] if inside else None, "net_worth_change": round(inside[-1] - opening, 2) if inside and opening is not None else None,
            "currency": budget.get().get("currency", "AUD")}


def walks(year: int) -> dict[str, Any] | None:
    from app.trails import service as trails

    every = trails.load()["walks"]
    ours = [w for w in every if w["start"][:4] == str(year)]
    before = [w for w in every if w["start"][:4] == str(year - 1)]
    if not ours:
        return None
    place = lambda w: (w.get("landmarks") or {}).get("locality")  # noqa: E731
    earlier = {place(w) for w in every if w["start"][:4] < str(year)}
    longest = max(ours, key=lambda w: w.get("km") or 0)
    months = [0.0] * 12
    for w in ours:
        months[int(w["start"][5:7]) - 1] += w.get("km") or 0
    return {"walks": len(ours), "hikes": sum(w.get("kind") == "hike" for w in ours), "km": round(sum(w.get("km") or 0 for w in ours), 1),
            "ascent_m": round(sum(w.get("ascent_m") or 0 for w in ours)), "before_km": round(sum(w.get("km") or 0 for w in before), 1),
            "longest": {"id": longest["id"], "name": longest["name"], "km": longest.get("km"), "date": longest["start"][:10]},
            "new_places": sorted({place(w) for w in ours} - earlier - {None}), "months": [round(m, 1) for m in months]}


async def goals(hub: Hub, year: int, today: date) -> list[dict[str, Any]] | None:
    from app.goals import service as gl

    try:
        g = await gl.overview(hub, year, today)
    except Exception:  # noqa: BLE001
        log.exception("Year in review: goals")
        return None
    return [{"title": x["title"], "percent": x["percent"], "state": x["state"]} for x in g["goals"]] or None


def work(year: int) -> dict[str, Any] | None:
    from app.career import store as career
    from app.trends import log as daily
    from app.work import timesheet

    y = str(year)
    hours = round(sum(e["hours"] for e in timesheet.load() if e["date"].startswith(y)), 1)
    cpd = round(sum(r.hours for r in career.load().cpd.records if r.date and r.date.startswith(y)), 1)
    done = sum(int(e.get("tasks_done") or 0) for d, e in daily.days().items() if d.startswith(y))
    return {"timesheet_hours": hours, "cpd_hours": cpd, "tasks_done": done} if hours or cpd or done else None


def habits(year: int, today: date) -> list[dict[str, Any]] | None:
    from datetime import timedelta

    from app.mind import service as mind

    first, last = date(year, 1, 1), min(date(year, 12, 31), today)
    out = []
    for h in mind.load()["habits"]:
        since = max(first, date.fromisoformat(h.get("created") or first.isoformat()))
        due = [d for i in range((last - since).days + 1) if mind._due(h, d := since + timedelta(days=i))]  # noqa: SLF001
        done = set(h.get("done", []))
        kept = sum(d.isoformat() in done for d in due)
        if kept:
            out.append({"name": h["name"], "kept": kept, "of": len(due)})
    return sorted(out, key=lambda h: -h["kept"]) or None


def trips(year: int, today: date) -> list[dict[str, Any]] | None:
    from app.travel import service as travel

    return [{"name": t["destination"], "start": t["start"], "end": t["end"]} for t in travel.load()
            if t["start"][:4] == str(year) and t["start"] <= today.isoformat()] or None


def home(year: int, today: date) -> dict[str, Any] | None:
    from app import car, costs

    c = costs.overview(today, None, year)
    spent = next((y for y in car.costs(car.logbook.load(), today)["years"] if y["year"] == year), None)
    out = {"running": c["total"] or None, "running_before": c["last_so_far"] or None, "kinds": [k for k in c["kinds"] if k["total"]],
           "car": spent["total"] if spent and spent["total"] else None, "car_km": spent["km"] if spent and spent["km"] else None}
    return out if out["running"] or out["car"] or out["car_km"] else None


def years(today: date) -> list[int]:
    """The years there's something to show for, newest first."""
    from app.budget import actuals
    from app.gym import store
    from app.trails import service as trails

    seen = {today.year}
    for dates in (_quiet(lambda: [t["date"] for t in actuals.load()["transactions"]]), _quiet(lambda: [s.started_at for s in store.load().sessions]),
                  _quiet(lambda: [w["start"] for w in trails.load()["walks"]])):
        seen |= {int(d[:4]) for d in dates or [] if d[:4].isdigit()}
    return sorted((y for y in seen if 2000 <= y <= today.year), reverse=True)


async def build(hub: Hub, year: int, today: date) -> dict[str, Any]:
    def ours() -> dict[str, Any]:
        return {"years": years(today), "training": _quiet(training, year), "money": _quiet(money, year, today), "walks": _quiet(walks, year), "work": _quiet(work, year),
                "habits": _quiet(habits, year, today), "trips": _quiet(trips, year, today), "home": _quiet(home, year, today)}

    # A year of workouts takes a second to add up: not while everything else waits.
    h, g, rest = await asyncio.gather(health(hub, year, today), goals(hub, year, today), asyncio.to_thread(ours))
    st = _state().get(str(year), {})
    return {"year": year, "today": today.isoformat(), "so_far": year == today.year, **rest, "health": h, "goals": g,
            "saved_at": st.get("saved_at"), "saved_as": st.get("saved_as")}


def as_note(r: dict[str, Any]) -> str:
    """The page in words for Siris, without the health figures."""
    from app.budget import service as budget

    y, parts = r["year"], []
    cash = lambda v: budget._money(v, (r.get("money") or {}).get("currency", "AUD"))  # noqa: E731, SLF001
    if r["so_far"]:
        parts.append(f"So far, to {date.fromisoformat(r['today']):%-d %B %Y}.")
    if g := r["goals"]:
        lines = [f"- {x['title']}: {'done' if x['state'] == 'done' else str(x['percent']) + '%' if x['percent'] is not None else 'not measured'}" for x in g]
        parts.append(f"## Goals\n{sum(x['state'] == 'done' for x in g)} of {len(g)} done.\n" + "\n".join(lines))
    if t := r["training"]:
        best = "\n".join(f"- Best {b['name']}: {b['e1rm']:g} kg (estimated 1RM)" for b in t["best"][:5])
        parts.append(f"## Training\n{t['sessions']} workouts, {t['hours']:g} hours and {t['volume'] / 1000:,.1f} t lifted ({t['previous']['sessions']} workouts in {y - 1})." + (f"\n{best}" if best else ""))
    if w := r["walks"]:
        parts.append(f"## Walks\n{w['walks']} walks, {w['km']:g} km and {w['ascent_m']:,} m climbed. Longest: {w['longest']['name']} ({w['longest']['km']:g} km)."
                     + (f"\nNew places: {', '.join(w['new_places'])}." if w["new_places"] else ""))
    if m := r["money"]:
        lines = [f"Spent {cash(m['spent'])}" + (f" ({cash(m['spent_before'])} in {y - 1}{' by the same day' if r['so_far'] else ''})" if m["spent_before"] else "") + "."]
        if m["net_worth_change"] is not None:
            lines.append(f"Net worth {'up' if m['net_worth_change'] >= 0 else 'down'} {cash(abs(m['net_worth_change']))} to {cash(m['net_worth'])}.")
        lines += [f"- {x['name']}: {cash(x['amount'])}" for x in m["top"]]
        parts.append("## Money\n" + "\n".join(lines))
    if h := r["home"]:
        lines = ([f"Power, gas, water and internet: {cash(h['running'])}."] if h["running"] else []) + ([f"The car: {cash(h['car'])}."] if h["car"] else [])
        if h["car_km"]:
            lines.append(f"{h['car_km']:,} km driven.")
        parts.append("## Home and car\n" + "\n".join(lines))
    if w := r["work"]:
        said = [f"{w['timesheet_hours']:g} h on the timesheet" if w["timesheet_hours"] else "", f"{w['cpd_hours']:g} h of CPD" if w["cpd_hours"] else "",
                f"{w['tasks_done']:,} tasks done" if w["tasks_done"] else ""]
        parts.append("## Work\n" + ", ".join(x for x in said if x) + ".")
    if hb := r["habits"]:
        parts.append("## Habits\n" + "\n".join(f"- {x['name']}: {x['kept']} of {x['of']} days" for x in hb))
    if t := r["trips"]:
        parts.append("## Trips\n" + "\n".join(f"- {x['name']}, {date.fromisoformat(x['start']):%-d %b} to {date.fromisoformat(x['end']):%-d %b}" for x in t))
    return "\n\n".join(parts) or "Nothing recorded this year."


def title(year: int) -> str:
    return f"{year} in Review"


async def save(hub: Hub, year: int, today: date) -> dict[str, Any]:
    r = await build(hub, year, today)
    saved = await sirisai_api.post(hub, "/siris/brain/capture", json={"title": title(year), "text": as_note(r), "tags": ["year-review"]}, timeout=60.0)
    name = (saved or {}).get("title") or title(year)
    _mark(year, saved_at=datetime.now().isoformat(timespec="minutes"), saved_as=name)  # noqa: DTZ005
    return {"saved_as": name, "saved_at": _state()[str(year)]["saved_at"]}


async def push_message(hub: Hub, local: datetime) -> list[dict[str, Any]]:
    """In January, once: last year's is ready, and it's saved to Siris (tried again next time if Siris can't be reached)."""
    today = local.date()
    if today.month != 1 or not ANNOUNCE_DAY <= today.day <= ANNOUNCE_UNTIL or local.hour < ANNOUNCE_HOUR:
        return []
    year = today.year - 1
    st = _state().get(str(year), {})
    if not st.get("final"):
        try:
            await save(hub, year, today)
            _mark(year, final=True)
        except sirisai_api.SirisAIError:
            pass
    if st.get("announced"):
        return []
    _mark(year, announced=local.isoformat(timespec="minutes"))
    return [{"key": f"year-review:{year}", "topic": "brief", "title": f"Your {year} in review", "body": "Training, money, walks and goals on one page.",
             "url": f"/year/review?year={year}", "urgency": "normal"}]
