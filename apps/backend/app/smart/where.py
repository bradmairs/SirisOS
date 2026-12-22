"""Home by where you are (12.12).

SirisAI reads your Home Assistant person's zone and your phone's activity (GET /siris/hub/v1/whereabouts). SirisOS
turns that into a place Home can lead with:

- **gym** (a zone with gym or fitness in its name): SirisGym first.
- **work** (a zone named work, office, or one you name in SIRISOS_WORK_ZONES): Work first.
- **driving** (the phone says Automotive): a simple driving view: where you're going next, fuel, when to be home.
- **home**: what's for when you're home.
- **out**: anywhere else, or not_home.

Zones are matched by name, ignoring case; SIRISOS_GYM_ZONES and SIRISOS_WORK_ZONES (comma-separated) add your own.
12.31: so do the zones you tick in Home → Times of day → Gym and work (SirisAI 4.45 lists Home Assistant's zones), kept
in where-zones.json. Brad's gym and work zones didn't match the name rules, so Home never knew he was there.
"""

from __future__ import annotations

import os
import re
from datetime import datetime, timedelta
from typing import Any

GYM = re.compile(r"gym|fitness|anytime|crossfit", re.I)
WORK = re.compile(r"\bwork\b|office|gvw|goulburn|cmp\b", re.I)


def _named(env: str) -> list[str]:
    return [z.strip().lower() for z in os.getenv(env, "").split(",") if z.strip()]


def _path():
    from app.services import json_store

    return json_store.data_path("SIRISOS_WHERE_ZONES_PATH", "where-zones.json")


def chosen() -> dict[str, list[str]]:
    """12.31: the Home Assistant zones you picked as the gym and as work."""
    from app.services import json_store

    raw = json_store.read(_path(), {})
    raw = raw if isinstance(raw, dict) else {}
    return {k: [str(z) for z in raw.get(k) or [] if str(z).strip()] for k in ("gym", "work")}


def person() -> str:
    """12.55: the Home Assistant person that's you, picked in Times of day ("" for the first one)."""
    from app.services import json_store

    raw = json_store.read(_path(), {})
    value = raw.get("person") if isinstance(raw, dict) else None
    return value if isinstance(value, str) else ""


def choose(gym: list[str], work: list[str], who: str | None = None) -> dict[str, list[str]]:
    from app.services import json_store

    clean = lambda zs: sorted({z.strip() for z in zs if z and z.strip()})  # noqa: E731
    value = {"gym": clean(gym), "work": [z for z in clean(work) if z not in clean(gym)]}
    json_store.write(_path(), {**value, "person": person() if who is None else who})
    return value


def place(where: dict[str, Any] | None) -> str | None:
    """gym, work, driving, home, out, or None when it isn't known."""
    if not where or where.get("guest_mode") or not where.get("available", True):
        return None
    if where.get("driving"):
        return "driving"
    zone = (where.get("zone") or "").strip()
    if not zone:
        return None
    low = zone.lower()
    if low == "home":
        return "home"
    picked = chosen()
    if low in [z.lower() for z in picked["gym"]]:
        return "gym"
    if low in [z.lower() for z in picked["work"]]:
        return "work"
    if low in _named("SIRISOS_GYM_ZONES") or GYM.search(zone):
        return "gym"
    if low in _named("SIRISOS_WORK_ZONES") or WORK.search(zone):
        return "work"
    return "out"


# Which Home cards lead in each place (the rest keep their order after them).
LEAD: dict[str, list[str]] = {
    "gym": ["here", "body-rings", "readiness", "habits"],
    "work": ["here", "coming-up", "tasks", "timeline", "plan"],
    "driving": ["here", "fuel", "coming-up"],
    "home": [],
    "out": [],
}


def workout_done(now: datetime) -> bool:
    """NEXT_VERSION: today's workout is finished, in My SETSTRA or here, so Home stops saying it's ready. One that started
    before midnight counts for a few hours after it ended."""
    from app.gym import service, store

    for s in store.load().sessions:
        if not s.ended_at:
            continue  # still going
        if service.day_of(s.started_at) == now.date().isoformat():
            return True
        try:
            ended = store.parse_when(s.ended_at)
        except ValueError:  # an old one with an end that isn't a time
            continue
        if ended.tzinfo is None:
            ended = ended.replace(tzinfo=now.tzinfo)
        if timedelta(0) <= now - ended < timedelta(hours=3):
            return True
    return False
