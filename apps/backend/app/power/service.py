"""Power use (5.4): what the house is drawing now, room by room, and how
many kWh a day, for the house view and Your year.

SirisAI 3.11's /siris/hub/v1/energy/usage lists every Home Assistant power
sensor (watts now) and energy meter (a kWh total that only goes up). Each
sensor goes in a room in the house the way devices do: by its name, or
where you put it (the house's placements, by entity id).

A day's kWh, sampled every 10 minutes, comes from the best source there is:
1. the house's own meter (SIRISAI_ENERGY_METER_ENTITY_ID): today's last
   reading less today's first;
2. otherwise the house's power (SIRISAI_ENERGY_GRID_ENTITY_ID) times the
   time between samples;
3. otherwise each measured device once, added up (NEXT_VERSION). That's part
   of the house, not the house, and is said so. A plug with several meters
   (today's, this month's, total) counts once, by its fullest. A device with
   no meter, or a meter that isn't moving, counts by its power.
A meter that goes backwards (replaced or reset) starts the day again from
its new reading rather than counting negative energy.

**By device** (6.2): each device's kWh for the day (the house's own meter
and sensor, solar and export aside), so the day's biggest users can be listed. **Always on**: between 1am and 5am, the lowest the house
drew (its power, or the sensors added up) and each sensor still drawing
over ALWAYS_ON_WATTS (15 W), so what's never off shows, with its cost over
a year.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import time
from datetime import date
from typing import Any

from app.hub import sirisai_api
from app.hub.service import Hub
from app.services import json_store

logger = logging.getLogger(__name__)
SAMPLE_SECONDS = 600
MAX_GAP_SECONDS = 1800  # longer than this between samples: don't guess the power in between
KEEP_DAYS = 800
ALWAYS_ON_WATTS = 15.0
NIGHT_HOURS = range(1, 5)
RULE = 2  # how a day is worked out; load() works older days out again (NEXT_VERSION)
WORTH_KWH = 1.0  # less than this in a week or a month says nothing about the house
HOUSE = ("house meter", "house power")

_NOT_USE = re.compile(r"solar|export|production|feed.?in|generation|\breturn", re.I)
# SmartThings' extra energy sensors: not totals of what was used, though Home Assistant calls them so.
_NOT_A_TOTAL = re.compile(r"\b(?:energy (?:saved|difference)|power energy|delta energy)$", re.I)
_MEASURE = re.compile(r"(?:\s+(?:today|this month|this year|total|lifetime|current)(?:['\u2019]s)?)?"
                      r"(?:\s+(?:energy|power|electricity))?(?:\s+(?:consumption|consumed|usage|energy|power|wattage|watts))$", re.I)


def _path():
    return json_store.data_path("SIRISOS_POWER_PATH", "power.json")


def load() -> dict[str, Any]:
    doc = json_store.read(_path(), {})
    doc = doc if isinstance(doc, dict) else {}
    doc.setdefault("days", {})
    if doc.get("rule") != RULE:
        for day in doc["days"].values():
            _again(day)
        doc["rule"] = RULE
    return doc


def save(doc: dict[str, Any]) -> None:
    days = doc["days"]
    if len(days) > KEEP_DAYS:
        doc["days"] = dict(sorted(days.items())[-KEEP_DAYS:])
    json_store.write(_path(), doc)


async def usage(hub: Hub) -> dict[str, Any] | None:
    return await sirisai_api.get(hub, "/siris/hub/v1/energy/usage")


def _meter_kwh(day: dict[str, Any], readings: dict[str, float]) -> float:
    """Update the day's first/last readings per meter and return the day's total."""
    first = day.setdefault("first", {})
    last = day.setdefault("last", {})
    used = day.setdefault("used", {})
    for eid, kwh in readings.items():
        if eid not in first:
            first[eid] = kwh
        elif kwh < last.get(eid, kwh):  # reset or replaced: carry on from here
            used[eid] = used.get(eid, 0.0) + (last[eid] - first[eid])
            first[eid] = kwh
        last[eid] = kwh
    return sum(used.get(e, 0.0) + last[e] - first[e] for e in last)


def device_name(sensor: str) -> str:
    """The device a sensor is on: "Heater Today's consumption" and "Heater Power" are both the Heater."""
    return _MEASURE.sub("", sensor.strip()).strip() or sensor.strip()


def _once_each(day: dict[str, Any]) -> None:
    """The day's `devices` and `names`: each device once, from every sensor it has.

    All of a plug's meters count the same power, so the fullest is right (one that started again at midnight may have
    missed a little). Its power, added up over time, stands in when there's no meter or the meter hasn't moved."""
    sensors, track, power = day.get("sensors") or {}, day.get("meter_devices") or {}, day.get("power_kwh") or {}
    first, last, used = track.get("first") or {}, track.get("last") or {}, track.get("used") or {}
    by: dict[str, dict[str, dict[str, float]]] = {}
    seen: dict[tuple[str, str, str], str] = {}
    names = day["names"] = {}
    for kind, values in (("meters", {e: used.get(e, 0.0) + last[e] - first.get(e, last[e]) for e in last}), ("power", power)):
        for eid in sorted(values):
            sensor = sensors.get(eid) or eid
            if _NOT_USE.search(f"{sensor} {eid}") or (kind == "meters" and _NOT_A_TOTAL.search(sensor)):
                continue
            names[eid] = device_name(sensor)
            key = names[eid].lower()
            if seen.setdefault((kind, key, sensor.lower()), eid) != eid:
                key = eid  # two devices with the same name in full
            by.setdefault(key, {"meters": {}, "power": {}})[kind][eid] = values[eid]
    devices = day["devices"] = {}
    for d in by.values():
        meter, watts = max(d["meters"].values(), default=0.0), max(d["power"].values(), default=0.0)
        devices[min(d["meters"] or d["power"])] = round(meter if meter > 0.001 else watts, 3)


def _again(day: dict[str, Any]) -> None:
    """A day saved before NEXT_VERSION, worked out the new way: every meter was added up, so a plug with three counted three
    times, and one meter was enough for every power sensor to be left out."""
    if "sensors" in day or not isinstance(day.get("devices"), dict) or not day.get("method"):
        return
    meters = set((day.get("meter_devices") or {}).get("last") or {})
    day["sensors"] = dict(day.get("names") or {})
    day["power_kwh"] = {e: k for e, k in day["devices"].items() if e not in meters}
    if day["method"] == "power":
        # The house's own sensor, unless the figure was the sensors added up.
        watts = sum((day.get("device_watts") or {}).values())
        day["method"] = "devices" if abs(float(day.get("watts") or 0) - watts) < 0.5 else "house power"
    elif day["method"] == "meters":
        day["method"] = "devices"
        for k in ("first", "last", "used"):
            day.pop(k, None)  # every meter's; the house's own starts clean
    _once_each(day)
    if day["method"] == "devices":
        day["kwh"] = round(sum(day["devices"].values()), 3)


def _by_device(day: dict[str, Any], u: dict[str, Any], now: float, hour: int | None) -> None:
    sensors = day.setdefault("sensors", {})
    house = {u.get("house_meter"), u.get("house_power")}
    meters = {m["entity_id"]: float(m["kwh"]) for m in u.get("meters") or [] if m.get("entity_id") and m["entity_id"] not in house}
    watts = {p["entity_id"]: float(p.get("watts") or 0) for p in u.get("power") or [] if p.get("entity_id")
             and p["entity_id"] not in house and not _NOT_USE.search(f"{p.get('name')} {p['entity_id']}")}
    for m in [*(u.get("meters") or []), *(u.get("power") or [])]:
        if m.get("entity_id") in meters or m.get("entity_id") in watts:
            sensors[m["entity_id"]] = m.get("name") or m["entity_id"]
    _meter_kwh(day.setdefault("meter_devices", {}), meters)
    prev_at, prev = day.get("device_at"), day.get("device_watts") or {}
    power = day.setdefault("power_kwh", {})
    for eid, w in watts.items():
        power.setdefault(eid, 0.0)
        if prev_at is not None and 0 < now - prev_at <= MAX_GAP_SECONDS and eid in prev:
            power[eid] = round(power[eid] + (prev[eid] + w) / 2 * (now - prev_at) / 3_600_000, 6)
    day["device_at"], day["device_watts"] = now, watts
    _once_each(day)
    if hour is not None and hour in NIGHT_HOURS:
        total = u.get("house_watts")
        if total is None and watts:
            total = sum(watts.values())
        if total is not None:
            day["night_min"] = round(min(float(day.get("night_min", total)), float(total)), 1)
        night = day.setdefault("night_devices", {})
        for eid, w in watts.items():
            night[eid] = round(min(float(night.get(eid, w)), w), 1)


def record(doc: dict[str, Any], u: dict[str, Any], today: date, now: float, hour: int | None = None) -> dict[str, Any]:
    """Fold one sample into the day's figure. Pure apart from `doc`, for testing.
    `hour` is the local hour, for the overnight always-on figures."""
    day = doc["days"].setdefault(today.isoformat(), {})
    if u.get("rate"):
        doc["rate"] = float(u["rate"])
    meters = {m["entity_id"]: float(m["kwh"]) for m in u.get("meters") or [] if m.get("entity_id")}
    house, watts = u.get("house_meter"), u.get("house_watts")
    _by_device(day, u, now, hour)
    if house and house in meters:
        day["method"] = "house meter"
        day["kwh"] = round(_meter_kwh(day, {house: meters[house]}), 3)
    elif day.get("method") == "house meter":
        pass  # it isn't answering just now: its next reading catches up
    elif watts is not None:
        if day.get("method") != "house power":
            day["kwh"] = 0.0
        last = day.get("at")
        if day.get("watts") is not None and last is not None and 0 < now - last <= MAX_GAP_SECONDS:
            day["kwh"] = round(float(day.get("kwh") or 0) + (float(day["watts"]) + watts) / 2 * (now - last) / 3_600_000, 3)
        day["method"], day["watts"], day["at"] = "house power", watts, now
    elif day.get("method") != "house power":
        day["method"] = "devices"
        day["kwh"] = round(sum(day["devices"].values()), 3)
    return day


def whole_house(day: dict[str, Any]) -> bool:
    """The day's kWh is the whole house's, not the measured devices' added up."""
    return day.get("method") in HOUSE


