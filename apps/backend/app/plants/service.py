"""Plants: each one you look after, how often to water it, and a reminder on the day (12.81.0).

- **The cycle** comes from how thirsty the plant is (species.py, SirisAI's reading of its photo, or your pick), whether
  it's inside or outside, and the season (Australian). It changes by itself with the season. Your own number of days
  replaces it.
- **Outside plants the rain reaches:** 5 mm or more since yesterday counts as a watering, and one that's due waits
  while 5 mm is coming in the next two days. On a day of 30° or more an outside plant due tomorrow is due today.
  With no forecast, the days alone decide.
- **Reminders:** one notification a day at the time you choose, naming every plant that's due, with "Watered" and
  "Soil's still damp" (two more days). It comes again the next day if they still need it.

This is each plant on its own. The Garden card (outdoors/garden.py) is the garden as a whole, for irrigation.
Kept in plants.json (SIRISOS_PLANTS_PATH), with the photos beside it in plant-photos/.
"""

from __future__ import annotations

import os
import re
import time
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.hub.service import Hub
from app.outdoors import weather
from app.outdoors.garden import HOT_C
from app.services import json_store

Thirst = Literal["dry", "low", "medium", "high"]
Place = Literal["inside", "outside"]
SEASONS = ("summer", "autumn", "winter", "spring")

# Days between waterings: summer, autumn, winter, spring. Starting points for a plant in a pot, to change as you learn it.
CYCLES: dict[str, dict[str, tuple[int, int, int, int]]] = {
    "dry": {"inside": (14, 21, 30, 21), "outside": (10, 14, 28, 14)},
    "low": {"inside": (12, 16, 24, 16), "outside": (5, 8, 14, 8)},
    "medium": {"inside": (7, 9, 12, 9), "outside": (3, 5, 9, 5)},
    "high": {"inside": (4, 5, 7, 5), "outside": (1, 2, 4, 2)},
}
RAIN_MM = 5.0
STILL_DAMP_DAYS = 2
MOST = 100
MOST_PHOTOS = 60  # of one plant; past that the first stays and the next oldest goes
MAX_PHOTO_BYTES = 8 * 1024 * 1024
KEEP_PHOTO_DAYS = 31  # after its plant is removed, so undoing that within the 30 days of changes brings it back
PHOTO_ID = re.compile(r"[0-9a-f]{12}")
_WEATHER_S = 30 * 60
_wx: tuple[float, dict[str, Any] | None] | None = None


class Photo(BaseModel):
    id: str = Field(max_length=12)
    on: str = Field(max_length=10)


class CheckUp(BaseModel):
    """What SirisAI saw in a photo of it (NEXT_VERSION)."""
    on: str = Field(max_length=10)
    looks: Literal["healthy", "watch", "unwell"] = "watch"
    seen: str = Field(default="", max_length=600)
    problems: list[dict[str, str]] = Field(default_factory=list, max_length=6)  # what, why, do, sure
    water: Literal["less", "same", "more"] = "same"
    every_days: int | None = None  # the cycle it suggests, until you take it or leave it
    again_on: str | None = Field(default=None, max_length=10)


class Plant(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:10], max_length=40)
    name: str = Field(min_length=1, max_length=80)
    species: str = Field(default="", max_length=120)
    place: Place
    thirst: Thirst = "medium"
    every_days: int | None = Field(default=None, ge=1, le=180)  # yours; None follows the recommendation
    rain: bool = True  # outside only: the rain reaches it
    light: str = Field(default="", max_length=120)
    notes: str = Field(default="", max_length=1000)
    last_watered: str | None = Field(default=None, max_length=10)
    snoozed_until: str | None = Field(default=None, max_length=10)
    photo: str | None = Field(default=None, max_length=12)  # the newest
    photos: list[Photo] = Field(default_factory=list)  # all of them, oldest first: how it's grown
    check: CheckUp | None = None
    added_on: str | None = Field(default=None, max_length=10)


class Settings(BaseModel):
    on: bool = True
    at: str = Field(default="08:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")


