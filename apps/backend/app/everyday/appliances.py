"""The washing's done (12.18): appliances finishing, with what matters right then.

SirisAI's home watch (GET /siris/hub/v1/home/watch) gives each appliance's power sensor (a smart plug, named for it)
and, from SirisAI 4.41, its own state sensor (e.g. sensor.washer_run_state). SirisOS reads them every few minutes:

- **Power**: running once it draws 10 W or more; finished once it's been running 10 minutes or more and then stays
  under 5 W for two readings in a row.
- **A state sensor**: finished when it goes from running (wash, rinse, spin, dry...) to end, finished, complete, off
  or idle after 10 minutes or more.

Then one notification, with context:
- **The washer**: rain likely today (50% or more, or 2 mm) says use the dryer or hang it under cover; a dry day says
  it's a good day to hang it out; after 6pm, hang it inside.
- **The dryer**: take it out before it creases. **The dishwasher**: ready to unpack.
- **Nobody home**: it waits until someone is (like bin night), and says when it finished.

Washer, washing, laundry, dryer and dishwasher are found by name. Kept in appliances.json.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any

from app.hub import sirisai_api
from app.services import json_store

EVERY_MIN = 3
RUN_W = 10.0
IDLE_W = 5.0
MIN_RUN_MIN = 10
LOW_READINGS = 2
SAME_CYCLE_MIN = 20     # a power and a state sensor for one appliance finishing this close together: one notification
RAIN_CHANCE = 50
RAIN_MM = 2.0
RUNNING = re.compile(r"run|wash|rins|spin|dry|drying|cool|heat|soak|main|pre|clean|cycle|active|on\b", re.I)
FINISHED = re.compile(r"end|finish|complete|done", re.I)
IDLE = re.compile(r"^(off|idle|standby|ready|stop|stopped|power ?off|none|pause|paused)$", re.I)


def kind_of(name: str) -> str | None:
    low = name.lower()
    if "dishwasher" in low:
        return "dishwasher"
    if "dryer" in low:
        return "dryer"
    if any(w in low for w in ("washer", "washing", "laundry")):
        return "washer"
    return None


def _path():
    return json_store.data_path("SIRISOS_APPLIANCES_PATH", "appliances.json")


def _load() -> dict[str, Any]:
    doc = json_store.read(_path(), {}) or {}
    doc.setdefault("sensors", {})   # entity_id -> {since, low, last_state}
    doc.setdefault("finished", {})  # kind -> ISO time of the last finish
    return doc


def _iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).isoformat(timespec="seconds")


def _parse(text: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(str(text)) if text else None
    except ValueError:
        return None


def step(sensors: list[dict[str, Any]], now: datetime, doc: dict[str, Any]) -> list[dict[str, Any]]:
    """Feed one round of readings; returns the appliances that just finished ({kind, name, ran_min})."""
    done: list[dict[str, Any]] = []
    for s in sensors:
        name = f"{s.get('name') or ''} {s.get('entity_id') or ''}"
        kind = kind_of(name)
        if kind is None or s.get("kind") not in ("power", "appliance"):
            continue
        st = doc["sensors"].setdefault(s["entity_id"], {})
        since = _parse(st.get("since"))
        state = str(s.get("state") or "")
        if s["kind"] == "power":
            try:
                watts = float(state) * (1000 if str(s.get("unit") or "") == "kW" else 1)
            except ValueError:
                continue
            if watts >= RUN_W:
                st["since"] = st.get("since") or _iso(now)
                st["low"] = 0
            elif since and watts < IDLE_W:
                st["low"] = int(st.get("low") or 0) + 1
                if st["low"] >= LOW_READINGS:
                    ran = (now - since).total_seconds() / 60
                    st.pop("since", None)
                    st["low"] = 0
                    if ran >= MIN_RUN_MIN:
                        done.append({"kind": kind, "name": s.get("name") or kind, "ran_min": round(ran)})
        else:
            if state.lower() in ("unavailable", "unknown", ""):
                continue
            if FINISHED.search(state) or IDLE.match(state.strip()):
                if since:
                    ran = (now - since).total_seconds() / 60
                    st.pop("since", None)
                    if ran >= MIN_RUN_MIN:
                        done.append({"kind": kind, "name": s.get("name") or kind, "ran_min": round(ran)})
            elif RUNNING.search(state):
                st["since"] = st.get("since") or _iso(now)
        st["last_state"] = state
    out = []
    for d in done:
        last = _parse(doc["finished"].get(d["kind"]))
        if last and now - last < timedelta(minutes=SAME_CYCLE_MIN):
            continue
        doc["finished"][d["kind"]] = _iso(now)
        out.append(d)
    return out


def advice(kind: str, local: datetime, today: dict[str, Any] | None) -> str:
    if kind == "dishwasher":
        return "Ready to unpack."
    if kind == "dryer":
        return "Out now and it won't crease."
    rain = None
    if today:
        chance, mm = today.get("rain_chance_percent"), today.get("precipitation_mm")
        rain = (chance is not None and chance >= RAIN_CHANCE) or (mm is not None and mm >= RAIN_MM)
    if local.hour >= 18:
        return "Hang it inside tonight, or the dryer."
    if rain:
        bits = [f"{round(today['rain_chance_percent'])}%" if today.get("rain_chance_percent") is not None else None,
                f"{today['precipitation_mm']:g} mm" if today.get("precipitation_mm") else None]
        why = ", ".join(b for b in bits if b)
        return f"Rain's likely today{f' ({why})' if why else ''}: the dryer, or hang it under cover."
    if rain is False:
        high = today.get("high_c") if today else None
        return f"Dry today{f' (top of {round(high)}°)' if high is not None else ''}: a good day to hang it out."
    return "Hang it out while it's fresh."


TITLES = {"washer": "The washing's done", "dryer": "The dryer's done", "dishwasher": "The dishwasher's done"}


async def push_messages(hub: Any, local: datetime) -> list[dict[str, Any]]:
    doc = _load()
    now = local.astimezone(timezone.utc)
    last = _parse(doc.get("last"))
    if last and now - last < timedelta(minutes=EVERY_MIN):
        return []
    doc["last"] = _iso(now)
    try:
        body = await sirisai_api.get(hub, "/siris/hub/v1/home/watch", timeout=10.0) or {}
    except sirisai_api.SirisAIError:
        json_store.write(_path(), doc)
        return []
    if body.get("guest_mode") or not body.get("available", True):
        json_store.write(_path(), doc)
        return []
    finished = step(body.get("sensors") or [], now, doc)
    json_store.write(_path(), doc)
    if not finished:
        return []
    today = None
    if any(f["kind"] == "washer" for f in finished):
        try:
            days = ((await sirisai_api.get(hub, "/siris/hub/v1/forecast", timeout=10.0)) or {}).get("days") or []
            today = days[0] if days else None
        except sirisai_api.SirisAIError:
            today = None
    from app.push.notifier import message

    at = f"{local:%I:%M %p}".lstrip("0").lower()
    # "appliance" is a home-only kind (push/smart.py): with nobody home it waits for someone to arrive.
    return [message(f"appliance:{f['kind']}:{_iso(now)[:16]}", "home", TITLES[f["kind"]], f"Finished at {at}. {advice(f['kind'], local, today)}",
                    "/house", "normal") for f in finished]


def status() -> dict[str, Any]:
    doc = _load()
    running = [{"entity_id": k, "since": v["since"]} for k, v in doc["sensors"].items() if v.get("since")]
    return {"running": running, "finished": doc["finished"], "watching": len(doc["sensors"])}
