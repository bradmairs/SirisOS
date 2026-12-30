"""The car (12.66): servicing, tyres, rego, fuel use and what it costs a year.

It's built on the logbook Tax already keeps (tax/car.py): the odometer readings, receipts and regular costs. A fill-up
or a service added here goes into the logbook too, as an expense and an odometer reading, so nothing is typed twice and
the tax figures stay right. Any fuel receipt already in the logbook is a fill-up too (NEXT_VERSION), however it came in:
its litres and km can be added to it, and a fill-up you typed can be given its receipt. What's only kept here, in car.json (SIRISOS_CAR_PATH), is what the logbook has no place for:
the litres in each fill, what was done at each service, and how often things are due. Rego is the one in Renewals.

- **Fuel use** is measured from one full tank to the next: the litres put in since, over the km driven. A fill without
  an odometer reading, or one that wasn't to the top, is carried into the next full one. A receipt whose litres
  aren't known leaves out the stretch it's in, rather than making the car look better than it is.
- **The next service** is whichever comes first: the months, or the km at the rate you've been driving. The same for
  rotating the tyres and for a new set.
"""

from __future__ import annotations

import re
import secrets
from datetime import date, datetime, timedelta
from typing import Any

from app.services import json_store
from app.tax import car as logbook

WORK: dict[str, str] = {"service": "Service", "tyres": "New tyres", "rotate": "Tyres rotated", "brakes": "Brakes", "battery": "Battery",
                        "repair": "Repair", "other": "Something else"}
EXPENSE_KIND = {"service": "service", "tyres": "parts", "rotate": "service", "brakes": "service", "battery": "parts", "repair": "service", "other": "other"}
SETTINGS: dict[str, Any] = {"name": "", "service_km": 15000, "service_months": 12, "rotate_km": 10000, "tyre_km": 45000}
SOON_DAYS, SOON_KM = 30, 1000
RATE_DAYS = 180   # the km a day you've been driving, from readings this far back
PUSH_HOUR = 9


def _path():
    return json_store.data_path("SIRISOS_CAR_PATH", "car.json")


def load() -> dict[str, Any]:
    raw = json_store.read(_path(), {})
    doc = raw if isinstance(raw, dict) else {}
    doc.setdefault("fills", {})     # the logbook expense's id -> {"litres", "km", "full"}
    doc.setdefault("work", [])      # {"id", "date", "km", "kind", "what", "expense"}
    doc["settings"] = {**SETTINGS, **(doc.get("settings") or {})}
    doc.setdefault("told", [])
    return doc


def save(doc: dict[str, Any]) -> None:
    json_store.write(_path(), doc)


# -- the odometer ----------------------------------------------------------------------------------------

def _check_km(km: float, on: str, besides: str | None = None) -> None:
    """An odometer never goes backwards: say so rather than spoil the logbook's figures. `besides`: a reading's id that
    this one takes the place of."""
    book = logbook.load()
    readings = logbook._readings({**book, "readings": [r for r in book["readings"] if r["id"] != besides]})  # noqa: SLF001
    before = max((k for d, k in readings if d < on), default=None)
    after = min((k for d, k in readings if d > on), default=None)
    if before is not None and km < before:
        raise ValueError(f"The odometer was already at {before:,.0f} km before then.")
    if after is not None and km > after:
        raise ValueError(f"The odometer was only at {after:,.0f} km after then.")


def km_a_day(readings: list[tuple[str, float]], today: date) -> float | None:
    since = (today - timedelta(days=RATE_DAYS)).isoformat()
    recent = [r for r in readings if since <= r[0] <= today.isoformat()]
    if len(recent) < 2:
        recent = [r for r in readings if r[0] <= today.isoformat()][-2:]
    if len(recent) < 2:
        return None
    days = (date.fromisoformat(recent[-1][0]) - date.fromisoformat(recent[0][0])).days
    km = recent[-1][1] - recent[0][1]
    return km / days if days >= 14 and km > 0 else None


# -- fuel ------------------------------------------------------------------------------------------------

def _receipt(expense: dict[str, Any] | None) -> dict[str, Any]:
    """The kept receipt behind a fill-up or a service, so its row can open it (12.102.5). Only when there is one."""
    return {"doc_id": expense["doc_id"]} if expense and expense.get("doc_id") else {}