def covers(days: dict[str, dict[str, Any]], today: date) -> dict[str, Any]:
    """What the figures are of (NEXT_VERSION): the whole house, or how many devices, from the last day measured."""
    for iso in (today.isoformat(), date.fromordinal(today.toordinal() - 1).isoformat()):
        if (d := days.get(iso) or {}).get("kwh") is not None:
            return {"whole_house": whole_house(d), "devices": len(d.get("devices") or {})}
    return {"whole_house": False, "devices": 0}


def top_devices(day: dict[str, Any], n: int = 8) -> list[dict[str, Any]]:
    """The day's biggest users, with their share of what's counted."""
    devices = {e: k for e, k in (day.get("devices") or {}).items() if k > 0}
    total = float(day.get("kwh") or 0) or sum(devices.values())
    names = day.get("names") or {}
    return [{"entity_id": e, "name": names.get(e, e), "kwh": round(k, 2), "share": round(k / total * 100) if total else None}
            for e, k in sorted(devices.items(), key=lambda x: -x[1])[:n]]


def always_on(days: dict[str, dict[str, Any]], today: date, tariff: float | None = None) -> dict[str, Any] | None:
    """The overnight floor, from the last night measured (today's, else yesterday's)."""
    for iso in (today.isoformat(), date.fromordinal(today.toordinal() - 1).isoformat()):
        d = days.get(iso) or {}
        if d.get("night_min") is None:
            continue
        watts = float(d["night_min"])
        kwh_year = round(watts * 24 * 365 / 1000)
        names = d.get("names") or {}
        devices = sorted(({"entity_id": e, "name": names.get(e, e), "watts": w} for e, w in (d.get("night_devices") or {}).items()
                          if w >= ALWAYS_ON_WATTS), key=lambda x: -x["watts"])
        return {"date": iso, "watts": watts, "kwh_year": kwh_year, "cost_year": round(kwh_year * tariff) if tariff else None, "devices": devices[:8]}
    return None


