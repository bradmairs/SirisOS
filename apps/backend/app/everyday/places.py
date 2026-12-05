"""Places you've been (12.18): a map, and "when did I last go to...?".

- **Where you stop**: SirisAI's whereabouts (from SirisAI 4.41, your Home Assistant person's location) every five
  minutes. Staying within 150 m for 15 minutes or more, away from home and not driving, is a visit. Visits to the
  same spot (within 150 m) count as one place.
- **Its name**: the Home Assistant zone when you're in one; otherwise, if you turn on **Name places from
  OpenStreetMap**, the café, restaurant, shop or town there (your server asks OpenStreetMap's Nominatim for that
  point; off by default, as it sends the location out). You can rename any place.
- **From the bank**: cafés, restaurants, takeaway and bars from your transactions (by budget line or the shop's
  name), with how often and when last. They have no location, so they're listed, not mapped.
- **Trips**: each trip's destination, on the map.

"When did I last go to Saint Bob's?" searches all three (and Ask your life finds visits too). Kept in places.json.
"""

from __future__ import annotations

import math
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any

import httpx

from app.everyday.common import short_id
from app.hub import sirisai_api
from app.services import json_store

EVERY_MIN = 5
RADIUS_M = 150
MIN_STAY_MIN = 15
MAX_ACCURACY_M = 300
KEEP_VISITS = 200      # per place
NOMINATIM = "https://nominatim.openstreetmap.org/reverse"
EATING = re.compile(r"\b(cafe|café|coffee|espresso|restaurant|pizza|sushi|thai|indian|bar|pub|hotel|tavern|bakery|kitchen|grill|"
                    r"burger|noodle|dumpling|ramen|kebab|bistro|brewery|winery|diner|eatery|takeaway|uber eats|menulog|doordash)\b", re.I)
EATING_LINES = re.compile(r"eat|dining|restaurant|caf|coffee|takeaway|take-away|lunch|dinner|drinks", re.I)
NOT_A_PLACE = {"home", "not_home", "unknown", "unavailable", ""}


def _path():
    return json_store.data_path("SIRISOS_PLACES_PATH", "places.json")


def _load() -> dict[str, Any]:
    doc = json_store.read(_path(), {}) or {}
    doc.setdefault("places", [])
    doc.setdefault("here", None)
    doc.setdefault("osm", False)
    return doc


def metres(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 6_371_000 * 2 * math.asin(math.sqrt(h))


def _iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).isoformat(timespec="seconds")


def nearest(doc: dict[str, Any], lat: float, lon: float) -> dict[str, Any] | None:
    best = min(doc["places"], key=lambda p: metres((p["lat"], p["lon"]), (lat, lon)), default=None)
    return best if best and metres((best["lat"], best["lon"]), (lat, lon)) <= RADIUS_M else None


def step(where: dict[str, Any], now: datetime, doc: dict[str, Any]) -> dict[str, Any] | None:
    """One reading. Returns a visit that just ended ({place, arrived, left}) or None."""
    lat, lon = where.get("latitude"), where.get("longitude")
    zone = str(where.get("zone") or "")
    acc = where.get("accuracy_m")
    if lat is None or lon is None or (acc is not None and acc > MAX_ACCURACY_M):
        return None
    here = doc["here"]
    moving = bool(where.get("driving"))
    if here and not moving and metres((here["lat"], here["lon"]), (lat, lon)) <= RADIUS_M:
        here["last"] = _iso(now)
        return None
    ended = None
    if here:
        arrived, last = datetime.fromisoformat(here["since"]), datetime.fromisoformat(here.get("last") or here["since"])
        if (last - arrived) >= timedelta(minutes=MIN_STAY_MIN) and here.get("zone", "").lower() not in ("home",):
            ended = {"lat": here["lat"], "lon": here["lon"], "zone": here.get("zone") or "", "arrived": here["since"], "left": _iso(now)}
    doc["here"] = None if moving else {"lat": lat, "lon": lon, "since": _iso(now), "last": _iso(now), "zone": zone}
    if ended:
        return record(doc, ended)
    return None


def record(doc: dict[str, Any], visit: dict[str, Any]) -> dict[str, Any]:
    place = nearest(doc, visit["lat"], visit["lon"])
    if place is None:
        place = {"id": short_id(f"{visit['lat']:.5f},{visit['lon']:.5f}"), "lat": visit["lat"], "lon": visit["lon"],
                 "name": None, "kind": None, "named_by": None, "visits": []}
        doc["places"].append(place)
    if visit["zone"].lower() not in NOT_A_PLACE and place.get("named_by") != "you":
        place["name"], place["named_by"] = visit["zone"], "zone"
    place["visits"] = [*place["visits"], {"arrived": visit["arrived"], "left": visit["left"]}][-KEEP_VISITS:]
    return {"place": place, **visit}


async def osm_name(lat: float, lon: float) -> tuple[str | None, str | None]:
    """The name and kind of what's at a point, from OpenStreetMap (only when you've turned it on)."""
    try:
        async with httpx.AsyncClient(timeout=10.0, headers={"User-Agent": "SirisOS self-hosted (places you've been)"}) as client:
            r = await client.get(NOMINATIM, params={"format": "jsonv2", "lat": f"{lat:.5f}", "lon": f"{lon:.5f}", "zoom": 18})
        body = r.json() if r.status_code == 200 else {}
    except (httpx.HTTPError, ValueError):
        return None, None
    addr = body.get("address") or {}
    name = body.get("name") or addr.get("amenity") or addr.get("shop") or addr.get("suburb") or addr.get("town") or addr.get("city")
    return (str(name)[:120] if name else None), (str(body.get("type") or body.get("category") or "")[:40] or None)


