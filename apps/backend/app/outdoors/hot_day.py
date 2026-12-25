"""The hot day plan (12.88.0): the evening before a very hot day, one card with what to do about it.

- **The house:** open it up overnight while it's cooler out than in, close the windows and blinds before it passes 24°
  outside, and open up again once it's back under that.
- **The plants** outside that need water tonight or early: every one that isn't happy dry, unless rain's coming.
- **The run or walk:** the coolest two hours between 5am and 9pm. When even those are 28° or more, it says to skip it.

"Very hot" is a forecast of 35° or more until you choose another number. On Home from 3pm the day before until 3pm on the
day, and one notification at 5pm. Kept in hot-day.json (SIRISOS_HOT_DAY_PATH).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from app.hub.service import Hub
from app.outdoors import weather
from app.services import json_store

HOT_C = 35
INSIDE_C = 24
TOO_HOT_TO_RUN_C = 28
SHOW_FROM, PUSH_HOUR = 15, 17
RAIN_MM = 5.0
_wx = weather.Kept(days=3)


def _path():
    return json_store.data_path("SIRISOS_HOT_DAY_PATH", "hot-day.json")


def load() -> dict[str, Any]:
    doc = json_store.read(_path(), {}) or {}
    return {"on": bool(doc.get("on", True)), "hot_c": int(doc.get("hot_c") or HOT_C)}


def save_settings(on: bool | None = None, hot_c: int | None = None) -> None:
    json_store.write(_path(), {**load(), **({"on": on} if on is not None else {}), **({"hot_c": hot_c} if hot_c is not None else {})})


def forget_weather() -> None:
    _wx.forget()


async def _forecast(hub: Hub) -> dict[str, Any] | None:
    return await _wx.get(hub)


def day_for(now: datetime) -> date:
    """The day the card is about: tomorrow from 3pm, today until then."""
    return now.date() + timedelta(days=1) if now.hour >= SHOW_FROM else now.date()


def _clock(hhmm: str) -> str:
    h = int(hhmm[:2])
    return f"{h % 12 or 12}{'am' if h < 12 else 'pm'}"


def plan(hours: list[dict[str, Any]], day: date, hot_c: int, from_hour: int = 0) -> dict[str, Any] | None:
    """None unless it's a very hot day. `from_hour`: on the day itself, no run is suggested for hours that have gone."""
    temps = {int(h["time"][11:13]): float(h["temperature_c"]) for h in hours if h["time"][:10] == day.isoformat() and h.get("temperature_c") is not None}
    if len(temps) < 6 or (high := max(temps.values())) < hot_c:
        return None
    peak = max(temps, key=lambda h: temps[h])
    # From the coolest hour on: it can still be warm out at midnight from the day before.
    coolest = min((h for h in temps if h <= peak), key=lambda h: (temps[h], -h))
    first = next(h for h in sorted(temps) if h >= coolest and temps[h] >= INSIDE_C)
    # Warm from the start of the day: a night that never cools down, so it stays shut.
    night_warm = temps.get(5, temps[min(temps)]) >= INSIDE_C
    after = [h for h in sorted(temps) if h > peak and temps[h] < INSIDE_C]
    next_day = sorted(((h["time"], h["temperature_c"]) for h in hours if h["time"][:10] > day.isoformat() and h.get("temperature_c") is not None))
    late = next((t[11:16] for t, c in next_day if c < INSIDE_C), None) if not after else None
    pairs = [(temps[h] + temps[h + 1], h) for h in range(max(5, from_hour), 20) if h in temps and h + 1 in temps]
    run = None
    if pairs:
        _, at = min(pairs)
        low, warmest = sorted((temps[at], temps[at + 1]))
        skip = low >= TOO_HOT_TO_RUN_C
        run = {"start": f"{at:02d}:00", "end": f"{at + 2:02d}:00", "temp_c": round(low if skip else warmest), "skip": skip}
    return {"date": day.isoformat(), "high_c": round(high), "peak": f"{peak:02d}:00", "low_c": round(min(temps.values())),
            "close_by": None if night_warm else f"{first:02d}:00", "open_from": f"{after[0]:02d}:00" if after else None,
            "open_next_day": late, "run": run}


def thirsty(hours: list[dict[str, Any]], now: datetime, day: date) -> list[str]:
    """The outside plants to water before the heat."""
    from app.plants import service as plants

    end = (day + timedelta(days=1)).isoformat()
    if sum(h.get("rain_mm") or 0 for h in hours if h["time"] < end) >= RAIN_MM:
        return []
    given = {now.date().isoformat()} if day > now.date() and now.hour >= SHOW_FROM else set()
    return sorted(p.name for p in plants.load().plants if p.place == "outside" and p.thirst != "dry" and p.last_watered != day.isoformat()
                  and not (p.last_watered in given and p.thirst == "low"))


def words(p: dict[str, Any], names: list[str]) -> list[str]:
    from app.plants.service import names as listed

    out = []
    if p["close_by"]:
        out.append(f"Close the windows and blinds by {_clock(p['close_by'])}.")
    else:
        out.append("Keep the windows and blinds closed: it stays warm out all night.")
    if names:
        out.append(f"Extra water for {listed([{'name': n} for n in names])}.")
    if p["run"]:
        out.append(f"Too hot to run all day: at its coolest it's {p['run']['temp_c']}°." if p["run"]["skip"]
                   else f"Coolest for a run: {_clock(p['run']['start'])} to {_clock(p['run']['end'])}, up to {p['run']['temp_c']}°.")
    return out


async def view(hub: Hub, now: datetime) -> dict[str, Any]:
    s = load()
    out: dict[str, Any] = {"settings": s, "plan": None}
    day = day_for(now)
    if not s["on"]:
        return out
    wx = await _forecast(hub)
    if wx is None:
        return {**out, "unavailable": True}
    found = plan(wx["hours"], day, s["hot_c"], 0 if day > now.date() else now.hour)
    if found:
        names = thirsty(wx["hours"], now, day)
        out["plan"] = {**found, "tomorrow": day > now.date(), "plants": names, "text": words(found, names)}
    return out


async def push_message(hub: Hub, local_now: datetime) -> list[dict[str, Any]]:
    from app.push import store
    from app.push.notifier import message

    key = f"hot-day:{(local_now.date() + timedelta(days=1)).isoformat()}"
    if not PUSH_HOUR <= local_now.hour < 21 or not load()["on"] or key in store.sent():
        return []
    p = (await view(hub, local_now))["plan"]
    return [message(key, "brief", f"{p['high_c']}° tomorrow", " ".join(p["text"])[:300], "/")] if p else []