def tariff(doc: dict[str, Any] | None = None) -> float | None:
    """$ per kWh: SIRISOS_POWER_TARIFF, else the electricity price in SirisAI's settings."""
    try:
        own = float(os.getenv("SIRISOS_POWER_TARIFF", "") or 0)
    except ValueError:
        own = 0.0
    return own or (load() if doc is None else doc).get("rate") or None


def by_month() -> dict[str, float]:
    """kWh a month; a month with next to nothing measured is left out (NEXT_VERSION)."""
    out: dict[str, float] = {}
    for iso, d in load()["days"].items():
        if d.get("kwh") is not None:
            out[iso[:7]] = out.get(iso[:7], 0.0) + float(d["kwh"])
    return {m: round(v, 1) for m, v in out.items() if v >= WORTH_KWH}


def today_kwh(today: date) -> float | None:
    d = load()["days"].get(today.isoformat())
    return float(d["kwh"]) if d and d.get("kwh") is not None else None


def enabled() -> bool:
    return os.getenv("SIRISOS_POWER_LOG", "1") not in ("0", "false", "no")


async def loop(get_hub) -> None:
    from app.tasks import service as tasks

    while True:
        try:
            from app import jobs

            with jobs.track("power"):  # 12.7
                jobs.check_on("power")
                u = await usage(get_hub())
                if u and u.get("configured") and (u.get("meters") or u.get("power") or u.get("house_watts") is not None):
                    doc = load()
                    from datetime import datetime

                    from app.brief.service import zone

                    record(doc, u, tasks.today(), time.time(), datetime.now(zone()).hour)
                    save(doc)
                    from app.maintenance import service as maintenance

                    maintenance.sample_usage(u, time.time())  # jobs that come due by use (6.2)
                    from app.standby import service as standby

                    await standby.run(get_hub(), datetime.now(zone()))  # plugs off overnight and when away (6.4)
        except Exception as exc:  # noqa: BLE001 - keep sampling
            logger.info("Power sample failed: %s", exc)
        await asyncio.sleep(SAMPLE_SECONDS)