async def push_messages(hub: Any, local: datetime) -> list[dict[str, Any]]:
    """No notifications: it just keeps the places, every five minutes."""
    doc = _load()
    now = local.astimezone(timezone.utc)
    last = doc.get("last")
    if last and now - datetime.fromisoformat(last) < timedelta(minutes=EVERY_MIN):
        return []
    doc["last"] = _iso(now)
    try:
        where = await sirisai_api.get(hub, "/siris/hub/v1/whereabouts", timeout=10.0) or {}
    except sirisai_api.SirisAIError:
        where = {}
    ended = step(where, now, doc) if where.get("available", True) and not where.get("guest_mode") else None
    if ended and doc.get("osm") and not ended["place"].get("name"):
        name, kind = await osm_name(ended["place"]["lat"], ended["place"]["lon"])
        if name:
            ended["place"].update({"name": name, "kind": kind, "named_by": "osm"})
    json_store.write(_path(), doc)
    return []


def _day(iso: str) -> str:
    from app.brief.service import zone

    return datetime.fromisoformat(iso).astimezone(zone()).date().isoformat()


def spends(today: date | None = None, days: int = 400) -> list[dict[str, Any]]:
    from app.budget import actuals

    today = today or date.today()
    since = (today - timedelta(days=days)).isoformat()
    lines = {}
    try:
        lines = {l["id"]: l.get("name") or "" for l in actuals._lines()}  # noqa: SLF001
    except Exception:  # noqa: BLE001
        lines = {}
    by: dict[str, dict[str, Any]] = {}
    for t in actuals.load().get("transactions") or []:
        if t.get("amount", 0) >= 0 or t.get("ignored") or str(t.get("date") or "") < since:
            continue
        line = lines.get(t.get("line_id") or "", "")
        if not (EATING_LINES.search(line) or EATING.search(t.get("description") or "")):
            continue
        key = actuals.merchant(t["description"])
        if not key:
            continue
        m = by.setdefault(key, {"name": " ".join(w.capitalize() for w in key.split()), "count": 0, "spent": 0.0, "last": "", "first": t["date"]})
        m["count"] += 1
        m["spent"] = round(m["spent"] - t["amount"], 2)
        m["last"] = max(m["last"], t["date"])
        m["first"] = min(m["first"], t["date"])
    return sorted(by.values(), key=lambda m: m["last"], reverse=True)


def trips() -> list[dict[str, Any]]:
    from app.travel import service as travel

    return [{"name": t.get("destination") or t.get("title") or "A trip", "lat": t.get("lat"), "lon": t.get("lon"), "start": t.get("start"), "end": t.get("end")}
            for t in travel.load() if t.get("lat") is not None and t.get("lon") is not None]


def overview(today: date | None = None) -> dict[str, Any]:
    doc = _load()
    places = []
    for p in doc["places"]:
        if not p["visits"]:
            continue
        last = p["visits"][-1]
        places.append({"id": p["id"], "name": p.get("name"), "kind": p.get("kind"), "lat": p["lat"], "lon": p["lon"], "visits": len(p["visits"]),
                       "last": _day(last["arrived"]), "first": _day(p["visits"][0]["arrived"]), "named_by": p.get("named_by")})
    places.sort(key=lambda p: p["last"], reverse=True)
    return {"places": places, "spends": spends(today), "trips": trips(), "osm": bool(doc.get("osm")),
            "tracking": doc.get("here") is not None or bool(doc.get("last"))}


def rename(place_id: str, name: str | None) -> dict[str, Any]:
    doc = _load()
    p = next((p for p in doc["places"] if p["id"] == place_id), None)
    if p is None:
        raise KeyError("No such place.")
    p["name"], p["named_by"] = ((name.strip()[:120], "you") if name and name.strip() else (None, None))
    json_store.write(_path(), doc)
    return p


def forget(place_id: str) -> None:
    doc = _load()
    doc["places"] = [p for p in doc["places"] if p["id"] != place_id]
    json_store.write(_path(), doc)


def set_osm(on: bool) -> dict[str, Any]:
    doc = _load()
    doc["osm"] = bool(on)
    json_store.write(_path(), doc)
    return {"osm": doc["osm"]}


def last_time(q: str, today: date | None = None) -> dict[str, Any] | None:
    """When did I last go to <q>? The most recent of a named place's visits, a bank spend, or a trip."""
    words = [w for w in re.findall(r"[a-z0-9']+", q.lower()) if len(w) > 2 and w not in {"the", "did", "last", "when", "go", "went"}]
    if not words:
        return None

    def hit(name: str | None) -> bool:
        low = (name or "").lower()
        return bool(low) and all(w in low for w in words)

    found = []
    o = overview(today)
    found += [{"day": p["last"], "what": p["name"], "how": f"visit {p['visits']} time{'s' if p['visits'] != 1 else ''}", "kind": "place"}
              for p in o["places"] if hit(p["name"])]
    found += [{"day": s["last"], "what": s["name"], "how": f"{s['count']} time{'s' if s['count'] != 1 else ''} on the card, ${s['spent']:,.2f}",
               "kind": "spend"} for s in o["spends"] if hit(s["name"])]
    found += [{"day": t["end"] or t["start"], "what": t["name"], "how": "a trip", "kind": "trip"} for t in o["trips"] if hit(t["name"])]
    return max(found, key=lambda f: f["day"] or "") if found else None


def visit_events(start: date, end: date) -> list[dict[str, Any]]:
    out = []
    for p in _load()["places"]:
        for v in p["visits"]:
            day = _day(v["arrived"])
            if start.isoformat() <= day <= end.isoformat() and p.get("name"):
                out.append({"at": v["arrived"], "day": day, "kind": "place", "title": f"At {p['name']}", "detail": "", "url": "/places"})
    return out
