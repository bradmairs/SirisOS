"""The weekly review (3.5): on Sunday, how the week went and what's coming.

- **The week in numbers** (Monday to today): tasks done, notes learned or
  updated in Siris, CPD hours dated this week, runs and exercise (from
  SirisAI's health data), meetings, and evenings wrapped up.
- **Going quiet**: Siris projects nobody has touched in three weeks.
- **Next week's crunch points**: busy days (4+ meetings, or meetings that
  overlap), tasks and project deadlines due.
- **Goals** (8.9): the year's goals that are behind where they should be by now, and the ones done.
- **Overdue**: tasks past their due date, to move or drop.
- **What matters next week**: one note, saved to Siris (tagged
  `weekly-review`) and shown on the This week screen.

A notification on SIRISOS_REVIEW_WEEKDAY (6 = Sunday) from
SIRISOS_REVIEW_HOUR (16) offers it, once, unless it's done.
"""

from __future__ import annotations

import os
from datetime import date, datetime, timedelta
from typing import Any

from app import quiet
from app.brief.service import zone
from app.calendar import service as calendar
from app.career import store as career_store
from app.hub import sirisai_api
from app.hub.service import Hub
from app.services import json_store
from app.tasks import service as tasks
from app.tasks import store as task_store
from app.wrapup import service as wrapup


def _path():
    return json_store.data_path("SIRISOS_REVIEW_PATH", "review.json")


def week_of(day: date) -> tuple[date, date]:
    """Monday and Sunday of the week `day` is in."""
    monday = day - timedelta(days=day.weekday())
    return monday, monday + timedelta(days=6)


def saved(monday: date) -> dict[str, Any] | None:
    return json_store.read(_path(), {}).get(monday.isoformat())


def latest_focus(on: date) -> dict[str, Any] | None:
    """The 'what matters' note for the week `on` is in (written the Sunday before), or None."""
    monday, _ = week_of(on)
    entry = saved(monday - timedelta(days=7))
    return {"week_of": monday.isoformat(), "text": entry["focus"]} if entry and entry.get("focus") else None


def _int(env: str, default: int, lo: int, hi: int) -> int:
    try:
        return max(lo, min(hi, int(os.getenv(env, str(default)))))
    except ValueError:
        return default


