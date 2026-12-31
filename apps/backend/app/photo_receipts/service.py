"""Receipts from Apple Photos (12.97.0).

Each night the iPhone app looks through recent photos for ones that read like a receipt (on the phone) and sends those
here. SirisAI reads each one and keeps it only if it's plainly a receipt, with the shop, date and total all read from it.
Then it's filed where it belongs:

- a cost of running the car goes in the car logbook, with its litres if it's fuel (parking and tolls don't: Brad had 12.110.0's
  try at that taken back);
- anything else is kept in Receipts, what was bought goes in Things (with its warranty and return window), and Tax claims
  offers it like a receipt from email.

A purchase that's there already isn't added again: the entry you have is given the receipt if it had none, and nothing
you typed is changed.

The photo may be deleted from Apple Photos only once `ready` says so, and it looks afresh each time it's asked: the
entry has to be there, and the picture SirisAI kept has to read back byte for byte as the one the phone sent. SirisOS
never deletes a photo itself; the phone does. Anything unsure stays in Photos, with why.

Kept in photo-receipts.json; pictures waiting to be read are beside it in photo-receipts/, only until they're decided.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import re
import secrets
import threading
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from app.hub import sirisai_api
from app.hub.service import Hub
from app.life import receipts as kept
from app.services import json_store
from app.tax import car, car_read
from app.tax import service as tax

logger = logging.getLogger(__name__)

LOOK_BACK_DAYS = 30
MAX_BYTES = 20 * 1024 * 1024
MAX_WAITING = 200
KEEP_DAYS = 120  # how long a decided photo's line is kept; longer than the phone looks back
GIVE_UP_AFTER = timedelta(days=4)
RETRY = timedelta(minutes=15)
LOOP_SECONDS = 60.0
NEAR_DAYS = 3  # the same amount this close is probably the same purchase, but not surely
MAX_READY = 60
_lock = threading.RLock()

WAITING, FILED, UNSURE, NO, DELETED, KEPT = "waiting", "filed", "unsure", "no", "deleted", "kept"


class Unsure(Exception):
    pass


def _path() -> Path:
    return json_store.data_path("SIRISOS_PHOTO_RECEIPTS_PATH", "photo-receipts.json")


def _picture(item_id: str) -> Path:
    return _path().parent / "photo-receipts" / f"{item_id}.jpg"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _stamp(at: datetime | None = None) -> str:
    return (at or _now()).isoformat(timespec="seconds")


def load() -> dict[str, Any]:
    doc = json_store.read(_path(), {})
    doc = doc if isinstance(doc, dict) else {}
    return {"items": [i for i in doc.get("items") or [] if isinstance(i, dict)], "phone": doc.get("phone") or {}}


def _edit(change: Callable[[dict[str, Any]], Any]) -> Any:
    with _lock, json_store.scope():
        doc = load()
        out = change(doc)
        json_store.write(_path(), doc)
        return out


def _set(item_id: str, **fields: Any) -> None:
    def change(doc: dict[str, Any]) -> None:
        for i in doc["items"]:
            if i["id"] == item_id:
                i.update(fields)
    _edit(change)


# -- from the phone ------------------------------------------------------------------------------------------------------

def add(data: bytes, apple: str, taken: datetime) -> dict[str, Any]:
    """One photo to read. The same photo twice (its Apple id) is only taken once."""
    apple = apple.strip()
    if not apple or len(apple) > 200:
        raise ValueError("The photo's Apple id.")
    if not data.startswith(b"\xff\xd8\xff"):
        raise ValueError("A JPEG.")
    if len(data) > MAX_BYTES:
        raise ValueError("That photo is over 20 MB.")
    if taken.tzinfo is None:
        taken = taken.replace(tzinfo=timezone.utc)

    def change(doc: dict[str, Any]) -> dict[str, Any]:
        there = next((i for i in doc["items"] if i["apple"] == apple), None)
        if there:
            return {**there, "skipped": True}
        if sum(i["state"] == WAITING for i in doc["items"]) >= MAX_WAITING:
            raise OverflowError
        item = {"id": "pr_" + secrets.token_hex(6), "apple": apple, "taken": taken.isoformat(), "added": _stamp(), "state": WAITING,
                "sha": hashlib.sha256(data).hexdigest(), "tries": 0}
        path = _picture(item["id"])
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        doc["items"].append(item)
        return item
    return _edit(change)


def gone(apples: list[str]) -> int:
    """The phone says these are no longer in Photos."""
    want = set(apples)

    def change(doc: dict[str, Any]) -> int:
        n = 0
        for i in doc["items"]:
            if i["apple"] in want and i["state"] == FILED:
                i["state"], i["deleted_at"] = DELETED, _stamp()
                n += 1
        return n
    return _edit(change)


def leave(item_id: str) -> None:
    """Keep this one in Photos: it's filed, and never offered for deletion again."""
    def change(doc: dict[str, Any]) -> None:
        item = next((i for i in doc["items"] if i["id"] == item_id and i["state"] == FILED), None)
        if item is None:
            raise KeyError(item_id)
        item["state"] = KEPT
    _edit(change)


