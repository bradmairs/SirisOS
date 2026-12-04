"""Home by where you are (12.12).

SirisAI reads your Home Assistant person's zone and your phone's activity (GET /siris/hub/v1/whereabouts). SirisOS
turns that into a place Home can lead with:

- **gym** (a zone with gym or fitness in its name): SirisGym first.
- **work** (a zone named work, office, or one you name in SIRISOS_WORK_ZONES): Work first.
- **driving** (the phone says Automotive): a simple driving view: where you're going next, fuel, when to be home.
- **home**: what's for when you're home.
- **out**: anywhere else, or not_home.

Zones are matched by name, ignoring case; SIRISOS_GYM_ZONES and SIRISOS_WORK_ZONES (comma-separated) add your own.
"""

from __future__ import annotations

import os
import re
from typing import Any

GYM = re.compile(r"gym|fitness|anytime|crossfit", re.I)
WORK = re.compile(r"\bwork\b|office|gvw|goulburn|cmp\b", re.I)


def _named(env: str) -> list[str]:
    return [z.strip().lower() for z in os.getenv(env, "").split(",") if z.strip()]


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
