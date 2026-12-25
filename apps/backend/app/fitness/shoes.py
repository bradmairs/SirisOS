"""Shoes and boots (12.88.0): each pair adds up the distance of your runs, walks and hikes, and says when it's worn out.

- **Which pair:** each pair is worn for running, walking, hiking or any of them. A new workout goes to the pair in use for
  its kind; if you wore another, change it on the workout. Only one pair is in use for each kind at a time.
- **The workouts** come from Apple Health through SirisAI, looked at once an hour. A pair added with "in use since" picks up
  the ones from that day on that no other pair has. What's been counted is kept here, so nothing is lost when SirisAI's
  list moves on, and a workout whose distance is corrected is corrected here too.
- **Worn out** is a distance you choose: 700 km for running, 800 for walking and 1,000 for hiking boots until you do.
  One notification per pair, when it gets there; the page says "nearly" from 85%.

The pairs are in shoes.json (SIRISOS_SHOES_PATH), which My changes can undo; which pair did which workout is beside it in
shoes-log.json, so a pair brought back has its distance.
"""

from __future__ import annotations

import time
import uuid
from datetime import date, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.hub import sirisai_api
from app.hub.service import Hub
from app.services import json_store

Kind = Literal["run", "walk", "hike"]
KINDS: tuple[Kind, ...] = ("run", "walk", "hike")
WORN_KM = {"run": 700, "walk": 800, "hike": 1000}
NEARLY = 0.85
SYNC_S = 3600
FIRST_DAYS, LATER_DAYS = 400, 60
MOST = 60
_synced = 0.0


class Shoe(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:10], max_length=40)
    name: str = Field(min_length=1, max_length=80)
    worn_for: list[Kind] = Field(default_factory=list)  # the kinds it's in use for now
    start_km: float = Field(default=0, ge=0, le=20000)  # already on them when they were added
    limit_km: float = Field(default=800, gt=0, le=20000)
    since: str = Field(max_length=10)
    retired_on: str | None = Field(default=None, max_length=10)


class Document(BaseModel):
    shoes: list[Shoe] = Field(default_factory=list)


def _path() -> Path:
    return json_store.data_path("SIRISOS_SHOES_PATH", "shoes.json")


def load() -> Document:
    raw = json_store.read(_path(), None)
    return Document.model_validate(raw) if isinstance(raw, dict) else Document()


def save(doc: Document) -> None:
    json_store.write(_path(), doc.model_dump())


def load_log() -> dict[str, dict[str, Any]]:
    """Each workout by its start: {date, name, kind, km, shoe}. `shoe` is None when no pair had it."""
    raw = json_store.read(_path().with_name("shoes-log.json"), {})
    return raw if isinstance(raw, dict) else {}


def save_log(log: dict[str, dict[str, Any]]) -> None:
    json_store.write(_path().with_name("shoes-log.json"), log)


def find(doc: Document, shoe_id: str) -> Shoe:
    for s in doc.shoes:
        if s.id == shoe_id:
            return s
    raise LookupError(shoe_id)


def kind_of(name: str) -> Kind | None:
    n = (name or "").lower()
    if "wheelchair" in n:
        return None
    return "run" if "run" in n or "jog" in n else "hike" if "hik" in n else "walk" if "walk" in n else None


def in_use(doc: Document, kind: str, day: str) -> str | None:
    """The pair a workout of this kind on this day goes to."""
    return next((s.id for s in doc.shoes if kind in s.worn_for and not s.retired_on and s.since <= day), None)


def claim(doc: Document) -> None:
    """Workouts no pair has go to the one in use since then. So do a removed pair's, and ones from before a pair was in use
    (its day was put right), unless you chose the pair yourself."""
    log = load_log()
    since = {s.id: s.since for s in doc.shoes}
    changed = False
    for w in log.values():
        if w["shoe"] and (w["shoe"] not in since or (w["date"] < since[w["shoe"]] and not w.get("chosen"))):
            pair = in_use(doc, w["kind"], w["date"])
            if pair or w["shoe"] in since:  # a removed pair keeps its distance until another takes it, in case it's brought back
                w["shoe"], changed = pair, True
        if w["shoe"] is None and not w.get("none") and (pair := in_use(doc, w["kind"], w["date"])):
            w["shoe"] = pair
            changed = True
    if changed:
        save_log(log)


def forget_sync() -> None:
    global _synced
    _synced = 0.0