def seen_phone(album: bool) -> None:
    def change(doc: dict[str, Any]) -> None:
        doc["phone"] = {"at": _stamp(), "album": album}
    _edit(change)


# -- filing --------------------------------------------------------------------------------------------------------------

def _same_purchase(day: str, amount: float, doc_ids: set[int]) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """(the car expense that's surely this purchase, one that may be): by its receipt, else the same amount that day,
    or a day either side; the same amount a little further off is only a maybe."""
    expenses = car.load()["expenses"]
    linked = next((e for e in expenses if e.get("doc_id") in doc_ids), None)
    if linked:
        return linked, None
    on = date.fromisoformat(day)
    same = sorted(((abs((date.fromisoformat(e["date"]) - on).days), n) for n, e in enumerate(expenses) if e.get("amount") == amount), key=lambda x: x[0])
    if same and same[0][0] <= 1:
        return expenses[same[0][1]], None
    if same and same[0][0] <= NEAR_DAYS:
        return None, expenses[same[0][1]]
    return None, None


def car_kind(got: dict[str, Any], text: str) -> str | None:
    """Which running cost it is, or None when it isn't the car's. A servo sells coffee too: fuel needs fuel on the docket."""
    doc = got["document"]
    guess = car.guess_kind(got["shop"], str(doc.get("title") or ""))
    said = got.get("car") if got.get("car") in car.KINDS else None
    kind = guess or said
    if kind == "fuel" and not (re.search(r"unleaded|diesel|premium 9[58]|\be10\b|\bulp\b|litres?\b|\bpump\b", text, re.I) or car_read.litres_in(text)):
        return None
    return kind


def _litres(text: str, total: float) -> float | None:
    """The litres on a fuel docket, only when the price a litre they give makes sense."""
    litres = car_read.litres_in(text)
    return litres if litres and 1 <= litres <= 200 and 0.8 <= total / litres <= 4 else None


def _not_car(doc_id: int) -> None:
    book = car.load()
    book["not_car"] = sorted(set(book["not_car"]) | {doc_id})
    car._save(book)  # noqa: SLF001


def file_it(got: dict[str, Any]) -> dict[str, Any]:
    """Put a receipt SirisAI has read and kept where it belongs. Returns what the line says about it."""
    doc = got["document"]
    text = str(doc.get("text") or "")
    main = got.get("duplicate_of") or doc["id"]  # the purchase's own receipt, when this photo is a second one of it
    ids = {doc["id"], main}
    day, total = got["bought"], got["total"]
    out: dict[str, Any] = {"doc_id": doc["id"], "main_doc": main, "shop": got["shop"], "title": str(doc.get("title") or "")[:120], "bought": day,
                           "total": total, "things": got.get("things") or [], "already": bool(got.get("duplicate_of")), "place": "receipts"}
    kind = car_kind(got, text)
    with json_store.scope():
        if not got.get("duplicate_of"):  # Tax was opened while this was being read, and took it for an emailed one: done properly below
            for e in [e for e in car.load()["expenses"] if e.get("doc_id") == doc["id"] and e.get("source") == "auto"]:
                car.remove_expense(e["id"])
        if kind is None:
            if car.guess_kind(got["shop"], str(doc.get("title") or "")):  # a coffee from the servo: not picked up as fuel later
                _not_car(main)
            claims = [c for c in tax.load()["claims"] if c.get("amount") == total and c.get("date") == day]
            if len(claims) == 1 and not claims[0].get("doc_id"):  # a claim you typed for it gets its receipt
                tax.change(claims[0]["id"], {"doc_id": main, "has_receipt": True})
            return out
        same, maybe = _same_purchase(day, total, ids)
        if maybe:
            _not_car(main)  # or it would join the car's costs by itself, as an emailed one does
            raise Unsure(f"Kept in Receipts, but the car logbook already has ${total:,.2f} on {date.fromisoformat(maybe['date']):%-d %b}, which may be the same purchase.")
        out["place"] = "car"
        if same:
            out.update(already=True, expense_id=same["id"])
            if not same.get("doc_id"):
                car.change_expense(same["id"], {"doc_id": main, "has_receipt": True})
            elif same["doc_id"] not in ids:  # it has a receipt of its own: this one isn't a second expense, or a claim to sort
                _not_car(main)
                tax.not_tax(main)
            return out
        litres = _litres(text, total) if kind == "fuel" else None
        expense = car.add_expense({"date": day, "vendor": got["shop"], "description": f"{litres:g} L" if litres else str(doc.get("title") or ""), "kind": kind,
                                   "amount": total, "doc_id": main, "has_receipt": True, "check": True, "read_by": "model"}, source="photo")
        out["expense_id"] = expense["id"]
        if litres:
            from app import car as garage

            book = garage.load()
            book["fills"][expense["id"]] = {"litres": litres, "km": None, "full": True}
            garage.save(book)
    return out


