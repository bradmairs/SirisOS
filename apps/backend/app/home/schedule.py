"""When each part of the day starts, and what Home shows in it (4.8, 4.9).

Weekdays and weekends have their own times. A weekday runs morning, work,
evening, wind down, night; a weekend runs morning, weekend (its daytime),
evening, wind down, night. Each part starts at its time and lasts until the
next one; night runs past midnight to the morning. Per part of the day: the
order of Home's sections ("Now", "Today", "Home"), the widgets it hides
(ids as Home names them; "app:*" is every app's widget), and the phone tab
bar's last two buttons ("auto" lets SirisOS pick: the brief in the morning,
wrap up from wind down, Smart home when you're home, Career at work, Tasks
when you're out). Saved on the server, so every device follows the same day.
"""

from __future__ import annotations

import re
from datetime import datetime

from pydantic import BaseModel, Field, field_validator, model_validator

from app import quiet
from app.services import json_store

PHASES = ("morning", "work", "weekend", "evening", "winddown", "night")
SECTIONS = ("Now", "Today", "Home")
_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def _minutes(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


class DayTimes(BaseModel):
    """Start times, HH:MM, in the order the day runs."""
    morning: str
    day: str        # work on a weekday, the weekend's daytime on Saturday and Sunday
    evening: str
    winddown: str = "20:00"   # a schedule saved before wind down (4.8) gets the default
    night: str

    @field_validator("morning", "day", "evening", "winddown", "night")
    @classmethod
    def _hhmm(cls, v: str) -> str:
        if not _TIME.match(v):
            raise ValueError("times are HH:MM, 24-hour")
        return v

    @model_validator(mode="after")
    def _in_order(self) -> "DayTimes":
        times = [_minutes(t) for t in (self.morning, self.day, self.evening, self.winddown, self.night)]
        if times != sorted(set(times)) or len(set(times)) != 5:
            raise ValueError("each part of the day starts after the one before it")
        return self


def _default_sections() -> dict[str, list[str]]:
    return {
        "morning": ["Now", "Today", "Home"],
        "work": ["Today", "Now", "Home"],
        "weekend": ["Home", "Today", "Now"],
        "evening": ["Today", "Home", "Now"],
        "winddown": ["Today", "Home", "Now"],
        "night": ["Today", "Home", "Now"],
    }


EVERYTHING = ["clock", "weather", "server", "app-health", "timeline", "tasks", "coming-up", "career", "fitness", "body-rings", "readiness", "training", "app:*", "activity",
              "parcels", "protocols", "cameras", "car", "upkeep", "energy", "brain", "resurface", "capture"]


def _default_hidden() -> dict[str, list[str]]:
    """What each part of the day leaves out. Server, app health and power also only show when
    something needs you, and the car in the evening only when it needs charging (Home decides)."""
    keep = lambda *ids: [w for w in EVERYTHING if w not in ids]  # noqa: E731
    return {
        "morning": keep("clock", "weather", "timeline", "tasks", "coming-up", "body-rings", "readiness", "training", "parcels", "protocols", "server", "app-health", "energy", "resurface"),
        "work": keep("clock", "weather", "timeline", "tasks", "coming-up", "career", "app:*", "brain", "protocols", "server", "app-health"),
        "weekend": keep("clock", "weather", "timeline", "tasks", "coming-up", "body-rings", "readiness", "training", "fitness", "parcels", "car", "protocols", "cameras",
                        "energy", "server", "app-health", "resurface", "upkeep"),
        "evening": keep("clock", "weather", "timeline", "tasks", "coming-up", "body-rings", "training", "fitness", "parcels", "car", "protocols", "cameras",
                        "energy", "server", "app-health", "upkeep"),
        "winddown": keep("brain", "resurface", "capture"),
        "night": keep("clock"),
    }


# Screens the tab bar's last two buttons can be (4.95), or "auto".
DOCK_CHOICES = ("auto", "/work", "/links", "/career", "/house", "/tasks", "/wrapup", "/brief", "/projects", "/engineering",
                "/review", "/year", "/status", "/fitness", "/health")


class DockSlots(BaseModel):
    fourth: str = "auto"
    fifth: str = "auto"

    @field_validator("fourth", "fifth")
    @classmethod
    def _choice(cls, v: str) -> str:
        if v == "/training":  # 8.5: Training is now Fitness
            v = "/fitness"
        if v not in DOCK_CHOICES:
            raise ValueError(f"the tab bar can show {', '.join(DOCK_CHOICES)}")
        return v


def _default_dock() -> dict[str, DockSlots]:
    return {p: DockSlots() for p in PHASES}


class Schedule(BaseModel):
    weekday: DayTimes = Field(default_factory=lambda: DayTimes(morning="05:00", day="08:00", evening="16:30", night="23:00"))
    weekend: DayTimes = Field(default_factory=lambda: DayTimes(morning="05:00", day="10:00", evening="17:00", night="23:00"))
    sections: dict[str, list[str]] = Field(default_factory=_default_sections)
    hidden: dict[str, list[str]] = Field(default_factory=_default_hidden)
    dock: dict[str, DockSlots] = Field(default_factory=_default_dock)
    # Minutes before an event with a place to suggest leaving (the morning card), without traffic.
    leave_minutes: int = Field(default=30, ge=0, le=180)
    # 7.2: work starts at 8:00 (Brad's hours, 8 to 4:30). A schedule still on the old 8:30 default is moved once.
    work_8am: bool = True
    # 9.8: Home's readiness, strain and battery rings, added once to a saved schedule's hidden lists the way the defaults have them.
    body_rings: bool = True

    @field_validator("dock")
    @classmethod
    def _dock(cls, v: dict[str, DockSlots]) -> dict[str, DockSlots]:
        out = _default_dock()
        for phase, slots in v.items():
            if phase not in PHASES:
                raise ValueError(f"unknown part of the day {phase!r}")
            out[phase] = slots
        return out

    @field_validator("hidden")
    @classmethod
    def _hidden(cls, v: dict[str, list[str]]) -> dict[str, list[str]]:
        out = _default_hidden()
        for phase, ids in v.items():
            if phase not in PHASES:
                raise ValueError(f"unknown part of the day {phase!r}")
            out[phase] = list(dict.fromkeys(i.strip()[:80] for i in ids if i.strip()))[:200]
        return out

    @field_validator("sections")
    @classmethod
    def _orders(cls, v: dict[str, list[str]]) -> dict[str, list[str]]:
        out = _default_sections()
        for phase, order in v.items():
            if phase not in PHASES:
                raise ValueError(f"unknown part of the day {phase!r}")
            if sorted(order) != sorted(SECTIONS):
                raise ValueError(f"{phase} must order exactly {', '.join(SECTIONS)}")
            out[phase] = list(order)
        return out


def _path():
    return json_store.data_path("SIRISOS_HOME_SCHEDULE_PATH", "home-schedule.json")


def load() -> Schedule:
    raw = json_store.read(_path(), {})
    try:
        plan = Schedule.model_validate({"work_8am": False, "body_rings": False, **raw} if isinstance(raw, dict) and raw else {})
    except ValueError:
        return Schedule()   # a broken file never breaks Home
    if not plan.work_8am:
        if plan.weekday.day == "08:30" and plan.weekday.evening == "16:30" and _minutes(plan.weekday.morning) < _minutes("08:00"):
            plan.weekday = plan.weekday.model_copy(update={"day": "08:00"})
        plan.work_8am = True
        save(plan)
    if not plan.body_rings:
        defaults = _default_hidden()
        for p, ids in defaults.items():
            if "body-rings" in ids and "body-rings" not in plan.hidden.get(p, []):
                plan.hidden[p] = [*plan.hidden.get(p, []), "body-rings"]
        plan.body_rings = True
        save(plan)
    return plan


def save(schedule: Schedule) -> Schedule:
    json_store.write(_path(), schedule.model_dump())
    return schedule


def _work_hours(weekday: int) -> tuple[str, str] | str | None:
    """12.18: Work's hours for this weekday when you've set them: (start, end), "off", or None (not set)."""
    try:
        from app.work import service as work

        own = work.settings().get("hours_by_day")
    except Exception:  # noqa: BLE001
        quiet.note()
        return None
    if not (isinstance(own, list) and len(own) == 7):
        return None
    d = own[weekday]
    return (d["start"], d["end"]) if isinstance(d, dict) and d.get("start") and d.get("end") else "off"


def phase(at: datetime, schedule: Schedule | None = None) -> str:
    own = _work_hours(at.weekday()) if schedule is None else None
    s = schedule or load()
    weekend = at.weekday() >= 5 if own is None else own == "off"
    t = s.weekend if weekend else s.weekday
    if isinstance(own, tuple):  # 12.18: the day's own working hours (Work → Hours) set when work starts and ends
        t = t.model_copy(update={"day": own[0], "evening": own[1]})
    now = at.hour * 60 + at.minute
    if now < _minutes(t.morning) or now >= _minutes(t.night):
        return "night"
    if now < _minutes(t.day):
        return "morning"
    if now < _minutes(t.evening):
        return "weekend" if weekend else "work"
    if now < _minutes(t.winddown):
        return "evening"
    return "winddown"