async def sync(hub: Hub) -> None:
    """New workouts from Apple Health, at most once an hour. Nothing is asked for until there's a pair."""
    global _synced
    doc = load()
    if not doc.shoes or (_synced and time.monotonic() - _synced < SYNC_S):
        return
    log = load_log()
    body = await sirisai_api.get(hub, "/siris/hub/v1/health/workouts", params={"days": LATER_DAYS if log else FIRST_DAYS})
    if not isinstance(body, dict) or not isinstance(body.get("workouts"), list):  # not there now, or guest mode: next time
        return
    _synced = time.monotonic()
    log = load_log()
    before = {k: dict(v) for k, v in log.items()}
    for w in body["workouts"]:
        kind, km, day = kind_of(w.get("name") or ""), w.get("km"), str(w.get("date") or "")[:10]
        if not kind or not isinstance(km, (int, float)) or km <= 0 or not day:
            continue
        key = str(w.get("start") or f"{day} {w.get('name')}")
        kept = log.get(key)
        log[key] = {**(kept or {"shoe": in_use(doc, kind, day)}), "date": day, "name": w["name"], "kind": kind, "km": round(float(km), 2)}
    if log != before:
        save_log(log)


def use_for(doc: Document, shoe: Shoe, kinds: list[Kind]) -> None:
    """This pair for these kinds from now on; whichever had them before gives them up."""
    for s in doc.shoes:
        if s is not shoe:
            s.worn_for = [k for k in s.worn_for if k not in kinds]
    shoe.worn_for = [k for k in KINDS if k in kinds]


def view(doc: Document | None = None) -> dict[str, Any]:
    doc, log = doc or load(), load_log()
    done: dict[str, list[dict[str, Any]]] = {}
    for w in log.values():
        done.setdefault(w["shoe"] or "", []).append(w)
    shoes = []
    for s in doc.shoes:
        mine = done.get(s.id, [])
        km = round(s.start_km + sum(w["km"] for w in mine), 1)
        share = km / s.limit_km
        shoes.append({**s.model_dump(), "km": km, "share": round(share, 3), "left_km": max(0, round(s.limit_km - km)), "workouts": len(mine),
                      "last_on": max((w["date"] for w in mine), default=None), "state": "worn" if share >= 1 else "nearly" if share >= NEARLY else "ok"})
    here = {s.id for s in doc.shoes}
    recent = sorted(((k, w) for k, w in log.items()), key=lambda kw: (kw[1]["date"], kw[0]), reverse=True)[:20]
    return {"shoes": sorted(shoes, key=lambda s: (bool(s["retired_on"]), not s["worn_for"], -s["km"])),
            "recent": [{"key": k, **{f: w[f] for f in ("date", "name", "kind", "km")}, "shoe": w["shoe"] if w["shoe"] in here else None} for k, w in recent], "worn_km": WORN_KM}


async def overview(hub: Hub) -> dict[str, Any]:
    await sync(hub)
    return view()


def wear(key: str, shoe_id: str | None) -> None:
    """Which pair a workout was in; None for neither (barefoot, or someone else's)."""
    log = load_log()
    if key not in log:
        raise LookupError(key)
    if shoe_id:
        find(load(), shoe_id)
    log[key]["shoe"] = shoe_id
    log[key]["none"] = shoe_id is None
    log[key]["chosen"] = shoe_id is not None
    save_log(log)


async def push_message(hub: Hub, local_now: datetime) -> list[dict[str, Any]]:
    from app.push import store
    from app.push.notifier import message

    if not load().shoes or not 8 <= local_now.hour < 21:
        return []
    await sync(hub)
    sent = store.sent()
    return [message(f"shoes:{s['id']}", "home", f"{s['name']}: time for a new pair", f"They've done {s['km']:g} km. You said they're worn out at {s['limit_km']:g}.", "/shoes")
            for s in view()["shoes"] if s["state"] == "worn" and not s["retired_on"] and f"shoes:{s['id']}" not in sent]


def add(name: str, worn_for: list[Kind], since: date, start_km: float = 0, limit_km: float | None = None) -> Shoe:
    doc = load()
    shoe = Shoe(name=name, since=since.isoformat(), start_km=start_km, limit_km=limit_km or max((WORN_KM[k] for k in worn_for), default=800))
    doc.shoes.append(shoe)
    use_for(doc, shoe, worn_for)
    save(doc)
    if load_log():
        claim(doc)
    forget_sync()
    return shoe