def refile() -> int:
    """Receipts filed before SirisOS knew they were the car's (a windscreen, a roadworthy: 12.110.0) join the car log, once each.
    Returns how many. One you took out of the log isn't put back, and one that's a claim stays a claim."""
    n = 0
    with _lock, json_store.scope():
        for i in load()["items"]:
            if i.get("place") != "receipts" or i["state"] not in (FILED, DELETED, KEPT) or not (i.get("shop") and i.get("bought") and i.get("total")):
                continue
            kind = car.guess_kind(i["shop"], i.get("title") or "")
            main = i.get("main_doc") or i["doc_id"]
            ids = {i["doc_id"], main}
            if kind in (None, "fuel") or ids & set(car.load()["not_car"]):  # fuel was looked for on the docket itself: a servo's snacks stay
                continue
            if any(c.get("doc_id") in ids for c in tax.load()["claims"]):
                continue
            e, maybe = _same_purchase(i["bought"], i["total"], ids)
            if maybe or (e and e.get("doc_id") and e["doc_id"] not in ids):
                continue
            if e is None:
                e = car.add_expense({"date": i["bought"], "vendor": i["shop"], "description": i.get("title") or "", "kind": kind, "amount": i["total"],
                                     "doc_id": main, "has_receipt": True, "check": True, "read_by": "model"}, source="photo")
                n += 1
            elif not e.get("doc_id"):
                car.change_expense(e["id"], {"doc_id": main, "has_receipt": True})
            _set(i["id"], place="car", expense_id=e["id"])
    return n


# What 12.110.0 took for parking and tolls, to find the photos it moved
_PARKING = re.compile(r"\bpark(ing)?\b|\bcar ?park\b|easypark|paystay|cellopark|ubipark|\blinkt\b|citylink|eastlink|\be-?toll\b|\btolls?\b", re.I)


def undo_parking() -> int:
    """12.110.0 put parking and tolls in the car log by itself, and Brad had that taken back (NEXT_VERSION). Its entries come out and
    their photos are filed in Receipts again. One you typed or uploaded stays. Safe to run at every start. Returns how many came out."""
    with _lock, json_store.scope():
        gone = {e["id"] for e in car.auto_parking()}
        there = {e["id"] for e in car.load()["expenses"]} - gone
        for i in load()["items"]:   # first, so that stopping halfway leaves the entries for next time
            if i.get("place") != "car" or i.get("expense_id") in there:
                continue
            said = f"{i.get('shop')} {i.get('title')}"
            if i.get("expense_id") in gone or (_PARKING.search(said) and not car.guess_kind(said)):  # or you'd taken its entry out yourself
                _set(i["id"], place="receipts", expense_id=None, already=i.get("main_doc") not in (None, i.get("doc_id")))
        return car.undo_parking()


