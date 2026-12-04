"""Something's not right at home (12.12).

SirisOS reads the sensors SirisAI picks out (GET /siris/hub/v1/home/watch: power, fridge and freezer temperatures,
doors, windows and the garage, leak sensors) every five minutes, learns what's normal for each, and says when one
breaks the pattern:

- **Power at night**: between 11pm and 5am, three readings running at twice the usual for that hour and 300 W more.
- **A fridge or freezer warming**: three readings 3 °C or more over its usual.
- **A door left open**: open longer than it ever usually is (three times its usual longest, and at least 20 minutes).
- **A leak**: straight away, as urgent.
- **A sensor gone quiet**: unavailable for six hours.

Each comes once, with the reason. "That's normal" on one raises the bar for that sensor (a quarter above what was
seen, or half again as long for a door) so it learns. Kept in homewatch.json (SIRISOS_HOMEWATCH_PATH).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from statistics import median
from typing import Any

from app.hub import sirisai_api
from app.services import json_store

EVERY_MIN = 5
HOURS_KEPT = 20          # readings kept per hour of the day, per power sensor
COLD_KEPT = 600          # readings kept per fridge or freezer (about two days)
DOOR_KEPT = 40           # open spells kept per door
NIGHT = (23, 5)
STREAK = 3
QUIET_HOURS = 6
AWAY_DOOR_MIN = 5        # 12.14: on a trip, a door open this long is worth saying


def _path():
    return json_store.data_path("SIRISOS_HOMEWATCH_PATH", "homewatch.json")


def load() -> dict[str, Any]:
    doc = json_store.read(_path(), {}) or {}
    for k, v in (("power", {}), ("cold", {}), ("doors", {}), ("quiet", {}), ("streak", {}), ("normal", {}), ("alerts", []), ("names", {})):
        doc.setdefault(k, v)
    return doc


def _num(v: Any) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _night(hour: int) -> bool:
    return hour >= NIGHT[0] or hour < NIGHT[1]


def _iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).isoformat(timespec="seconds")


def _parse(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _alert(doc: dict[str, Any], key: str, kind: str, entity: str, title: str, body: str, now: datetime, value: float | None = None,
           urgent: bool = False) -> dict[str, Any] | None:
    if any(a["key"] == key for a in doc["alerts"]):
        return None
    a = {"key": key, "kind": kind, "entity": entity, "title": title, "body": body, "since": _iso(now), "value": value, "urgent": urgent}
    doc["alerts"] = [*doc["alerts"], a][-30:]
    return a


def _streak(doc: dict[str, Any], key: str, hit: bool) -> int:
    n = (doc["streak"].get(key, 0) + 1) if hit else 0
    doc["streak"][key] = n
    return n


def check(sensors: list[dict[str, Any]], local: datetime, doc: dict[str, Any] | None = None,
          away: bool = False) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """One look at the sensors: learn from them, and return (doc, new alerts). 12.14: `away` (on a trip) is stricter:
    a door open AWAY_DOOR_MIN minutes is worth saying, and high power counts at any hour, not just at night."""
    doc = doc if doc is not None else load()
    now = local.astimezone(timezone.utc)
    hour = str(local.hour)
    new: list[dict[str, Any]] = []
    seen = set()
    for s in sensors:
        eid, kind = s.get("entity_id"), s.get("kind")
        if not eid or not kind:
            continue
        seen.add(eid)
        name = s.get("name") or eid
        doc["names"][eid] = name
        normal = doc["normal"].get(eid) or {}
        state = s.get("state")
        # Gone quiet.
        if state in (None, "unknown", "unavailable"):
            since = doc["quiet"].setdefault(eid, _iso(now))
            if now - (_parse(since) or now) >= timedelta(hours=QUIET_HOURS):
                a = _alert(doc, f"quiet:{eid}:{since[:10]}", "quiet", eid, f"{name} has gone quiet",
                           f"It hasn't reported for {QUIET_HOURS} hours or more: a flat battery, or it's dropped off the network?", now)
                if a:
                    new.append(a)
            continue
        doc["quiet"].pop(eid, None)
        if kind == "leak":
            if state == "on":
                a = _alert(doc, f"leak:{eid}:{local.date().isoformat()}", "leak", eid, f"Water at {name}",
                           "The leak sensor is wet. Check it now.", now, urgent=True)
                if a:
                    new.append(a)
        elif kind == "power":
            v = _num(state)
            if v is None:
                continue
            if (s.get("unit") or "") == "kW":
                v *= 1000
            hours = doc["power"].setdefault(eid, {})
            usual = median(hours[hour]) if len(hours.get(hour) or []) >= 7 else None
            bar = max(2 * usual, usual + 300) if usual is not None else None
            if bar is not None and normal.get("value"):
                bar = max(bar, normal["value"] * 1.25)
            hit = bar is not None and (_night(local.hour) or away) and v > bar
            if _streak(doc, f"power:{eid}", hit) >= STREAK:
                a = _alert(doc, f"power:{eid}:{local.date().isoformat()}", "power", eid, "Power's high tonight",
                           f"{name} is at {v:,.0f} W; at this hour it's usually about {usual:,.0f} W. Something left on?", now, v)
                if a:
                    new.append(a)
            if not hit:  # an odd night doesn't become the new normal
                hours[hour] = [*(hours.get(hour) or []), round(v)][-HOURS_KEPT:]
        elif kind == "cold":
            v = _num(state)
            if v is None:
                continue
            seen_vals = doc["cold"].setdefault(eid, [])
            usual = median(seen_vals) if len(seen_vals) >= 24 else None
            bar = usual + 3 if usual is not None else None
            if bar is not None and normal.get("value"):
                bar = max(bar, normal["value"] + 1)
            hit = bar is not None and v > bar
            if _streak(doc, f"cold:{eid}", hit) >= STREAK:
                a = _alert(doc, f"cold:{eid}:{local.date().isoformat()}", "cold", eid, f"{name} is warming up",
                           f"It's {v:.1f}°, usually about {usual:.1f}°. A door left ajar, or is it failing?", now, v)
                if a:
                    new.append(a)
            if not hit:
                doc["cold"][eid] = [*seen_vals, round(v, 1)][-COLD_KEPT:]
        elif kind == "door":
            d = doc["doors"].setdefault(eid, {"spells": [], "open_since": None})
            if state == "on":
                since = d["open_since"] or s.get("changed") or _iso(now)
                d["open_since"] = since
                mins = (now - (_parse(since) or now)).total_seconds() / 60
                spells = sorted(d["spells"])
                longest = spells[int(0.9 * (len(spells) - 1))] if len(spells) >= 5 else None
                bar = max(20.0, 3 * longest) if longest is not None else 60.0
                if normal.get("value"):
                    bar = max(bar, normal["value"] * 1.5)
                if away:
                    bar = AWAY_DOOR_MIN
                if mins > bar:
                    a = _alert(doc, f"door:{eid}:{since[:16]}", "door", eid, f"{name} is open while you're away" if away else f"{name} is still open",
                               f"Open {mins:.0f} minutes; it's usually closed again within {max(1, round(longest)) if longest else 20}.", now, round(mins))
                    if a:
                        new.append(a)
            elif d["open_since"]:
                mins = (now - (_parse(d["open_since"]) or now)).total_seconds() / 60
                d["spells"] = [*d["spells"], round(mins, 1)][-DOOR_KEPT:]
                d["open_since"] = None
    # An alert whose sensor is back to normal goes.
    doc["alerts"] = [a for a in doc["alerts"] if a["entity"] in seen and _still(doc, a)]
    return doc, new


def _still(doc: dict[str, Any], a: dict[str, Any]) -> bool:
    k, eid = a["kind"], a["entity"]
    if k == "quiet":
        return eid in doc["quiet"]
    if k == "door":
        return bool((doc["doors"].get(eid) or {}).get("open_since"))
    if k in ("power", "cold"):
        return doc["streak"].get(f"{k}:{eid}", 0) > 0
    return True


def normal(key: str) -> bool:
    """"That's normal": raise the bar for that sensor and clear the alert."""
    doc = load()
    a = next((x for x in doc["alerts"] if x["key"] == key), None)
    if a is None:
        return False
    if a.get("value") is not None:
        doc["normal"][a["entity"]] = {"kind": a["kind"], "value": a["value"], "at": a["since"]}
    doc["alerts"] = [x for x in doc["alerts"] if x["key"] != key]
    json_store.write(_path(), doc)
    return True


def overview() -> dict[str, Any]:
    doc = load()
    return {"alerts": doc["alerts"], "watching": len(doc["names"]),
            "learned": {"power": len(doc["power"]), "cold": len(doc["cold"]), "doors": len(doc["doors"])}}


async def push_messages(hub: Any, local: datetime) -> list[dict[str, Any]]:
    doc = load()
    last = _parse(doc.get("last"))
    now = local.astimezone(timezone.utc)
    if last and now - last < timedelta(minutes=EVERY_MIN):
        return []
    body = await sirisai_api.get(hub, "/siris/hub/v1/home/watch", timeout=10.0)
    doc["last"] = _iso(now)
    if not body or body.get("guest_mode") or not body.get("available", True):
        json_store.write(_path(), doc)
        return []
    from app.smart import tripmode

    doc, new = check(body.get("sensors") or [], local, doc, away=tripmode.away(local.date()))
    json_store.write(_path(), doc)
    from app.push.notifier import message

    return [message(f"home-watch:{a['key']}", "home", a["title"], a["body"], "/?view=home-watch", "high" if a["urgent"] else "normal") for a in new]