class Document(BaseModel):
    plants: list[Plant] = Field(default_factory=list)
    settings: Settings = Field(default_factory=Settings)
    rained_on: str | None = None  # the last day the rain watered what's outside


def _path() -> Path:
    return json_store.data_path("SIRISOS_PLANTS_PATH", "plants.json")


def load() -> Document:
    raw = json_store.read(_path(), None)
    return Document.model_validate(raw) if isinstance(raw, dict) else Document()


def save(doc: Document) -> Document:
    json_store.write(_path(), doc.model_dump())
    return doc


def find(doc: Document, plant_id: str) -> Plant:
    for p in doc.plants:
        if p.id == plant_id:
            return p
    raise LookupError(plant_id)


# -- how often -----------------------------------------------------------------------------------------------------

def season(on: date) -> str:
    return SEASONS[(on.month % 12) // 3]


def recommended(thirst: str, place: str, on: date) -> int:
    return CYCLES[thirst][place][SEASONS.index(season(on))]


def every(p: Plant, on: date) -> int:
    return p.every_days or recommended(p.thirst, p.place, on)


def _day(iso: str | None) -> date | None:
    try:
        return date.fromisoformat(iso) if iso else None
    except ValueError:
        return None


def due_on(p: Plant, today: date, rained: date | None = None) -> tuple[date, bool]:
    """The day it next needs water, and whether rain was its last watering. Never watered, as far as SirisOS knows: today."""
    last, by_rain = _day(p.last_watered), False
    if p.place == "outside" and p.rain and rained and (last is None or rained > last) and rained >= (_day(p.added_on) or rained):
        last, by_rain = rained, True
    due = last + timedelta(days=every(p, today)) if last else _day(p.added_on) or today
    damp = _day(p.snoozed_until)
    return (max(due, damp) if damp else due), by_rain


def _weather_facts(wx: dict[str, Any] | None, today: date) -> dict[str, float | None]:
    if not wx:
        return {"fallen": 0.0, "coming": 0.0, "high": None}
    end = (datetime.combine(today, datetime.min.time()) + timedelta(hours=48)).strftime("%Y-%m-%dT%H:%M")
    return {"fallen": float(wx.get("past_rain_mm") or 0),
            "coming": round(sum(h.get("rain_mm") or 0 for h in wx["hours"] if h["time"] < end), 1),
            "high": max((h["temperature_c"] for h in wx["hours"] if h["time"][:10] == today.isoformat() and h.get("temperature_c") is not None), default=None)}


def view(p: Plant, today: date, wx: dict[str, Any] | None, rained_on: str | None) -> dict[str, Any]:
    """A plant with its cycle and state: due (or late), waiting on rain, or how many days to go."""
    facts = _weather_facts(wx, today)
    rained = today if facts["fallen"] >= RAIN_MM else _day(rained_on)
    due, by_rain = due_on(p, today, rained)
    days = (due - today).days
    state, why = ("due" if days <= 0 else "ok"), ""
    outside = p.place == "outside"
    if outside and days == 1 and facts["high"] is not None and facts["high"] >= HOT_C and p.last_watered != today.isoformat() and not by_rain and p.snoozed_until != due.isoformat():
        state, days, due, why = "due", 0, today, f"A day early: it's {round(facts['high'])}° today."
    if state == "due" and outside and p.rain and facts["coming"] >= RAIN_MM:
        state, why = "rain", f"Rain's coming ({facts['coming']:g} mm in the next two days)."
    elif by_rain and state == "ok":
        why = "The rain watered it."
    return {**p.model_dump(), "every": every(p, today), "recommended": recommended(p.thirst, p.place, today),
            "due_on": due.isoformat(), "days": days, "state": state, "why": why}


async def _forecast(hub: Hub, doc: Document) -> dict[str, Any] | None:
    """Only when an outside plant needs it, and at most every half hour."""
    global _wx
    if not any(p.place == "outside" for p in doc.plants):
        return None
    now = time.monotonic()
    if _wx is None or now - _wx[0] > _WEATHER_S:
        _wx = (now, await weather.hourly(hub, days=3, past_days=1))
    return _wx[1]


def forget_weather() -> None:
    global _wx
    _wx = None


async def overview(hub: Hub, today: date) -> dict[str, Any]:
    doc = load()
    wx = await _forecast(hub, doc)
    plants = sorted((view(p, today, wx, doc.rained_on) for p in doc.plants), key=lambda p: (p["days"], p["name"].lower()))
    return {"today": today.isoformat(), "season": season(today), "plants": plants, "due": [p["id"] for p in plants if p["state"] == "due"],
            "settings": doc.settings.model_dump(),
            "cycles": {t: {where: dict(zip(SEASONS, days)) for where, days in places.items()} for t, places in CYCLES.items()}}


# -- watering ------------------------------------------------------------------------------------------------------

def water(ids: list[str], on: date) -> list[Plant]:
    doc = load()
    done = [p for p in doc.plants if p.id in set(ids)]
    if not done:
        raise LookupError(",".join(ids))
    for p in done:
        p.last_watered, p.snoozed_until = max(on.isoformat(), p.last_watered or ""), None
    save(doc)
    return done


def still_damp(ids: list[str], today: date) -> list[Plant]:
    doc = load()
    held = [p for p in doc.plants if p.id in set(ids)]
    if not held:
        raise LookupError(",".join(ids))
    for p in held:
        p.snoozed_until = (today + timedelta(days=STILL_DAMP_DAYS)).isoformat()
    save(doc)
    return held


# -- photos --------------------------------------------------------------------------------------------------------

def _photos() -> str:
    return os.path.normpath(str(_path().parent / "plant-photos"))


def photo_path(photo: str) -> Path:
    if not PHOTO_ID.fullmatch(photo or ""):
        raise LookupError(photo)
    folder = _photos()
    found = os.path.normpath(os.path.join(folder, f"{photo}.jpg"))
    if not found.startswith(folder + os.sep):
        raise LookupError(photo)
    return Path(found)


def check_photo(raw: bytes) -> None:
    if len(raw) > MAX_PHOTO_BYTES:
        raise ValueError("That photo is over 8 MB.")
    if not raw.startswith(b"\xff\xd8\xff"):
        raise ValueError("Send the photo as a JPEG.")


def save_photo(plant_id: str, raw: bytes, on: date | None = None) -> None:
    check_photo(raw)
    doc = load()
    p = find(doc, plant_id)
    photo = uuid.uuid4().hex[:12]
    path = photo_path(photo)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    if p.photo and not p.photos:  # from before they were all kept
        p.photos = [Photo(id=p.photo, on=p.added_on or (on or date.today()).isoformat())]
    p.photos.append(Photo(id=photo, on=(on or date.today()).isoformat()))
    if len(p.photos) > MOST_PHOTOS:
        del p.photos[1]
    p.photo = photo
    save(doc)
    tidy_photos(doc)


def remove_photo(plant_id: str, photo: str) -> None:
    doc = load()
    p = find(doc, plant_id)
    if photo != p.photo and photo not in [x.id for x in p.photos]:
        raise LookupError(photo)
    p.photos = [x for x in p.photos if x.id != photo]
    if p.photo == photo:
        p.photo = p.photos[-1].id if p.photos else None
    save(doc)
    tidy_photos(doc)


def tidy_photos(doc: Document) -> None:
    """Photos no plant has used for a month."""
    folder = Path(_photos())
    using = {f"{i}.jpg" for p in doc.plants for i in (p.photo, *(x.id for x in p.photos)) if i}
    for f in folder.glob("*.jpg") if folder.is_dir() else ():
        if f.name not in using and time.time() - f.stat().st_mtime > KEEP_PHOTO_DAYS * 86400:
            f.unlink(missing_ok=True)


# -- a check-up ----------------------------------------------------------------------------------------------------

def about(p: Plant, today: date) -> dict[str, Any]:
    """What SirisAI is told with the photo. No name of yours beyond the plant's."""
    last = _day(p.last_watered)
    return {"name": p.name, "species": p.species, "place": p.place, "every": every(p, today), "season": season(today),
            "watered_days_ago": (today - last).days if last else None}


def suggested(water: str, now: int) -> int | None:
    """A watering cycle about a third shorter or longer; None to leave it."""
    if water == "more" and now > 1:
        return min(now - 1, round(now * 0.7)) or 1
    return min(180, max(now + 1, round(now * 1.4))) if water == "less" else None


def keep_check(plant_id: str, got: dict[str, Any], today: date) -> CheckUp:
    doc = load()
    p = find(doc, plant_id)
    text = lambda v, n: str(v or "").strip()[:n]  # noqa: E731
    water = got.get("water") if got.get("water") in ("less", "same", "more") else "same"
    again = got.get("look_again_days")
    p.check = CheckUp(
        on=today.isoformat(), looks=got.get("looks") if got.get("looks") in ("healthy", "watch", "unwell") else "watch", seen=text(got.get("seen"), 600),
        problems=[{"what": text(x.get("what"), 120), "why": text(x.get("why"), 400), "do": text(x.get("do"), 400), "sure": text(x.get("sure"), 10)}
                  for x in got.get("problems") or [] if isinstance(x, dict) and x.get("what")][:6],
        water=water, every_days=suggested(water, every(p, today)),
        again_on=(today + timedelta(days=min(again, 60))).isoformat() if isinstance(again, int) and again > 0 and got.get("looks") != "healthy" else None)
    save(doc)
    return p.check


# -- the reminder --------------------------------------------------------------------------------------------------

def names(plants: list[Any], most: int = 4) -> str:
    got = [p["name"] if isinstance(p, dict) else p.name for p in plants]
    if len(got) > most:
        got = [*got[: most - 1], f"{len(got) - most + 1} more"]
    return got[0] if len(got) == 1 else ", ".join(got[:-1]) + " and " + got[-1]


async def push_message(hub: Hub, local_now: datetime) -> list[dict[str, Any]]:
    from app.push import store
    from app.push.notifier import message

    doc = load()
    today = local_now.date()
    key = f"plants:{today.isoformat()}"
    if not doc.plants or local_now.strftime("%H:%M") < doc.settings.at or (key in store.sent() and not any(p.check and p.check.again_on for p in doc.plants)):
        return []
    # Rain is kept even with the reminder off, so the page is right after the rain has gone from the forecast.
    if _weather_facts(await _forecast(hub, doc), today)["fallen"] >= RAIN_MM and doc.rained_on != today.isoformat():
        doc = load()
        doc.rained_on = today.isoformat()
        save(doc)
    if not doc.settings.on:
        return []
    look = [p for p in doc.plants if p.check and p.check.again_on == today.isoformat()]
    look_key = f"plant-check:{today.isoformat()}"
    again = [message(look_key, "home", f"How is {names(look)} going?", "Take another photo and SirisAI will see if it's picked up.", "/plants")] \
        if look and look_key not in store.sent() else []
    if key in store.sent():
        return again
    got = await overview(hub, today)
    # One added today was just in your hands: its first reminder is tomorrow's.
    due = [p for p in got["plants"] if p["state"] == "due" and p["added_on"] != today.isoformat()]
    if not due:
        return again
    late = [p for p in due if p["days"] < 0]
    extra = f" {names(late, 3)} {'was' if len(late) == 1 else 'were'} due before today." if late else ""
    hot = next((p["why"].replace("A day early: ", "").capitalize() for p in due if p["why"].startswith("A day early")), "")
    where = " · ".join(f"{label}: {names(some, 8)}" for label, some in
                       (("Inside", [p for p in due if p["place"] == "inside"]), ("Outside", [p for p in due if p["place"] == "outside"])) if some)
    return again + [message(key, "home", f"Water {names(due)}" if len(due) <= 2 else f"{len(due)} plants to water", f"{where}.{extra}{' ' + hot if hot else ''}"[:300], "/plants",
                    target=f"plants:{','.join(p['id'] for p in due)}",
                    actions=[{"id": "done", "title": "Watered"}, {"id": "snooze", "title": "Soil's still damp"}])]
