"""Plan a walk (12.8): for each good window the weekend planner finds (dry, mild, daylight, free in the calendar), a
walk that fits it from SirisTrails: a track or peak on your wishlist when there's time to drive there and back,
else one of the routes you walk again and again.

- **How long a walk takes**: Naismith's rule, about 4 km an hour plus an hour for every 600 m of climb (a route you've
  walked before uses your own median time).
- **The drive**: straight-line distance from home × DETOUR at DRIVE_KMH; nothing over MAX_DRIVE_MIN each way is
  suggested for a day out.
- **The weather there**: Open-Meteo's forecast at the walk itself for the window's hours (the window comes from
  home's forecast), so "Cathedral Range: 16–19°, 10% rain" is about Cathedral Range.
"""

from __future__ import annotations

import logging
import statistics
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

logger = logging.getLogger(__name__)

DETOUR = 1.35
DRIVE_KMH = 75.0
MAX_DRIVE_MIN = 150
FORECAST = "https://api.open-meteo.com/v1/forecast"


def _km(a: list[float], b: list[float]) -> float:
    from app.trails.insights import _km as km

    return km(a, b)


def walk_hours(km: float | None, ascent_m: float | None) -> float:
    return round((km or 5) / 4 + (ascent_m or 0) / 600, 1)


def drive_minutes(home: list[float], there: list[float]) -> int:
    d = _km(home, there)
    return 0 if d < 3 else int(round(d * DETOUR / DRIVE_KMH * 60 / 5) * 5)


def ideas(now: datetime | None = None) -> list[dict[str, Any]]:
    """Everything that could fill a window: open wishlist items, and the routes you repeat."""
    from app.trails import explore, insights, service

    walks = service.load()["walks"]
    if not walks:
        return []
    now = now or datetime.now(timezone.utc)
    home = insights.home(walks, now.isoformat())
    if not home:
        return []
    out = []
    for w in explore.load_wishes():
        if w.get("done") or not w.get("center"):
            continue
        drive = drive_minutes(home, w["center"])
        if drive > MAX_DRIVE_MIN:
            continue
        km = w.get("km")
        hours = walk_hours(km, w.get("ascent_m")) if km else (3.0 if w["kind"] in ("peak", "park") else 2.0)
        out.append({"source": "wishlist", "id": w["id"], "name": w["name"], "kind": w["kind"], "km": km, "ascent_m": w.get("ascent_m"),
                    "walk_hours": hours, "drive_min": drive, "center": w["center"], "where": w.get("where")})
    for g in insights.repeats_cached(walks, service._stamp())[:6]:
        members = [x for x in walks if x["id"] in {t["id"] for t in g["times"]}]
        if not members:
            continue
        start = members[0]["start_point"]
        drive = drive_minutes(home, start)
        if drive > MAX_DRIVE_MIN:
            continue
        mins = [t["minutes"] for t in g["times"] if t.get("minutes")]
        out.append({"source": "favourite", "id": g["id"], "name": g["name"], "kind": "walk", "km": g["km"],
                    "ascent_m": round(statistics.median([m.get("ascent_m") or 0 for m in members])),
                    "walk_hours": round(statistics.median(mins) / 60, 1) if mins else walk_hours(g["km"], None), "drive_min": drive,
                    "center": start, "times": g["count"], "walk": g["latest"]})
    return out


def pick(window_hours: float, items: list[dict[str, Any]], recover: bool, used: set[str]) -> dict[str, Any] | None:
    """The best walk for a window: a wishlist one that fits (with the drive both ways), else a favourite that fits.
    Recovering: the shortest that fits. Each walk is suggested once a weekend."""
    fits = [i for i in items if i["id"] not in used and i["walk_hours"] + 2 * i["drive_min"] / 60 <= window_hours + 0.25]
    if not fits:
        return None
    if recover:
        return min(fits, key=lambda i: i["walk_hours"])
    wishes = [i for i in fits if i["source"] == "wishlist"]
    if wishes:  # the biggest day out that fits
        return max(wishes, key=lambda i: (i["walk_hours"], -i["drive_min"]))
    return max(fits, key=lambda i: (i.get("times") or 0, i["walk_hours"]))


def weather_there(item: dict[str, Any], day: str, start: str, end: str) -> dict[str, Any] | None:
    """Open-Meteo's forecast at the walk for the window's hours (local time there)."""
    lat, lon = (round(v, 2) for v in item["center"])
    try:
        with httpx.Client(timeout=15) as client:
            r = client.get(FORECAST, params={"latitude": lat, "longitude": lon, "start_date": day, "end_date": day, "timezone": "auto",
                                             "hourly": "temperature_2m,precipitation_probability,precipitation,wind_speed_10m,weather_code"})
            r.raise_for_status()
            h = r.json().get("hourly") or {}
    except (httpx.HTTPError, ValueError) as exc:
        logger.info("Forecast at %s failed: %s", item["name"], exc)
        return None
    idx = [i for i, t in enumerate(h.get("time") or []) if start <= t[11:16] < end]
    if not idx:
        return None
    col = lambda k: [h[k][i] for i in idx if h.get(k) and h[k][i] is not None]  # noqa: E731
    temps, rain, wind, codes = col("temperature_2m"), col("precipitation_probability"), col("wind_speed_10m"), col("weather_code")
    from app.trails.weather import SKY

    wet = [int(c) for c in codes if int(c) >= 51]
    code = max(wet) if wet else (max(set(int(c) for c in codes), key=[int(c) for c in codes].count) if codes else None)
    sky, icon = SKY.get(code, ("", "")) if code is not None else ("", "")
    return {"low_c": round(min(temps)) if temps else None, "high_c": round(max(temps)) if temps else None,
            "rain_chance": max(rain) if rain else None, "wind_kmh": round(max(wind)) if wind else None, "sky": sky, "icon": icon,
            "ok": bool(temps) and (max(rain) if rain else 0) < 40 and (max(wind) if wind else 0) < 40}


def fill(windows: list[dict[str, Any]], recover: bool, now: datetime | None = None, look_there: bool = True) -> None:
    """Give each window (weekend.windows' dicts, best first) a walk: w["walk"]."""
    try:
        items = ideas(now)
    except Exception as exc:  # noqa: BLE001 - the plan still shows its windows
        logger.info("Walk ideas failed: %s", exc)
        return
    used: set[str] = set()
    for w in windows:
        span = w.get("span_hours") or w["hours"]
        choice = pick(span, items, recover, used)
        if not choice:
            continue
        used.add(choice["id"])
        out = {k: v for k, v in choice.items() if k != "center"}
        if look_there and choice["drive_min"] >= 20:
            out["weather_there"] = weather_there(choice, w["date"], w["start"], _until(w, span))
        w["walk"] = out


def _until(w: dict[str, Any], span: float) -> str:
    end = datetime.fromisoformat(f"{w['date']}T{w['start']}") + timedelta(hours=span)
    return end.strftime("%H:%M")