def _timed(events: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    return [e for e in events or [] if not e.get("all_day") and "T" in str(e.get("start") or "")]


def _busy_days(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_day: dict[str, list[dict[str, Any]]] = {}
    for e in events:
        by_day.setdefault(str(e["start"])[:10], []).append(e)
    out = []
    for day, items in sorted(by_day.items()):
        spans = []
        for e in items:
            try:
                spans.append((datetime.fromisoformat(str(e["start"])), datetime.fromisoformat(str(e.get("end") or e["start"])), e.get("title")))
            except ValueError:
                continue
        spans.sort()
        clashes = [f"{a[2]} and {b[2]}" for i, a in enumerate(spans) for b in spans[i + 1:] if b[0] < a[1]]
        if len(items) >= 4 or clashes:
            out.append({"date": day, "meetings": len(items), "clashes": clashes[:3]})
    return out


async def overview(hub: Hub, today: date | None = None) -> dict[str, Any]:
    today = today or tasks.today()
    monday, sunday = week_of(today)
    next_monday = monday + timedelta(days=7)

    done = [t for t in task_store.load().tasks if t.done_at and monday <= datetime.fromisoformat(t.done_at).astimezone(zone()).date() <= today]
    insights = await sirisai_api.get(hub, "/siris/brain/insights", params={"days": 14}) or {}
    summary = insights.get("summary") or {}
    health = await sirisai_api.get(hub, "/siris/hub/v1/health/days", params={"days": 14}) or {}
    days = [d for d in health.get("days") or [] if monday.isoformat() <= d.get("date", "") <= today.isoformat()]
    ran = round(sum(d["metrics"].get("running_km", 0) for d in days), 1)
    runs = sum(1 for d in days if d["metrics"].get("running_km", 0) > 0)
    exercise = round(sum(d["metrics"].get("exercise_minutes", 0) for d in days))
    cpd = round(sum(r.hours for r in career_store.load().cpd.records if r.date and monday.isoformat() <= r.date <= today.isoformat()), 1)
    this_week = await calendar.events(hub, monday, today + timedelta(days=1))
    wrapped = sum(1 for i in range((today - monday).days + 1) if wrapup.saved(monday + timedelta(days=i)))

    ahead = await calendar.events(hub, next_monday, next_monday + timedelta(days=7))
    listing = await tasks.collect(hub, today, include_work=True)  # the Sunday review plans the work week too
    due_next = [t for g in ("week", "later") for t in listing["groups"][g] if t.get("due") and next_monday.isoformat() <= t["due"] < (next_monday + timedelta(days=7)).isoformat()]
    deadlines = [d for d in insights.get("deadlines") or [] if 0 <= (d.get("days_left") or 99) <= (next_monday - today).days + 6]

    return {
        "week_of": monday.isoformat(),
        "today": today.isoformat(),
        "numbers": {
            "tasks_done": len(done),
            "notes": summary.get("this_week"),
            "notes_before": summary.get("previous_week"),
            "cpd_hours": cpd,
            "runs": runs if health.get("days") is not None else None,
            "run_km": ran if health.get("days") is not None else None,
            "exercise_minutes": exercise if health.get("days") is not None else None,
            "meetings": len(_timed(this_week["events"])) if this_week["events"] is not None else None,
            "wrapped_up": wrapped,
        },
        "done": [t.title for t in done][:12],
        "quiet": (insights.get("stale_projects") or [])[:6],
        "next_week": {
            "busy_days": _busy_days(_timed(ahead["events"])),
            "meetings": len(_timed(ahead["events"])) if ahead["events"] is not None else None,
            "tasks": due_next[:10],
            "deadlines": deadlines[:6],
        },
        "chartership": _chartership(),
        "gym": await _gym_with_good(hub, monday, today),
        "goals": await _goals(hub, today),
        "overdue": [{"id": t.get("id"), "title": t.get("title") or t.get("text"), "due": t.get("due")} for t in listing["groups"].get("overdue", [])][:10],
        "sleep": await _sleep_week(hub),
        "mind": _mind_week(health.get("days") or [], monday, today),
        "spending": _spending(today),
        "saved": saved(monday),
    }


def _spending(today: date) -> dict[str, Any] | None:
    """9.9: the budget lines over plan this month, from imported bank transactions (None until there are any)."""
    try:
        from app.budget import actuals

        m = actuals.month(today.strftime("%Y-%m"))
    except Exception:  # noqa: BLE001
        quiet.note()
        return None
    if not m["has_data"]:
        return None
    return {"month": m["month"], "spent": m["spent"], "currency": m["currency"], "unsorted": m["unsorted_count"],
            "over": [{"name": r["name"], "spent": r["spent"], "plan": r["plan"]} for r in m["over"]][:8], "lines": actuals.review_line(today)}


def _mind_week(days: list[dict[str, Any]], monday: date, today: date) -> dict[str, Any] | None:
    """Mood and mindful minutes from Apple Health, and habits (9.4)."""
    from app.mind import service as mind

    try:
        return mind.week(days, monday, today)
    except Exception:  # noqa: BLE001 - the review stands without it
        quiet.note()
        return None


async def _sleep_week(hub: Hub) -> dict[str, Any] | None:
    """The week's sleep report from SirisAI 4.03 (6.4); None without one."""
    from app.health import service as health

    try:
        return (await health.overview(hub)).get("sleep_week")
    except Exception:  # noqa: BLE001 - the review stands without it
        quiet.note()
        return None


async def _gym_with_good(hub: Hub, monday: date, today: date) -> dict[str, Any] | None:
    """The gym's week, with what makes a good session (9.6): the two clearest findings."""
    week = _gym_week(monday, today)
    if not week:
        return week
    try:
        from app.gym import api as gym_api, good, store as gym_store

        week["good"] = [f["text"] for f in good.findings(gym_store.load(), await gym_api.year_of_health(hub), today)["findings"][:2]]
    except Exception:  # noqa: BLE001 - the review never fails for this
        quiet.note()
        week["good"] = []
    return week


def _gym_week(monday: date, today: date) -> dict[str, Any] | None:
    """SirisGym's week (6.9): workouts, sets, volume, records, and the muscles under their target."""
    from app.gym import coach, service as gym, store as gym_store

    try:
        doc = gym_store.load()
    except Exception:  # noqa: BLE001
        quiet.note()
        return None
    end = (monday + timedelta(days=6)).isoformat()
    week = [s for s in gym_store.counted(doc) if monday.isoformat() <= gym.day_of(s.started_at) <= end]
    if not week and not doc.sessions:
        return None
    book = gym.RecordBook(doc)
    records = [r["text"] for s in week for r in book.new(s)]
    return {"sessions": len(week), "sets": sum(gym.summary(doc, s)["sets"] for s in week),
            "volume": round(sum(gym.summary(doc, s)["volume"] for s in week)), "records": records[:6],
            "under": [m["muscle"] for m in coach.muscles(doc, today) if m["status"] == "under"][:5] if week else [],
            "deload": coach.deload(doc, today)["suggest"]}


async def _goals(hub: Hub, today: date) -> dict[str, Any] | None:
    """The year's goals (8.9): which are behind the pace for this time of year, and which are done."""
    try:
        from app.goals import service as goals

        g = await goals.overview(hub, today.year, today)
    except Exception:  # noqa: BLE001 - one section never stops the review
        quiet.note()
        return None
    if not g["goals"]:
        return None
    pick = lambda state: [{"title": x["title"], "percent": x["percent"]} for x in g["goals"] if x["state"] == state]  # noqa: E731
    return {"through_year": g["through_year"], "behind": pick("behind")[:6], "on_track": len(pick("on_track")), "done": pick("done")[:6],
            "total": len(g["goals"])}


def _chartership() -> dict[str, Any] | None:
    """The three weakest competency elements and what to do next (6.3); None before any are set up."""
    from app.career import application

    doc = career_store.load()
    if not doc.elements:
        return None
    strengths = application.element_strength(doc)
    counts = {k: sum(e["strength"] == k for e in strengths) for k in ("solid", "thin", "none")}
    return {"counts": counts, "next": [{"id": e["id"], "title": e["title"], "strength": e["strength"], "next": e["next"]}
                                       for e in strengths if e["strength"] != "solid"][:3]}


async def save(hub: Hub, today: date, focus: str) -> dict[str, Any]:
    monday, _ = week_of(today)
    text = focus.strip()
    saved_as = None
    if text:
        week = monday.isocalendar().week
        try:
            r = await sirisai_api.post(hub, "/siris/brain/capture", json={
                "title": f"Week {week} review ({monday.year})", "text": f"What matters next week:\n\n{text}", "tags": ["weekly-review"]})
            saved_as = (r or {}).get("title")
        except sirisai_api.SirisAIError:
            saved_as = None
    state = json_store.read(_path(), {})
    state[monday.isoformat()] = {"focus": text, "saved_as": saved_as, "at": datetime.now(zone()).isoformat(timespec="minutes")}
    json_store.write(_path(), dict(sorted(state.items())[-26:]))
    from app.trends import log

    log.mark("review", today)
    return state[monday.isoformat()]


def push_message(now: datetime) -> list[dict[str, Any]]:
    local = now.astimezone(zone())
    if local.weekday() != _int("SIRISOS_REVIEW_WEEKDAY", 6, 0, 6) or local.hour < _int("SIRISOS_REVIEW_HOUR", 16, 0, 23):
        return []
    if saved(week_of(local.date())[0]):
        return []
    numbers = week_numbers(local.date())
    overdue = 0
    try:
        overdue = sum(1 for t in task_store.load().tasks if not t.done_at and t.due and t.due < local.date().isoformat())
    except Exception:  # noqa: BLE001
        quiet.note()
        pass
    body = (f"{numbers}. " if numbers else "") + (f"{overdue} overdue task{'s' * (overdue != 1)} to sort. " if overdue else "") \
        + _over_budget(local.date()) + "Five minutes: how the week went, your goals, and what matters next week."
    return [{"key": f"review:{local.date().isoformat()}", "topic": "brief", "title": "Your weekly review",
             "body": body, "url": "/review", "urgency": "normal"}]


def _over_budget(today: date) -> str:
    s = _spending(today)
    n = len(s["over"]) if s else 0
    return f"{n} budget line{'s' * (n != 1)} over this month. " if n else ""


def week_numbers(today: date) -> str:
    """The week in a line for the notification (7.5), from what SirisOS keeps itself (no waiting on SirisAI):
    tasks done, workouts, focus time at work, CPD hours."""
    monday, _ = week_of(today)
    parts = []
    try:
        done = sum(1 for t in task_store.load().tasks if t.done_at and monday <= datetime.fromisoformat(t.done_at).astimezone(zone()).date() <= today)
        if done:
            parts.append(f"{done} task{'s' * (done != 1)} done")
    except Exception:  # noqa: BLE001
        quiet.note()
        pass
    gym = _gym_week(monday, today)
    if gym and gym["sessions"]:
        parts.append(f"{gym['sessions']} workout{'s' * (gym['sessions'] != 1)}" + (f" ({len(gym['records'])} record{'s' * (len(gym['records']) != 1)})" if gym["records"] else ""))
    try:
        from app.work import service as work

        focus = sum(d["focus_min"] for d in work.week(today)["days"])
        if focus >= 30:
            parts.append(f"{focus / 60:.1f} h focused at work")
    except Exception:  # noqa: BLE001
        quiet.note()
        pass
    cpd = round(sum(r.hours for r in career_store.load().cpd.records if r.date and monday.isoformat() <= r.date <= today.isoformat()), 1)
    if cpd:
        parts.append(f"{cpd:g} h CPD")
    if not parts:
        return ""
    return (", ".join(parts[:-1]) + " and " + parts[-1] if len(parts) > 1 else parts[0]).capitalize()