async def _read(hub: Hub, item: dict[str, Any], data: bytes) -> dict[str, Any] | None:
    """SirisAI's answer; None when it can't say yet (away, busy, or too old)."""
    r = await sirisai_api.raw(hub, "POST", "/siris/documents/receipts/photo", timeout=600.0, data={"taken": _local_day(item["taken"])},
                              files={"file": (f"receipt-{item['id']}.jpg", data, "image/jpeg")})
    if r.status_code == 422:
        return {"receipt": False, "unsure": True, "why": "SirisAI couldn't read the picture."}
    if r.status_code >= 400:
        raise sirisai_api.SirisAIError("SirisAI needs updating first." if r.status_code in (404, 405) else f"SirisAI answered {r.status_code}.")
    got = r.json()
    return got if isinstance(got, dict) else None


def _local_day(iso: str) -> str:
    from app.brief.service import zone

    return datetime.fromisoformat(iso).astimezone(zone()).date().isoformat()


async def process(hub: Hub, now: datetime | None = None) -> int:
    """Read and file what's waiting, one at a time. Returns how many were decided."""
    now = now or _now()
    done = 0
    for item in [i for i in load()["items"] if i["state"] == WAITING and (i.get("next") or "") <= _stamp(now)]:
        path = _picture(item["id"])
        try:
            data = path.read_bytes()
        except OSError:
            _set(item["id"], state=UNSURE, why="The picture didn't reach SirisOS whole.")
            continue
        try:
            got = await _read(hub, item, data)
            if got is None:
                raise sirisai_api.SirisAIError("SirisAI's answer made no sense.")
        except (sirisai_api.SirisAIError, ValueError) as exc:
            if now - datetime.fromisoformat(item["added"]) > GIVE_UP_AFTER:
                _set(item["id"], state=UNSURE, why="SirisAI couldn't be asked about it for days.", problem=None)
                path.unlink(missing_ok=True)
            else:
                _set(item["id"], tries=item.get("tries", 0) + 1, next=_stamp(now + RETRY), problem=str(exc)[:200])
            break  # the rest would go the same way: they wait too
        if not got.get("receipt"):
            fields = {"state": UNSURE if got.get("unsure") else NO, "why": str(got.get("why") or "")[:300]}
        else:
            try:
                fields = {"state": FILED, "filed": _stamp(), **file_it(got)}
            except Unsure as exc:
                fields = {"state": UNSURE, "why": str(exc), "doc_id": got["document"]["id"], "shop": got["shop"], "total": got["total"], "bought": got["bought"]}
            except (ValueError, KeyError) as exc:
                logger.warning("Couldn't file a receipt from a photo: %s", exc)
                fields = {"state": UNSURE, "why": "It's kept in Receipts, but couldn't be added anywhere else.", "doc_id": got["document"]["id"]}
        _set(item["id"], problem=None, **fields)
        path.unlink(missing_ok=True)
        done += 1
    _tidy(now)
    return done


def _tidy(now: datetime) -> None:
    cutoff = _stamp(now - timedelta(days=KEEP_DAYS))
    if any(i["added"] < cutoff and i["state"] not in (WAITING, FILED) for i in load()["items"]):
        def change(doc: dict[str, Any]) -> None:
            doc["items"] = [i for i in doc["items"] if i["added"] >= cutoff or i["state"] in (WAITING, FILED)]
        _edit(change)


# -- may the photo go? ----------------------------------------------------------------------------------------------------

def _entry_there(item: dict[str, Any]) -> bool:
    if item.get("place") != "car":
        return True  # its entry is the receipt itself, looked at next
    ids = {item.get("doc_id"), item.get("main_doc")}
    return any(e["id"] == item.get("expense_id") or (e.get("doc_id") and e["doc_id"] in ids) for e in car.load()["expenses"])


async def _held(hub: Hub, item: dict[str, Any]) -> str | None:
    """Why this photo must stay, or None once its entry and its picture are both there."""
    if not _entry_there(item):
        return "Its entry in the car logbook isn't there any more."
    doc = await kept._doc(hub, item["doc_id"])  # noqa: SLF001
    if doc is None:
        return "SirisAI didn't show its receipt."
    if item.get("main_doc") not in (None, item["doc_id"]) and await kept._doc(hub, item["main_doc"]) is None:  # noqa: SLF001
        return "The receipt it's a second picture of isn't there any more."
    name = kept.main_file(doc)
    data = await kept._file(hub, item["doc_id"], name) if name else None  # noqa: SLF001
    if data is None or hashlib.sha256(data).hexdigest() != item["sha"]:
        return "The picture SirisAI kept couldn't be read back the same."
    return None


