"""Today as a timeline, and hours against your contract (12.37).

- **The timeline** (item 3): the day's tracked blocks (start to end, by project), what's running now, the gaps in
  the working day with nothing logged ("10:40–11:15"), and the calendar's meetings alongside, each loggable in one
  tap. Notes without times are listed apart.
- **Hours and flexi** (item 5): hours today and this week against the hours you're contracted for (each day's
  working hours less lunch), and a running flexi/TOIL balance: an opening balance on a start date, plus what you
  logged less what was expected, each working day since, up to yesterday.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from app.work import service, timesheet, tracker

GAP_MIN = 10  # shorter gaps aren't worth pointing out


def _m(hhmm: str) -> int:
    return int(hhmm[:2]) * 60 + int(hhmm[3:])


def _t(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def expected(day: date) -> float:
    """The hours you're contracted for on a day: its working hours less lunch, or 0 for a day off."""
    h = service.day_hours(day.weekday())
    if not h:
        return 0.0
    lunch = int(service.settings().get("lunch_min") or 0)
    return round(max(0.0, (_m(h[1]) - _m(h[0]) - lunch) / 60), 2)


def _logged(entries: list[dict[str, Any]]) -> dict[str, float]:
    out: dict[str, float] = {}
    for e in entries:
        out[e["date"]] = round(out.get(e["date"], 0) + float(e.get("hours") or 0), 2)
    return out


def timeline(day: date, now: datetime, events: list[dict[str, Any]] | None) -> dict[str, Any]:
    entries = [e for e in timesheet.load() if e.get("date") == day.isoformat()]
    timed = sorted((e for e in entries if e.get("start") and e.get("end")), key=lambda e: e["start"])
    blocks = [{"id": e["id"], "what": e["what"], "code": e.get("code") or "", "project": e.get("project") or "",
               "start": e["start"], "end": e["end"], "hours": e["hours"]} for e in timed]
    r = tracker.running()
    if r:
        started = datetime.fromisoformat(r["started"])
        if started.date() == day:
            blocks.append({"id": None, "what": r["what"], "code": r.get("code") or "", "project": r.get("project") or "",
                           "start": started.strftime("%H:%M"), "end": now.strftime("%H:%M"), "running": True,
                           "hours": round(max(0, (now - started).total_seconds()) / 3600, 2)})
    hours_ = service.day_hours(day.weekday())
    gaps: list[dict[str, str]] = []
    if hours_:
        begin, finish = _m(hours_[0]), _m(hours_[1])
        if day == now.date():
            finish = min(finish, now.hour * 60 + now.minute)
        elif day > now.date():
            finish = begin
        cursor = begin
        for b in sorted(blocks, key=lambda b: b["start"]):
            s, e = _m(b["start"]), _m(b["end"])
            if s - cursor >= GAP_MIN and s > cursor and cursor < finish:
                gaps.append({"start": _t(cursor), "end": _t(min(s, finish))})
            cursor = max(cursor, e)
        if finish - cursor >= GAP_MIN:
            gaps.append({"start": _t(cursor), "end": _t(finish)})
        gaps = [g for g in gaps if _m(g["end"]) - _m(g["start"]) >= GAP_MIN]
    names = {e["what"].lower() for e in entries}
    meetings = []
    for ev in events or []:
        start, end = str(ev.get("start") or ""), str(ev.get("end") or "")
        if ev.get("all_day") or "T" not in start or start[:10] != day.isoformat():
            continue
        title = str(ev.get("title") or "Meeting")[:200]
        meetings.append({"title": title, "start": start[11:16], "end": end[11:16] if "T" in end and end[:10] == start[:10] else "",
                         "logged": title.lower() in names})
    meetings.sort(key=lambda m: m["start"])
    untimed = [{"id": e["id"], "what": e["what"], "code": e.get("code") or "", "hours": e["hours"]} for e in entries
               if not (e.get("start") and e.get("end"))]
    return {"date": day.isoformat(), "hours": {"start": hours_[0], "end": hours_[1]} if hours_ else None,
            "blocks": blocks, "gaps": gaps, "meetings": meetings, "untimed": untimed}


def flexi_from() -> date | None:
    """Where the balance counts from: the date set in Work's settings, else the first day the tracker was used."""
    s = service.settings().get("flexi_from")
    if isinstance(s, str) and s:
        try:
            return date.fromisoformat(s)
        except ValueError:
            pass
    tracked = [e["date"] for e in timesheet.load() if e.get("from") == "tracker"]
    return date.fromisoformat(min(tracked)) if tracked else None


def balance(day: date, now: datetime) -> dict[str, Any]:
    """Hours today and this week against the contract, and the flexi balance up to yesterday (and with today so far)."""
    logged = _logged(timesheet.load())
    running_h = 0.0
    r = tracker.running()
    if r and datetime.fromisoformat(r["started"]).date() == day:
        running_h = round(max(0, (now - datetime.fromisoformat(r["started"])).total_seconds()) / 3600, 2)
    today_h = round(logged.get(day.isoformat(), 0) + running_h, 2)
    monday = day - timedelta(days=day.weekday())
    week_days = [monday + timedelta(days=i) for i in range(7)]
    week_h = round(sum(logged.get(d.isoformat(), 0) for d in week_days) + running_h, 2)
    week_expected = round(sum(expected(d) for d in week_days), 2)
    week_so_far = round(sum(expected(d) for d in week_days if d < day), 2)
    since = flexi_from()
    opening = float(service.settings().get("flexi_opening") or 0)
    flexi = None
    if since is not None:
        total = opening
        d = since
        while d < day and (day - d).days <= 400:
            total += logged.get(d.isoformat(), 0) - expected(d)
            d += timedelta(days=1)
        flexi = {"since": since.isoformat(), "opening": opening, "hours": round(total, 2),
                 "with_today": round(total + today_h - expected(day), 2)}
    return {"hours_today": {"hours": today_h, "expected": expected(day)},
            "week": {"hours": week_h, "expected": week_expected, "expected_so_far": round(week_so_far + expected(day), 2),
                     "days": [{"date": d.isoformat(), "weekday": d.strftime("%a"), "hours": round(logged.get(d.isoformat(), 0) + (running_h if d == day else 0), 2),
                               "expected": expected(d)} for d in week_days]},
            "flexi": flexi}