BARE: dict[str, Any] = {"litres": None, "km": None, "full": True}   # a fuel receipt nothing's been added to yet


def fuel(doc: dict[str, Any], expenses: list[dict[str, Any]], twins: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Every fuel entry in the logbook. One that looks like another already here (`twins`, tax/twice.py) isn't listed
    again: the one that counts says which it is (`maybe`), so its receipt can be put with it."""
    waiting = {p["held"]["id"]: p for p in twins or [] if p["held"]["where"] == "car"}
    maybe = {p["counted"]["id"]: p["held"] for p in waiting.values() if p["held"]["doc_id"] and not p["counted"]["doc_id"] and p["held"]["id"] not in doc["fills"]}
    fills = [{"id": e["id"], "date": e["date"], "amount": e.get("amount"), "where": e.get("vendor") or e.get("description") or "",
              **{k: doc["fills"].get(e["id"], BARE).get(k) for k in ("litres", "km", "full")}, **_receipt(e),
              **({"maybe": {k: maybe[e["id"]][k] for k in ("id", "date", "vendor", "doc_id")}} if e["id"] in maybe else {})}
             for e in expenses if e.get("kind") == "fuel" and (e["id"] in doc["fills"] or e["id"] not in waiting)]
    fills.sort(key=lambda f: (f["date"], f["km"] or 0))
    start: dict[str, Any] | None = None
    litres, known = 0.0, True
    tanks = []
    for f in fills:
        f["per_100"] = None
        f["price"] = round(f["amount"] / f["litres"], 3) if f.get("amount") and f.get("litres") else None
        litres += f["litres"] or 0
        known = known and bool(f["litres"])
        if f["full"] and f["km"] is not None:
            if start and f["km"] > start["km"] and known:
                f["per_100"] = round(litres / (f["km"] - start["km"]) * 100, 1)
                tanks.append((f["date"], litres, f["km"] - start["km"]))
            start, litres, known = f, 0.0, True
    def use(rows: list[tuple[str, float, float]]) -> float | None:
        return round(sum(r[1] for r in rows) / sum(r[2] for r in rows) * 100, 1) if rows else None
    priced = [f for f in fills if f["price"]]
    return {"fills": fills[::-1], "per_100": use(tanks), "recent_per_100": use(tanks[-5:]), "tanks": len(tanks),
            "price": priced[-1]["price"] if priced else None}


# -- what's due ------------------------------------------------------------------------------------------

def _due(label: str, last: dict[str, Any] | None, every_km: float | None, months: int | None, now_km: float | None, rate: float | None,
         today: date) -> dict[str, Any]:
    out: dict[str, Any] = {"label": label, "last": last["date"] if last else None, "last_km": last.get("km") if last else None, "on": None, "at_km": None,
                           "km_left": None, "days_left": None, "state": "unknown"}
    if not last:
        return out
    dates = []
    if months:
        dates.append(logbook._step(date.fromisoformat(last["date"]), "month", months))  # noqa: SLF001
    if every_km and last.get("km") is not None:
        out["at_km"] = last["km"] + every_km
        if now_km is not None:
            out["km_left"] = round(out["at_km"] - now_km)
            if rate:
                dates.append(today + timedelta(days=min(3650, round(out["km_left"] / rate))))
    if dates:
        out["on"] = min(dates).isoformat()
        out["days_left"] = (min(dates) - today).days
    if not dates and out["km_left"] is None:
        return out
    late = (out["days_left"] is not None and out["days_left"] < 0) or (out["km_left"] is not None and out["km_left"] < 0)
    soon = (out["days_left"] is not None and out["days_left"] <= SOON_DAYS) or (out["km_left"] is not None and out["km_left"] <= SOON_KM)
    out["state"] = "overdue" if late else "soon" if soon else "fine"
    return out


def due(doc: dict[str, Any], readings: list[tuple[str, float]], today: date) -> list[dict[str, Any]]:
    now_km = max((k for _, k in readings), default=None)
    rate = km_a_day(readings, today)
    s = doc["settings"]

    def last(*kinds: str) -> dict[str, Any] | None:
        return max((w for w in doc["work"] if w["kind"] in kinds), key=lambda w: (w["date"], w.get("km") or 0), default=None)

    return [{"kind": "service", **_due("Service", last("service"), s["service_km"], s["service_months"], now_km, rate, today)},
            {"kind": "rotate", **_due("Rotate the tyres", last("rotate", "tyres"), s["rotate_km"], None, now_km, rate, today)},
            {"kind": "tyres", **_due("New tyres", last("tyres"), s["tyre_km"], None, now_km, rate, today)}]


def rego(today: date) -> dict[str, Any] | None:
    from app.renewals import service as renewals

    found = [r for r in renewals.listing(today) if r["kind"] == "rego"]
    if not found:
        return None
    r = next((x for x in found if x["days_left"] >= 0), found[-1])
    return {"id": r["id"], "name": r["name"], "expires": r["expires"], "days_left": r["days_left"],
            "state": "overdue" if r["days_left"] < 0 else "soon" if r["days_left"] <= SOON_DAYS else "fine"}


# -- costs -----------------------------------------------------------------------------------------------

def costs(book: dict[str, Any], today: date) -> dict[str, Any]:
    """What it cost each calendar year, and over the last 12 months, by kind, with cents a km."""
    from app.tax import twice
    held = twice.held()
    paid = [(e["date"], e["kind"], float(e["amount"])) for e in book["expenses"] if e.get("amount") and e["id"] not in held]
    first = min([p[0] for p in paid] + [r["start"] for r in book["regular"]], default=today.isoformat())
    for r in book["regular"]:
        paid += [(d.isoformat(), r["kind"], float(r["amount"])) for d in logbook.occurrences(r, date.fromisoformat(r["start"]), today)]
    readings = logbook._readings(book)  # noqa: SLF001

    def span(start: date, end: date) -> dict[str, Any]:
        a, b = start.isoformat(), end.isoformat()
        by: dict[str, float] = {}
        for d, kind, amount in paid:
            if a <= d <= b:
                by[kind] = by.get(kind, 0.0) + amount
        total = sum(by.values())
        inside = [k for d, k in readings if a <= d <= b]
        opening = max((k for d, k in readings if d < a), default=None)
        km = (max(inside) - (opening if opening is not None else min(inside))) if inside else 0
        return {"total": round(total, 2), "km": round(km), "cents_km": round(total / km * 100, 1) if km >= 500 and total else None,
                "by_kind": [{"kind": k, "label": logbook.KINDS[k]["label"], "amount": round(v, 2)} for k, v in sorted(by.items(), key=lambda x: -x[1])]}

    years = [{"year": y, **span(date(y, 1, 1), min(date(y, 12, 31), today))} for y in range(today.year, max(int(first[:4]), today.year - 9) - 1, -1)]
    return {"last_12": span(today - timedelta(days=364), today), "years": years}


def overview(today: date) -> dict[str, Any]:
    doc, book = load(), logbook.load()
    readings = [r for r in logbook._readings(book) if r[0] <= today.isoformat()]  # noqa: SLF001
    latest = max(readings, key=lambda r: r[1], default=None)
    from app.tax import twice
    paid = {e["id"]: e for e in book["expenses"]}
    rate = km_a_day(readings, today)
    return {"today": today.isoformat(), "settings": doc["settings"], "odometer": {"km": latest[1], "date": latest[0]} if latest else None,
            "km_a_year": round(rate * 365) if rate else None, "due": due(doc, readings, today), "rego": rego(today),
            "fuel": fuel(doc, book["expenses"], twice.pairs()), "costs": costs(book, today),
            "work": [{**w, "label": WORK.get(w["kind"], w["kind"]), "amount": paid.get(w.get("expense") or "", {}).get("amount"), **_receipt(paid.get(w.get("expense") or ""))}
                     for w in sorted(doc["work"], key=lambda w: w["date"], reverse=True)],
            "kinds": [{"id": k, "label": v} for k, v in WORK.items()]}


# -- changes ---------------------------------------------------------------------------------------------

def _reading(km: float | None, on: str, note: str) -> None:
    if km is not None and (on, km) not in logbook._readings(logbook.load()):  # noqa: SLF001
        logbook.add_reading({"date": on, "km": km, "note": note})


def _own_reading(book: dict[str, Any], km: float | None, on: str, note: str) -> str | None:
    """The reading that came with something, if it's still as it was added. A day or two out is still it: two entries
    for one purchase, made one, can have had different dates."""
    near = [r for r in book["readings"] if r["km"] == km and r.get("note") == note
            and abs((date.fromisoformat(r["date"]) - date.fromisoformat(on)).days) <= 3] if km is not None else []
    return min(near, key=lambda r: r["date"] != on)["id"] if near else None


def _drop_reading(km: float | None, on: str, note: str) -> None:
    own = _own_reading(logbook.load(), km, on, note)
    if own:
        logbook.remove_reading(own)


def _litres_text(litres: float) -> str:
    return f"{litres:g} L"


def _with_receipt(doc_id: int, besides: str | None = None) -> dict[str, Any] | None:
    """The fuel entry a kept receipt is already on, when nothing has been added to it: it can become part of a fill-up.
    None when the receipt isn't on anything."""
    from app.tax import service as tax

    if any(c.get("doc_id") == doc_id for c in tax.load()["claims"]):
        raise ValueError("That receipt is on a claim in Tax claims. Move it to the car log there first.")
    e = next((x for x in logbook.load()["expenses"] if x.get("doc_id") == doc_id and x["id"] != besides), None)
    if e and (e["kind"] != "fuel" or e["id"] in load()["fills"]):
        raise ValueError("That receipt is already on another entry.")
    return e


def add_fill(on: str, litres: float | None = None, amount: float | None = None, km: float | None = None, full: bool = True, where: str = "",
             doc_id: int | None = None) -> dict[str, Any]:
    """A fill-up, with whatever's known: its receipt, its litres, the odometer. One whose receipt is already in the
    logbook (from email, say) goes on that entry, so it's one cost."""
    if doc_id and (there := _with_receipt(doc_id)):
        return change_fill(there["id"], {"date": on, "litres": litres, "km": km, "full": full, **({"amount": amount} if amount else {}),
                                         **({"where": where} if where.strip() else {})})
    if km is not None:
        _check_km(km, on)
    e = logbook.add_expense({"date": on, "kind": "fuel", "amount": amount, "vendor": where.strip() or "Fuel", "description": _litres_text(litres) if litres else "",
                             **({"doc_id": doc_id} if doc_id else {})}, source="manual")
    _reading(km, on, "Fuel")
    _keep_fill(e["id"], {"litres": litres, "km": km, "full": full})
    return e


def _keep_fill(expense_id: str, fill: dict[str, Any]) -> None:
    doc = load()
    if fill["litres"] is None and fill["km"] is None:
        doc["fills"].pop(expense_id, None)
    else:
        doc["fills"][expense_id] = fill
    save(doc)


def change_fill(expense_id: str, changes: dict[str, Any]) -> dict[str, Any]:
    """Any fuel entry in the logbook, however it came in: `litres`, `km`, `full`, `date`, `amount`, `where` and
    `doc_id` (its receipt; null takes it off). Only what's given changes."""
    book = logbook.load()
    e = next((x for x in book["expenses"] if x["id"] == expense_id and x["kind"] == "fuel"), None)
    if e is None:
        raise KeyError(expense_id)
    old = load()["fills"].get(expense_id, BARE)
    new = {**old, **{k: changes[k] for k in ("litres", "km", "full") if k in changes}}
    on = changes.get("date") or e["date"]
    moved = new["km"] != old["km"] or on != e["date"]
    own = _own_reading(book, old["km"], e["date"], "Fuel")
    if new["km"] is not None and moved:
        _check_km(new["km"], on, own)
    patch: dict[str, Any] = {k: changes[k] for k in ("date", "amount") if k in changes}
    if changes.get("where"):
        patch["vendor"] = changes["where"]
    if e.get("check") and changes.get("amount") and changes["amount"] != e.get("amount"):   # km alone doesn't say the price is right
        patch["check"] = False
    if re.fullmatch(r"[\d.]+ L|", e.get("description") or ""):   # ours, not a receipt's own words
        patch["description"] = _litres_text(new["litres"]) if new["litres"] else ""
        if not (patch.get("vendor") or e.get("vendor")):
            patch["vendor"] = "Fuel"
    spare = None
    if "doc_id" in changes and changes["doc_id"] != e.get("doc_id"):
        spare = _with_receipt(changes["doc_id"], expense_id) if changes["doc_id"] else None
        patch.update(doc_id=changes["doc_id"], has_receipt=bool(changes["doc_id"]))
    e = logbook.change_expense(expense_id, patch)
    if spare:   # the entry the receipt came in on: it's this one now, not a second cost
        logbook.remove_expense(spare["id"])
        logbook.linked(changes["doc_id"])
    if moved:
        if own:
            logbook.remove_reading(own)
        _reading(new["km"], on, "Fuel")
    _keep_fill(expense_id, new)
    return e


def remove_fill(expense_id: str) -> None:
    e = next((x for x in logbook.load()["expenses"] if x["id"] == expense_id and x["kind"] == "fuel"), None)
    if e is None and expense_id not in load()["fills"]:
        raise KeyError(expense_id)
    if e:
        logbook.remove_expense(expense_id, not_car=True)   # its receipt doesn't come back by itself
    forget(expense_id, e["date"] if e else None)


def forget(expense_id: str, on: str | None) -> None:
    """What's kept here with a logbook entry that's gone, and the reading it brought."""
    doc = load()
    gone = doc["fills"].pop(expense_id, None)
    if gone is None:
        return
    if on:
        _drop_reading(gone.get("km"), on, "Fuel")
    save(doc)


def moved(expense_id: str, was: str, now: str) -> None:
    """A fill-up's date was changed in the logbook: its reading goes with it."""
    km = load()["fills"].get(expense_id, BARE)["km"]
    own = _own_reading(logbook.load(), km, was, "Fuel") if was != now else None
    if own:
        logbook.change_reading(own, {"date": now})


def add_work(on: str, kind: str, km: float | None = None, what: str = "", amount: float | None = None, where: str = "") -> dict[str, Any]:
    if kind not in WORK:
        raise ValueError("Say what was done.")
    if km is not None:
        _check_km(km, on)
    expense = None
    if amount:
        expense = logbook.add_expense({"date": on, "kind": EXPENSE_KIND[kind], "amount": amount, "vendor": where.strip() or WORK[kind],
                                       "description": what.strip() or WORK[kind]})["id"]
    _reading(km, on, WORK[kind])
    doc = load()
    w = {"id": "work_" + secrets.token_hex(5), "date": on, "km": km, "kind": kind, "what": what.strip()[:300], "where": where.strip()[:120], "expense": expense}
    doc["work"].append(w)
    save(doc)
    return w


def remove_work(work_id: str) -> None:
    """It, and the expense and reading that were added with it."""
    doc = load()
    gone = next((w for w in doc["work"] if w["id"] == work_id), None)
    if gone is None:
        raise KeyError(work_id)
    if gone.get("expense"):
        try:
            logbook.remove_expense(gone["expense"])
        except KeyError:
            pass  # taken out of the logbook already
    _drop_reading(gone.get("km"), gone["date"], WORK.get(gone["kind"], ""))
    doc["work"] = [w for w in doc["work"] if w["id"] != work_id]
    save(doc)


def change_settings(body: dict[str, Any]) -> dict[str, Any]:
    doc = load()
    doc["settings"].update({k: v for k, v in body.items() if k in SETTINGS})
    save(doc)
    return doc["settings"]


def push_messages(local: datetime) -> list[dict[str, Any]]:
    """Once when a service (or the tyres) is coming up, and once when it's overdue. Rego is reminded of by Renewals."""
    if local.hour < PUSH_HOUR:
        return []
    doc = load()
    if not doc["work"]:
        return []
    readings = [r for r in logbook._readings(logbook.load()) if r[0] <= local.date().isoformat()]  # noqa: SLF001
    out = []
    for d in due(doc, readings, local.date()):
        if d["state"] not in ("soon", "overdue"):
            continue
        key = f"car:{d['kind']}:{d['last']}:{d['state']}"
        if key in doc["told"]:
            continue
        doc["told"] = [*doc["told"], key][-40:]
        when = f"by {date.fromisoformat(d['on']):%-d %B}" if d["on"] else ""
        at = f"at {d['at_km']:,.0f} km" if d["at_km"] else ""
        out.append({"key": key, "topic": "home", "title": f"Car: {d['label'].lower()} {'overdue' if d['state'] == 'overdue' else 'coming up'}",
                    "body": (("It was due " if d["state"] == "overdue" else "Due ") + " or ".join(x for x in (when, at) if x) + "."), "url": "/car", "urgency": "normal"})
    if out:
        save(doc)
    return out