async def ready(hub: Hub) -> list[dict[str, Any]]:
    """The photos that may be deleted from Apple Photos, each checked just now."""
    filed = [i for i in load()["items"] if i["state"] == FILED][:MAX_READY]
    gate = asyncio.Semaphore(4)

    async def one(i: dict[str, Any]) -> str | None:
        async with gate:
            return await _held(hub, i)

    held = await asyncio.gather(*(one(i) for i in filed))
    changed = {i["id"]: h for i, h in zip(filed, held) if i.get("held") != h}
    if changed:
        def change(doc: dict[str, Any]) -> None:
            for i in doc["items"]:
                if i["id"] in changed:
                    i["held"] = changed[i["id"]]
        _edit(change)
    return [{"id": i["id"], "apple": i["apple"], "shop": i["shop"], "total": i["total"], "bought": i["bought"], "place": where(i)}
            for i, h in zip(filed, held) if h is None]


def where(item: dict[str, Any]) -> str:
    """'Car logbook', 'Receipts and Things'; with 'already in' when the purchase was there."""
    place = "Car logbook" if item.get("place") == "car" else "Receipts and Things" if item.get("things") else "Receipts"
    return f"Already in {place}" if item.get("already") else place


async def for_phone(hub: Hub, album: bool) -> dict[str, Any]:
    await asyncio.to_thread(seen_phone, album)
    may_go = await ready(hub)
    items = load()["items"]
    return {"on": not off(), "days": LOOK_BACK_DAYS, "have": [i["apple"] for i in items], "ready": may_go,
            "waiting": sum(i["state"] == WAITING for i in items), "filed": [i["apple"] for i in items if i["state"] == FILED]}


def overview() -> dict[str, Any]:
    doc = load()
    shown = sorted((i for i in doc["items"] if i["state"] != NO), key=lambda i: i.get("filed") or i["added"], reverse=True)[:60]
    fields = ("id", "state", "taken", "filed", "shop", "title", "bought", "total", "things", "why", "held", "doc_id", "problem", "deleted_at")
    return {"phone": doc["phone"], "on": not off(), "items": [{**{k: i.get(k) for k in fields}, "where": where(i) if i.get("place") else None} for i in shown],
            "waiting": sum(i["state"] == WAITING for i in doc["items"])}


# -- each night -----------------------------------------------------------------------------------------------------------

def off() -> bool:
    from app import jobs

    return "photo-receipts" in jobs.turned_off()


def enabled() -> bool:
    return os.getenv("SIRISOS_PHOTO_RECEIPTS", "1") not in ("0", "false", "no")


async def loop() -> None:
    from app import jobs
    from app.hub.service import get_hub

    try:
        await asyncio.to_thread(refile)
    except Exception as exc:  # noqa: BLE001 - the nightly job matters more
        logger.warning("Couldn't move earlier car receipts to the car log: %s", exc)
    while True:
        try:
            with jobs.track("photo-receipts"):
                jobs.check_on("photo-receipts")
                await process(get_hub())
        except Exception as exc:  # noqa: BLE001 - keep the loop alive
            logger.warning("Receipts from photos failed: %s", exc)
        await asyncio.sleep(LOOP_SECONDS)


def message(local: datetime) -> dict[str, Any] | None:
    """In the morning: what was filed, once a batch, and whether the photos want a tap. No amounts: it's the lock screen."""
    if not 7 <= local.hour < 22:
        return None
    doc = load()
    if any(i["state"] == WAITING and not i.get("problem") for i in doc["items"]):
        return None  # still reading: one notification, not two
    since = _stamp(local.astimezone(timezone.utc) - timedelta(hours=36))
    fresh = [i for i in doc["items"] if i.get("filed") and i["filed"] >= since and i["state"] in (FILED, DELETED)]
    if not fresh:
        return None
    newest = max(fresh, key=lambda i: i["filed"])
    batch = [i for i in fresh if i["state"] == FILED and not i.get("held")]
    if not batch:
        return None
    shops = list(dict.fromkeys(i["shop"] for i in batch))
    names = ", ".join(shops[:4]) + ("…" if len(shops) > 4 else "")
    ask = "" if doc["phone"].get("album") else f" Tap to delete the photo{'' if len(batch) == 1 else 's'}."
    return {"key": f"photo-receipts:{newest['id']}", "title": f"{len(batch)} receipt{'' if len(batch) == 1 else 's'} filed from your photos", "body": f"{names}.{ask}"[:300]}
