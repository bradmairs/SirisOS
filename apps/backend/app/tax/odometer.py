"""Work trips by their odometer, a reading at each end (12.41.0).

The car logbook (car.py) takes a trip whole: its start and end readings together. On a work day Brad reads the odometer
as he leaves and again when he's home, hours apart, so a trip can now be started with the morning reading and finished
with the evening one.

SirisOS asks for each, on Home and as a notification to the iPhone, on the days he drives to work. By default:

- Wednesday: the start reading from 6 am, the end reading from 8 pm.
- Thursday: the start reading from 8 am, the end reading from 7 pm.

The start is asked for from its time until the day ends, unless the trip's started, one's already logged that day, or
he's said he isn't driving. The end is asked for from its time once a trip's started; one left open from an earlier day
is asked for at once. Each notification is sent once.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

from app.tax import car

DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
DEFAULT_DAYS: list[dict[str, Any]] = [{"day": 2, "start": "06:00", "end": "20:00"}, {"day": 3, "start": "08:00", "end": "19:00"}]
_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def _doc() -> dict[str, Any]:
    doc = car.load()
    doc.setdefault("open_trip", None)                      # {"date", "start_km", "destination", "purpose", "started"}
    doc.setdefault("trip_days", [dict(d) for d in DEFAULT_DAYS])
    doc.setdefault("not_driving", [])                      # days he said he isn't driving: "2026-12-23"
    return doc


def days() -> list[dict[str, Any]]:
    return [{**d, "name": DAYS[d["day"]]} for d in sorted(_doc()["trip_days"], key=lambda d: d["day"])]


def set_days(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The work-trip days and the times to ask: [{"day": 0-6 (Monday 0), "start": "HH:MM", "end": "HH:MM"}]."""
    clean: dict[int, dict[str, Any]] = {}
    for raw in items[:7]:
        try:
            day = int(raw["day"])
        except (KeyError, TypeError, ValueError):
            raise ValueError("Each day needs `day`, 0 (Monday) to 6 (Sunday).") from None
        start, end = str(raw.get("start") or ""), str(raw.get("end") or "")
        if not 0 <= day <= 6 or not _TIME.match(start) or not _TIME.match(end):
            raise ValueError("Each day needs `day` 0 to 6, and `start` and `end` times like 06:00.")
        if end <= start:
            raise ValueError(f"{DAYS[day]}: the end reading's time has to be after the start's.")
        clean[day] = {"day": day, "start": start, "end": end}
    doc = _doc()
    doc["trip_days"] = [clean[d] for d in sorted(clean)]
    car._save(doc)
    return days()


def _logged(doc: dict[str, Any], day: str) -> bool:
    return any(t.get("date") == day for t in doc["trips"])


def start(body: dict[str, Any], today: date) -> dict[str, Any]:
    """The odometer as the trip starts: `km`, and `date` (today if left out), `destination`, `purpose`."""
    doc = _doc()
    km = car._km(body.get("km"), "start")
    day = car._day(body.get("date") or today.isoformat())
    doc["open_trip"] = {"date": day, "start_km": km,
                        "destination": str(body.get("destination") or doc["defaults"]["destination"]).strip()[:200],
                        "purpose": str(body.get("purpose") or doc["defaults"]["purpose"]).strip()[:200],
                        "started": datetime.now().isoformat(timespec="seconds")}  # noqa: DTZ005
    doc["not_driving"] = [d for d in doc["not_driving"] if d != day]
    car._save(doc)
    return doc["open_trip"]


def change_start(body: dict[str, Any]) -> dict[str, Any]:
    """12.42.0: fix the trip started: its `km`, `date`, `destination` or `purpose`."""
    doc = _doc()
    open_trip = doc["open_trip"]
    if not open_trip:
        raise ValueError("No trip has been started.")
    if "km" in body:
        open_trip["start_km"] = car._km(body.get("km"), "start")
    if "date" in body:
        open_trip["date"] = car._day(body.get("date"))
    for key in ("destination", "purpose"):
        if key in body:
            open_trip[key] = str(body.get(key) or "").strip()[:200]
    car._save(doc)
    return open_trip


def finish(body: dict[str, Any]) -> dict[str, Any]:
    """The odometer at the trip's end: `km`. The trip goes into the logbook, its km the difference."""
    doc = _doc()
    open_trip = doc["open_trip"]
    if not open_trip:
        raise ValueError("No trip has been started: add the start reading first.")
    trip = car.add_trip({"date": open_trip["date"], "start_km": open_trip["start_km"], "end_km": body.get("km"),
                         "destination": open_trip.get("destination"), "purpose": open_trip.get("purpose")})
    doc = _doc()  # add_trip saved the logbook
    doc["open_trip"] = None
    car._save(doc)
    return trip


def cancel() -> None:
    """Drop the trip that's been started (a reading typed by mistake)."""
    doc = _doc()
    doc["open_trip"] = None
    car._save(doc)


def not_driving(day: str) -> None:
    """No trip today: stop asking for the start reading."""
    doc = _doc()
    day = car._day(day)
    doc["not_driving"] = sorted({*doc["not_driving"], day})[-60:]
    car._save(doc)


def _at(hhmm: str) -> tuple[int, int]:
    h, m = hhmm.split(":")
    return int(h), int(m)


def ask(now: datetime) -> dict[str, Any] | None:
    """What to ask for now, `now` in local time: {"kind": "start" | "end", "date", "time", ...} or None."""
    doc = _doc()
    today = now.date()
    plan = next((d for d in doc["trip_days"] if d["day"] == today.weekday()), None)
    clock = (now.hour, now.minute)
    open_trip = doc["open_trip"]
    if open_trip:
        if open_trip["date"] < today.isoformat() or (plan and clock >= _at(plan["end"])):
            return {"kind": "end", "date": open_trip["date"], "start_km": open_trip["start_km"],
                    "destination": open_trip.get("destination") or "", "time": plan["end"] if plan and open_trip["date"] == today.isoformat() else None}
        return None
    if not plan or clock < _at(plan["start"]):
        return None
    day = today.isoformat()
    if _logged(doc, day) or day in doc["not_driving"]:
        return None
    return {"kind": "start", "date": day, "time": plan["start"], "last_km": _last_km(doc),
            "destination": doc["defaults"]["destination"]}


def _last_km(doc: dict[str, Any]) -> float | None:
    readings = car._readings(doc)
    return readings[-1][1] if readings else None


def state(now: datetime) -> dict[str, Any]:
    doc = _doc()
    return {"ask": ask(now), "open": doc["open_trip"], "days": days(), "today": now.date().isoformat()}


# NEXT_VERSION: typed in the notification itself.
KM: dict[str, Any] = {"id": "km", "title": "Type the reading", "input": {"placeholder": "Odometer, in km", "button": "Save"}}


def push_message(now: datetime) -> list[dict[str, Any]]:
    """One notification for each reading asked for, `now` in local time."""
    a = ask(now)
    if not a:
        return []
    if a["kind"] == "start":
        return [{"key": f"odometer:start:{a['date']}", "topic": "brief", "title": "Odometer: start of your work trip",
                 "body": "Add the km reading before you head off.", "url": "/", "urgency": "normal", "target": f"odometer:start:{a['date']}",
                 "actions": [KM, {"id": "not", "title": "Not driving"}]}]
    return [{"key": f"odometer:end:{a['date']}", "topic": "brief", "title": "Odometer: end of your work trip",
             "body": f"Add the km reading now you're back. It started at {a['start_km']:,.0f} km.", "url": "/", "urgency": "normal",
             "target": f"odometer:end:{a['date']}", "actions": [KM]}]
