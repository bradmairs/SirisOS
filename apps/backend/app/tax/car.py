"""The car at tax time, by the logbook method (12.33.0).

Brad keeps an ATO logbook: each work trip (to Shepparton, for the GVW secondment) with its start and end odometer. That
gives the share of the car's use that was for work, and that share of the car's running costs (fuel, servicing, parts,
tyres, registration, insurance) is the deduction. The ATO's logbook method, for individuals (checked against ato.gov.au
for 2025-26):

- Business-use percentage = work km / all km driven over the period, from the logbook and odometer readings.
- Claim = that percentage of the car's expenses: fuel and oil, repairs and servicing, parts and tyres, registration,
  insurance, loan interest or lease payments, and decline in value.
- The logbook must cover at least 12 continuous weeks, and is good for five years. Keep the odometer reading at the
  start and end of each year.
- Every expense needs written evidence, except fuel and oil, which can be worked out from odometer records.
- Travel between home and your regular workplace is private. Travel to an alternative or temporary workplace is work.
- The logbook and cents per km methods are alternatives for the same car: use one.

Each year's figures are kept as the year goes (trips, readings and receipts are all dated), so past years stay to look
back on. This is a record-keeper, not tax advice.
"""

from __future__ import annotations

import calendar
import re
import secrets
from datetime import date, datetime, timedelta
from typing import Any

from app.services import json_store
from app.tax.service import amount_in, amount_of, current_fy, fy_label, fy_of

MIN_WEEKS = 12

KINDS: dict[str, dict[str, str]] = {
    "fuel": {"label": "Fuel and oil", "hint": "Petrol, diesel, oil. The only one that can be estimated from the odometer without receipts."},
    "service": {"label": "Servicing and repairs", "hint": "A service, a repair, a mechanic's or dealer's invoice."},
    "parts": {"label": "Parts and tyres", "hint": "Parts, tyres, batteries, wipers, globes, oil filters."},
    "registration": {"label": "Registration", "hint": "VicRoads registration (and the TAC charge in it)."},
    "insurance": {"label": "Insurance", "hint": "Comprehensive or third-party property insurance on the car."},
    "roadside": {"label": "Roadside assistance", "hint": "RACV (or another club's) roadside membership."},
    "loan": {"label": "Loan interest or lease", "hint": "The interest on a car loan (not the repayments of what you borrowed), or lease payments."},
    "other": {"label": "Other running costs", "hint": "Car washes, cleaning, and anything else the car costs to run."},
    "parking": {"label": "Parking and tolls", "hint": "A cost of the car, with no work share. A work trip's is claimed in full, in Tax claims."},
}

# Parking and tolls went in the car log by themselves in 12.110.0 only: Brad had it taken back, so their receipts stay in Receipts
# and Tax claims, and the kind is offered only while the log has one put in by hand. Those are never part of the logbook's deduction:
# the ATO has a work trip's claimed in full, on its own. So they're counted apart, and the same one can be a claim too.
PARKING = "parking"

# Regular costs (12.34.0): insurance by the month, rego by the quarter or year, roadside, a loan. Each counts on its
# own dates: up to today for this year's running figure, and every one to 30 June for the year's estimate.
EVERY = {"week": "Every week", "fortnight": "Every fortnight", "month": "Every month", "quarter": "Every 3 months",
         "half": "Every 6 months", "year": "Every year"}


def _today() -> date:
    return date.today()


def _step(d: date, every: str, n: int) -> date:
    """The n-th date after `d` (0 is d): a month on the same day, or the month's last day if it's shorter."""
    if every in ("week", "fortnight"):
        return d + timedelta(days=n * (7 if every == "week" else 14))
    months = n * {"month": 1, "quarter": 3, "half": 6, "year": 12}[every]
    y, m = divmod(d.month - 1 + months, 12)
    year, month = d.year + y, m + 1
    return date(year, month, min(d.day, calendar.monthrange(year, month)[1]))


def occurrences(r: dict[str, Any], start: date, end: date) -> list[date]:
    """The dates a regular cost falls on between `start` and `end`, both included."""
    first = date.fromisoformat(r["start"])
    last = min(end, date.fromisoformat(r["end"])) if r.get("end") else end
    out, n = [], 0
    while n < 2000:
        d = _step(first, r["every"], n)
        if d > last:
            break
        if d >= start:
            out.append(d)
        n += 1
    return out


def _clean_regular(body: dict[str, Any], old: dict[str, Any] | None = None) -> dict[str, Any]:
    r = dict(old or {})
    for key in ("name", "note"):
        if key in body:
            r[key] = str(body[key] or "").strip()[:200]
    if "kind" in body:
        r["kind"] = str(body["kind"] or "")
    if r.get("kind") not in KINDS:
        r["kind"] = "other"
    if "every" in body:
        r["every"] = str(body["every"] or "")
    if r.get("every") not in EVERY:
        raise ValueError("How often: every week, fortnight, month, 3 months, 6 months or year.")
    if "amount" in body:
        try:
            r["amount"] = round(float(body["amount"]), 2)
        except (TypeError, ValueError):
            raise ValueError("How much each time.") from None
    if not 0 < r.get("amount", 0) < 100_000:
        raise ValueError("How much each time, over $0.")
    if "start" in body or "start" not in r:
        r["start"] = _day(body.get("start"))
    if "end" in body:
        r["end"] = _day(body["end"]) if body["end"] else None
    if r.get("end") and r["end"] < r["start"]:
        raise ValueError("It can't end before it starts.")
    if not r.get("name"):
        r["name"] = KINDS[r["kind"]]["label"]
    return r


def add_regular(body: dict[str, Any]) -> dict[str, Any]:
    doc = load()
    r = _clean_regular(body)
    r["id"] = "reg_" + secrets.token_hex(5)
    doc["regular"].append(r)
    _save(doc)
    return r


def change_regular(regular_id: str, body: dict[str, Any]) -> dict[str, Any]:
    doc = load()
    for i, r in enumerate(doc["regular"]):
        if r["id"] == regular_id:
            doc["regular"][i] = _clean_regular(body, r)
            _save(doc)
            return doc["regular"][i]
    raise KeyError(regular_id)


def remove_regular(regular_id: str) -> None:
    _remove("regular", regular_id)

# Receipts from email that are the car's, by who they're from (sender and title only, so a word in a long email doesn't
# pull in something else). Parking, tolls and fares are not here: they're claimed in full for a work trip, in Tax claims.
GUESS: list[tuple[str, str]] = [
    (r"\bampol\b|\bbp\b|\bshell\b|caltex|7.?eleven|united petroleum|liberty (oil|petroleum)|\bpuma energy\b|metro petroleum|coles express"
     r"|reddy express|\beg (fuel|australia)\b|\bmobil\b|costco fuel|\bunleaded\b|\bdiesel\b|\bfuel\b|\bpetrol\b|\bon the run\b|\botr\b", "fuel"),
    (r"supercheap|repco|autobarn|auto ?one|burson|sparesbox|amayama", "parts"),
    (r"tyrepower|beaurepaires|bob jane|jax tyres|tyreright|tyres? plus|kmart tyre|\btyres?\b", "parts"),
    (r"mechanic|ultra ?tune|midas|mycar|autopro|car service|logbook service|\bservicing\b|motors\b|automotive|auto ?repairs?|smash repairs?|windscreen|auto ?glass|roadworthy|wheel align", "service"),
    (r"vicroads|transport victoria|registration renewal|\brego\b|vehicle registration", "registration"),
    (r"car insurance|motor (vehicle )?insurance|vehicle insurance|comprehensive car|third.party property", "insurance"),
    (r"\bracv\b|roadside|\bnrma\b|\braa\b|\bracq\b", "roadside"),
    (r"car ?wash|carwash|detailing", "other"),
]


def _path():
    return json_store.data_path("SIRISOS_TAX_CAR_PATH", "tax-car.json")


DEFAULT_TAX_RATE = 32.0


def load() -> dict[str, Any]:
    raw = json_store.read(_path(), {})
    doc = raw if isinstance(raw, dict) else {}
    doc.setdefault("trips", [])
    doc.setdefault("readings", [])     # odometer readings that aren't a trip: {"id", "date", "km", "note"}
    doc.setdefault("expenses", [])
    doc.setdefault("not_car", [])      # SirisAI receipt ids that aren't the car's
    doc.setdefault("regular", [])      # 12.34.0: regular costs (insurance by the month, rego...)
    doc.setdefault("opening", {})      # "2027": 81234 (the odometer on 1 July)
    doc.setdefault("defaults", {"destination": "Shepparton", "purpose": "Work trip to Shepparton (GVW secondment)"})
    # 12.34.1: the marginal rate the deduction saves tax at, Medicare levy included. 32 = the 30% bracket ($45,001 to
    # $135,000) and the 2% levy. The deduction comes off taxable income, so it's worth the deduction × this.
    doc.setdefault("tax_rate", DEFAULT_TAX_RATE)
    return doc


def _save(doc: dict[str, Any]) -> None:
    json_store.write(_path(), doc)


def guess_kind(*texts: str) -> str | None:
    hay = " ".join(t or "" for t in texts).lower()
    for pattern, kind in GUESS:
        if re.search(pattern, hay):
            return kind
    return None


def kind_of_receipt(r: dict[str, Any]) -> str | None:
    """What a kept receipt cost the car: by who it's from, or fuel when SirisAI read fuel on it (4.137.7)."""
    return guess_kind(r.get("sender") or "", r.get("title") or "") or ("fuel" if r.get("fuel") is True else None)


def _day(value: Any) -> str:
    text = str(value or "").strip()[:10]
    try:
        date.fromisoformat(text)
    except ValueError:
        raise ValueError("A date like 2026-11-03.") from None
    return text


def _km(value: Any, what: str) -> float:
    try:
        v = round(float(value), 1)
    except (TypeError, ValueError):
        raise ValueError(f"The {what} odometer reading in km.") from None
    if not 0 <= v < 3_000_000:
        raise ValueError(f"The {what} odometer reading in km.")
    return v


# Trips ----------------------------------------------------------------------------------------------------------------

def _clean_trip(body: dict[str, Any], old: dict[str, Any] | None = None) -> dict[str, Any]:
    """A trip by its odometer readings (start and end), or by its km alone (12.33.1: one kept in another logbook,
    like the ATO's myDeductions, whose readings aren't to hand)."""
    t = dict(old or {})
    if "date" in body or "date" not in t:
        t["date"] = _day(body.get("date"))
    for key, what in (("start_km", "start"), ("end_km", "end")):
        if key in body:
            t[key] = None if body[key] in (None, "") else _km(body[key], what)
    for key in ("destination", "purpose", "note"):
        if key in body:
            t[key] = str(body[key] or "").strip()[:200]
    start, end = t.get("start_km"), t.get("end_km")
    if start is not None and end is not None:
        if end <= start:
            raise ValueError("The end reading has to be more than the start.")
        t["km"] = round(end - start, 1)
    elif start is not None or end is not None:
        raise ValueError("Both odometer readings, start and end, or just the km.")
    else:
        t["start_km"] = t["end_km"] = None
        try:
            t["km"] = round(float(body["km"] if "km" in body else t.get("km")), 1)
        except (TypeError, ValueError, KeyError):
            raise ValueError("The start and end odometer readings, or the km.") from None
        if not t["km"] > 0:
            raise ValueError("The km has to be more than 0.")
    if t["km"] > 3000:
        raise ValueError("Over 3,000 km in one trip: check the readings.")
    return t


def add_trip(body: dict[str, Any]) -> dict[str, Any]:
    doc = load()
    trip = _clean_trip(body)
    trip.setdefault("destination", doc["defaults"]["destination"])
    trip.setdefault("purpose", doc["defaults"]["purpose"])
    trip["id"] = "trip_" + secrets.token_hex(5)
    trip["added"] = datetime.now().isoformat(timespec="seconds")  # noqa: DTZ005
    doc["trips"].append(trip)
    # The next trip is filled in like this one.
    doc["defaults"] = {"destination": trip.get("destination") or doc["defaults"]["destination"],
                       "purpose": trip.get("purpose") or doc["defaults"]["purpose"]}
    _save(doc)
    return trip


def change_trip(trip_id: str, body: dict[str, Any]) -> dict[str, Any]:
    doc = load()
    for i, t in enumerate(doc["trips"]):
        if t["id"] == trip_id:
            doc["trips"][i] = _clean_trip(body, t)
            _save(doc)
            return doc["trips"][i]
    raise KeyError(trip_id)


def _remove(key: str, item_id: str) -> None:
    doc = load()
    before = len(doc[key])
    doc[key] = [x for x in doc[key] if x["id"] != item_id]
    if len(doc[key]) == before:
        raise KeyError(item_id)
    _save(doc)


def remove_trip(trip_id: str) -> None:
    _remove("trips", trip_id)


# Importing a logbook (12.33.1) -----------------------------------------------------------------------------------------

MAX_IMPORT = 2000
_MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def _import_day(text: str) -> str:
    """2026-07-01, 01/07/2026 (Australian, day first), 1 July 2026 or 01 Jul 2026."""
    t = text.strip()
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})", t)
    if m:
        y, mo, d = map(int, m.groups())
    else:
        m = re.match(r"^(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})$", t)
        if m:
            d, mo, y = map(int, m.groups())
        else:
            m = re.match(r"^(?:[a-z]+,?\s+)?(\d{1,2})\s+([a-z]{3})[a-z]*\.?,?\s+(\d{4})$", t.lower())
            if not m or m.group(2) not in _MONTHS:
                raise ValueError(f"A date SirisOS can't read: {text!r}.")
            d, mo, y = int(m.group(1)), _MONTHS[m.group(2)], int(m.group(3))
        y += 2000 if y < 100 else 0
    return date(y, mo, d).isoformat()


def _column(headers: list[str], *want: str, without: tuple[str, ...] = ()) -> str | None:
    for h in headers:
        low = h.lower()
        if all(w in low for w in want) and not any(x in low for x in without):
            return h
    return None


def import_trips(text: str) -> dict[str, Any]:
    """Work trips from a CSV: SirisOS's own export, the ATO's myDeductions, or a spreadsheet. The columns are found by
    their names: a date, then start and end odometer readings, or the km (distance); where and why if there. A trip
    already here (the same day and km) is skipped, so importing twice adds nothing."""
    import csv
    import io

    rows = list(csv.reader(io.StringIO((text or "").lstrip("\ufeff"))))
    head_at = next((i for i, r in enumerate(rows[:20]) if any("date" in c.lower() for c in r)), None)
    if head_at is None:
        raise ValueError("No heading row with a Date column.")
    headers = [c.strip() for c in rows[head_at]]
    col = {
        "date": _column(headers, "date"),
        "start": _column(headers, "start") or _column(headers, "odometer", "begin") or _column(headers, "open"),
        "end": _column(headers, "end", without=("start",)) or _column(headers, "finish") or _column(headers, "clos"),
        "km": (_column(headers, "distance") or _column(headers, "km", without=("start", "end", "finish", "odometer"))
               or _column(headers, "kilomet", without=("start", "end", "finish"))),
        "where": _column(headers, "destination") or _column(headers, "where") or _column(headers, "location"),
        "why": _column(headers, "purpose") or _column(headers, "reason") or _column(headers, "description") or _column(headers, "note"),
    }
    if not col["km"] and not (col["start"] and col["end"]):
        raise ValueError("No km (distance) column, and no start and end odometer columns.")

    doc = load()
    have = {(t["date"], round(float(t["km"]), 1)) for t in doc["trips"]}
    added, skipped, problems = 0, 0, []
    body_rows = [r for r in rows[head_at + 1:] if any(c.strip() for c in r)]
    for n, r in enumerate(body_rows[:MAX_IMPORT], start=head_at + 2):
        cell = {h: (r[i].strip() if i < len(r) else "") for i, h in enumerate(headers)}
        get = lambda key: cell.get(col[key], "") if col[key] else ""  # noqa: E731
        try:
            body: dict[str, Any] = {"date": _import_day(get("date"))}
            number = lambda v: float(re.sub(r"[^\d.]", "", v)) if re.search(r"\d", v) else None  # noqa: E731
            start, end, km = number(get("start")), number(get("end")), number(get("km"))
            if start is not None and end is not None:
                body.update(start_km=start, end_km=end)
            else:
                body["km"] = km
            body["destination"] = get("where") or doc["defaults"]["destination"]
            body["purpose"] = get("why") or doc["defaults"]["purpose"]
            trip = _clean_trip(body)
        except (ValueError, TypeError) as exc:
            problems.append(f"Row {n}: {exc}")
            continue
        key = (trip["date"], trip["km"])
        if key in have:
            skipped += 1
            continue
        trip.update(id="trip_" + secrets.token_hex(5), added=datetime.now().isoformat(timespec="seconds"), source="import")  # noqa: DTZ005
        doc["trips"].append(trip)
        have.add(key)
        added += 1
    if added:
        _save(doc)
    return {"added": added, "skipped": skipped, "problems": problems[:20], "too_many": len(body_rows) > MAX_IMPORT}


# Odometer readings ----------------------------------------------------------------------------------------------------

def add_reading(body: dict[str, Any]) -> dict[str, Any]:
    doc = load()
    r = {"id": "odo_" + secrets.token_hex(5), "date": _day(body.get("date")), "km": _km(body.get("km"), "odometer"),
         "note": str(body.get("note") or "").strip()[:200]}
    doc["readings"].append(r)
    _save(doc)
    return r


def change_reading(reading_id: str, body: dict[str, Any]) -> dict[str, Any]:
    """12.42.0: fix a reading's date, km or note."""
    doc = load()
    for r in doc["readings"]:
        if r["id"] == reading_id:
            if "date" in body:
                r["date"] = _day(body.get("date"))
            if "km" in body:
                r["km"] = _km(body.get("km"), "odometer")
            if "note" in body:
                r["note"] = str(body.get("note") or "").strip()[:200]
            _save(doc)
            return r
    raise KeyError(reading_id)


def remove_reading(reading_id: str) -> None:
    _remove("readings", reading_id)


def set_opening(fy: int, km: float | None) -> None:
    doc = load()
    if km is None:
        doc["opening"].pop(str(fy), None)
    else:
        doc["opening"][str(fy)] = _km(km, "opening")
    _save(doc)


def set_tax_rate(rate: Any) -> None:
    """12.34.1: your marginal rate, Medicare levy included (0 to 47)."""
    try:
        value = float(rate)
    except (TypeError, ValueError):
        raise ValueError("The rate is a number, like 32.") from None
    if not 0 <= value <= 47:
        raise ValueError("The rate is between 0 and 47 (45% top bracket and the 2% Medicare levy).")
    doc = load()
    doc["tax_rate"] = round(value, 1)
    _save(doc)


# Expenses -------------------------------------------------------------------------------------------------------------

def _clean_expense(body: dict[str, Any], old: dict[str, Any] | None = None) -> dict[str, Any]:
    e = dict(old or {})
    for key in ("vendor", "description", "note"):
        if key in body:
            e[key] = str(body[key] or "").strip()[:300]
    if "date" in body or "date" not in e:
        e["date"] = _day(body.get("date"))
    if "kind" in body:
        e["kind"] = str(body["kind"] or "")
    if e.get("kind") not in KINDS:
        e["kind"] = "other"
    if "amount" in body:
        e["amount"] = None if body["amount"] in (None, "") else round(float(body["amount"]), 2)
    if "doc_id" in body:
        e["doc_id"] = int(body["doc_id"]) if body["doc_id"] else None
    if "has_receipt" in body:
        e["has_receipt"] = bool(body["has_receipt"])
    if "check" in body:   # 12.34.0: read from an upload, waiting for a look
        e["check"] = bool(body["check"])
    if "read_by" in body:
        e["read_by"] = str(body["read_by"] or "")[:20]
    e.setdefault("has_receipt", bool(e.get("doc_id")))
    amount = e.get("amount")
    if amount is not None and not 0 < amount < 1_000_000:
        raise ValueError("An amount over $0.")
    if amount is None and not e.get("doc_id"):
        raise ValueError("How much it was.")
    if not e.get("vendor") and not e.get("description"):
        raise ValueError("Who it's from or what it was.")
    return e


def add_expense(body: dict[str, Any], source: str | None = None) -> dict[str, Any]:
    doc = load()
    e = _clean_expense(body)
    e["id"] = "car_" + secrets.token_hex(5)
    e["added"] = datetime.now().isoformat(timespec="seconds")  # noqa: DTZ005
    e["source"] = source or ("email" if e.get("doc_id") else "manual")
    doc["expenses"].append(e)
    if e.get("doc_id") in doc["not_car"]:
        doc["not_car"].remove(e["doc_id"])
    _save(doc)
    return e


def change_expense(expense_id: str, body: dict[str, Any]) -> dict[str, Any]:
    doc = load()
    for i, e in enumerate(doc["expenses"]):
        if e["id"] == expense_id:
            doc["expenses"][i] = _clean_expense(body, e)
            _save(doc)
            return doc["expenses"][i]
    raise KeyError(expense_id)


def remove_expense(expense_id: str, not_car: bool = False) -> None:
    """Take one out. `not_car` for one that came from email: it isn't put back next time (it goes to Tax claims to sort)."""
    doc = load()
    gone = next((e for e in doc["expenses"] if e["id"] == expense_id), None)
    if gone is None:
        raise KeyError(expense_id)
    doc["expenses"] = [e for e in doc["expenses"] if e["id"] != expense_id]
    if gone.get("doc_id") and (not_car or gone.get("source") == "auto"):
        doc["not_car"] = sorted(set(doc["not_car"]) | {gone["doc_id"]})
    _save(doc)


def auto_parking() -> list[dict[str, Any]]:
    """The parking 12.110.0 put in by itself, until undo_parking has run."""
    doc = load()
    return [] if doc.get("parking_undone") else [e for e in doc["expenses"] if e["kind"] == PARKING and e.get("source") in ("auto", "photo")]


def undo_parking() -> int:
    """Take those out, once. They're kept aside in the file, in case you'd added something to one. Returns how many."""
    doc = load()
    if doc.get("parking_undone") or not has_parking(doc):
        return 0
    out = auto_parking()
    ids = {e["id"] for e in out}
    doc["expenses"] = [e for e in doc["expenses"] if e["id"] not in ids]
    doc["parking_undone"] = out or True   # so one you put under Parking yourself from here on stays
    _save(doc)
    return len(out)


def has_parking(doc: dict[str, Any]) -> bool:
    return any(e["kind"] == PARKING for e in [*doc["expenses"], *doc["regular"]])


def linked(doc_id: int) -> None:
    """A receipt that's on an entry now, so it isn't one of those put aside."""
    doc = load()
    if doc_id in doc["not_car"]:
        doc["not_car"].remove(doc_id)
        _save(doc)


def take_from_email(receipts: list[dict[str, Any]]) -> int:
    """Car receipts kept from email (fuel, servicing, parts, rego, insurance) join the car's expenses by themselves,
    once each. Returns how many were added."""
    doc = load()
    have = {e.get("doc_id") for e in doc["expenses"] if e.get("doc_id")} | set(doc["not_car"])
    from app.tax import service as tax
    book = tax.load()
    claimed = {c.get("doc_id") for c in book["claims"] if c.get("doc_id")}   # already a Tax claim: left there
    added = filled = 0
    unpriced = {e["doc_id"]: e for e in doc["expenses"] if e.get("doc_id") and e.get("source") == "auto" and e.get("amount") is None and "check" not in e}
    for r in receipts or []:
        rid = r.get("id")
        if rid in unpriced and (found := amount_of(r)):   # 12.102.4: read from the receipt itself since; never one you've looked at
            unpriced[rid].update(amount=found, check=True)
            filled += 1
        if not rid or rid in have or rid in claimed:
            continue
        kind = kind_of_receipt(r)
        if rid in book["not_tax"] and not guess_kind(r.get("sender") or "", r.get("title") or ""):
            continue   # put aside before SirisAI could say it was fuel
        day = str(r.get("added_at") or "")[:10]
        if not kind or not day:
            continue
        try:
            date.fromisoformat(day)
        except ValueError:
            continue
        doc["expenses"].append({
            "id": "car_" + secrets.token_hex(5), "date": day, "vendor": str(r.get("sender") or "")[:300],
            "description": str(r.get("title") or "")[:300], "kind": kind, "amount": amount_of(r),
            "doc_id": rid, "has_receipt": True, "source": "auto", "added": datetime.now().isoformat(timespec="seconds"),  # noqa: DTZ005
            **({"check": True} if amount_of(r) and amount_in(r.get("summary") or "") is None else {}),   # not in its summary: have a look
        })
        have.add(rid)
        added += 1
    if added or filled:
        _save(doc)
    return added


def same_as(e: dict[str, Any]) -> dict[str, Any] | None:
    """An expense already here for the same purchase: the same day and amount (a receipt uploaded that came by email)."""
    if not e.get("amount"):
        return None
    return next((x for x in load()["expenses"] if x.get("id") != e.get("id") and x["date"] == e["date"] and x.get("amount") == e["amount"]), None)


def doc_ids() -> set[int]:
    """Receipts from email the car has, so Tax claims doesn't offer them again. Parking is still offered: a work trip's is a claim."""
    return {e["doc_id"] for e in load()["expenses"] if e.get("doc_id") and e["kind"] != PARKING}


# A year ---------------------------------------------------------------------------------------------------------------

def _readings(doc: dict[str, Any]) -> list[tuple[str, float]]:
    """Every odometer reading, from trips and on their own, oldest first."""
    out = [(r["date"], r["km"]) for r in doc["readings"]]
    for t in doc["trips"]:
        if t.get("start_km") is not None and t.get("end_km") is not None:
            out += [(t["date"], t["start_km"]), (t["date"], t["end_km"])]
    return sorted(out)


def _figures(doc: dict[str, Any], fy: int, held: set[str] | None = None) -> dict[str, Any]:
    if held is None:   # 12.103.0: an entry that looks like one already counted isn't counted again (twice.py)
        from app.tax import twice
        held = twice.held()
    readings = _readings(doc)
    in_year = [km for d, km in readings if fy_of(d) == fy]
    before = [km for d, km in readings if fy_of(d) < fy]
    opening_set = doc["opening"].get(str(fy))
    if opening_set is not None:
        opening, opening_from = float(opening_set), "set"
    elif before:
        opening, opening_from = max(before), "last year"
    elif in_year:
        opening, opening_from = min(in_year), "first reading"
    else:
        opening, opening_from = None, None
    latest = max(in_year) if in_year else None
    latest_day = max((d for d, km in readings if fy_of(d) == fy and km == latest), default=None) if latest is not None else None
    trips = [t for t in doc["trips"] if fy_of(t["date"]) == fy]
    work_km = round(sum(t["km"] for t in trips), 1)
    total_km = round(latest - opening, 1) if latest is not None and opening is not None and latest > opening else 0.0
    total_km = max(total_km, work_km)   # never under the work km logged (a missing reading)
    pct = round(work_km / total_km * 100, 1) if total_km else 0.0

    expenses = sorted((e for e in doc["expenses"] if fy_of(e["date"]) == fy), key=lambda e: e["date"], reverse=True)
    counted = [{"kind": e["kind"], "amount": e["amount"]} for e in expenses if e.get("amount") and e["id"] not in held]
    # Regular costs: those due so far count now; the rest to 30 June make the year's estimate.
    fy_start, fy_end, today = date(fy - 1, 7, 1), date(fy, 6, 30), _today()
    regular, to_come, parking_to_come = [], 0.0, 0.0
    for r in doc["regular"]:
        so_far = occurrences(r, fy_start, min(fy_end, today))
        later = occurrences(r, max(fy_start, today + timedelta(days=1)), fy_end) if today < fy_end else []
        counted += [{"kind": r["kind"], "amount": r["amount"]} for _ in so_far]
        if r["kind"] == PARKING:
            parking_to_come += r["amount"] * len(later)
        else:
            to_come += r["amount"] * len(later)
        if so_far or later:
            regular.append({**r, "times": len(so_far), "so_far": round(r["amount"] * len(so_far), 2), "to_come": len(later),
                            "year_total": round(r["amount"] * (len(so_far) + len(later)), 2)})
    parked = [e["amount"] for e in counted if e["kind"] == PARKING]
    counted = [e for e in counted if e["kind"] != PARKING]   # what the work share is taken of
    spent = round(sum(e["amount"] for e in counted), 2)
    by_kind = []
    for k, v in KINDS.items():
        these = [e for e in counted if e["kind"] == k]
        if these:
            total = round(sum(e["amount"] for e in these), 2)
            by_kind.append({"kind": k, "label": v["label"], "count": len(these), "spent": total, "deduction": round(total * pct / 100, 2)})
    year_estimate = round(spent + to_come, 2)
    rate = float(doc.get("tax_rate", DEFAULT_TAX_RATE))
    days = sorted({t["date"] for t in trips})
    return {
        "fy": fy, "label": fy_label(fy), "opening_km": opening, "opening_from": opening_from, "latest_km": latest,
        "total_km": total_km, "work_km": work_km, "private_km": round(total_km - work_km, 1), "work_pct": pct,
        "trips": len(trips), "work_days": len(days), "first_trip": days[0] if days else None, "last_trip": days[-1] if days else None,
        "spent": spent, "deduction": round(spent * pct / 100, 2), "by_kind": by_kind, "expenses": expenses,
        "parking": {"count": len(parked), "spent": round(sum(parked), 2), "to_come": round(parking_to_come, 2)},
        "regular": regular, "regular_to_come": round(to_come, 2), "year_estimate": year_estimate,
        "deduction_by_june": round(year_estimate * pct / 100, 2),
        # 12.34.1: what the deduction is worth at tax time: the tax it saves at your marginal rate.
        "tax_rate": rate, "tax_back": round(spent * pct / 100 * rate / 100, 2),
        "tax_back_by_june": round(year_estimate * pct / 100 * rate / 100, 2),
        "trip_list": sorted(trips, key=lambda t: (t["date"], t.get("start_km") or 0), reverse=True),
        "no_amount": [e["id"] for e in expenses if not e.get("amount")], "latest_day": latest_day,
        "to_check": [e["id"] for e in expenses if e.get("check")],
        "after_latest": sum(1 for t in trips if latest_day is None or t["date"] > latest_day),
    }


def _checks(f: dict[str, Any], fy: int, cents_km: float) -> list[dict[str, str]]:
    checks: list[dict[str, str]] = []
    if f["work_km"] and (f["opening_km"] is None or f["latest_km"] is None or f["latest_km"] <= (f["opening_km"] or 0)):
        checks.append({"level": "warn", "text": "Work use can't be worked out yet: it needs the odometer on 1 July and a reading since "
                                                "(today's will do). Until then it shows as if every km was for work."})
    elif f["after_latest"]:
        n = f["after_latest"]
        checks.append({"level": "warn", "text": f"{n} work trip{'s are' if n != 1 else ' is'} after your latest odometer reading, so "
                                                "the km driven since isn't counted yet and the work share is too high. Add today's reading."})
    if f["opening_from"] == "first reading":
        checks.append({"level": "warn", "text": "No odometer reading for 1 July: the year is counted from your first trip, so any private "
                                                "driving before it is missing and the work share is too high. Add the 1 July reading."})
    if f["first_trip"] and f["last_trip"]:
        weeks = (date.fromisoformat(f["last_trip"]) - date.fromisoformat(f["first_trip"])).days / 7
        if weeks < MIN_WEEKS:
            checks.append({"level": "info", "text": f"The logbook covers {weeks:.0f} week{'s' if round(weeks) != 1 else ''} so far: the ATO "
                                                    f"needs at least {MIN_WEEKS} continuous weeks, which then holds for five years."})
    if f["no_amount"]:
        n = len(f["no_amount"])
        checks.append({"level": "warn", "text": f"{n} receipt{'s' if n != 1 else ''} from email with no amount found: add {'them' if n != 1 else 'it'} "
                                                "so it counts."})
    both = sorted({r["kind"] for r in f["regular"]} & {e["kind"] for e in f["expenses"] if e.get("amount")} - {PARKING})
    if both:
        names = ", ".join(KINDS[k]["label"].lower() for k in both)
        checks.append({"level": "warn", "text": f"Both a regular cost and receipts for {names}: if the receipts are those same payments, "
                                                "they're counted twice. Remove one or the other."})
    if f["regular_to_come"] and fy == current_fy():
        checks.append({"level": "info", "text": f"Regular costs still to come by 30 June: ${f['regular_to_come']:,.2f}, making about "
                                                f"${f['year_estimate']:,.2f} for the year (a deduction of about ${f['deduction_by_june']:,.2f} at today's work use)."})
    if cents_km and f["spent"]:
        checks.append({"level": "warn", "text": "Tax claims also has work km at 88c a km. The logbook and cents per km methods are "
                                                "alternatives for the same car, so only the higher one is counted in your claims."})
    if f["work_km"] and not f["spent"]:
        checks.append({"level": "info", "text": "No car receipts yet this year: fuel, servicing, parts, rego and insurance from email "
                                                "come in by themselves, or add them here."})
    if f["work_km"]:
        checks.append({"level": "info", "text": "Travel between home and your regular workplace is private. Trips to another workplace, "
                                                "like a secondment site, are work. Keep the logbook with the odometer readings for five years."})
    if fy < current_fy() and f["opening_km"] is not None and f["latest_km"] is not None:
        checks.append({"level": "ok", "text": f"Odometer {f['opening_km']:,.0f} km to {f['latest_km']:,.0f} km for the year."})
    return checks


def year(fy: int) -> dict[str, Any]:
    doc = load()
    from app.tax import service as tax
    from app.tax import twice
    twins = twice.pairs()
    held = {p["held"]["id"] for p in twins}
    f = _figures(doc, fy, held)
    cents_km = float(tax.load()["years"].get(str(fy), {}).get("car_km") or 0)
    years = sorted({fy_of(t["date"]) for t in doc["trips"]} | {fy_of(e["date"]) for e in doc["expenses"]} | {fy_of(r["start"]) for r in doc["regular"]}
                   | {fy_of(r["date"]) for r in doc["readings"]} | {int(k) for k in doc["opening"]} | {fy, current_fy()}, reverse=True)
    history = []
    for y in years:
        g = _figures(doc, y, held) if y != fy else f
        if g["trips"] or g["spent"] or g["parking"]["count"] or y == current_fy():
            history.append({k: g[k] for k in ("fy", "label", "total_km", "work_km", "private_km", "work_pct", "trips", "spent", "deduction", "tax_back")})
    return {**f, "checks": _checks(f, fy, cents_km and not tax.load()["years"].get(str(fy), {}).get("car_other")), "twice": [p for p in twins if fy in (fy_of(p["counted"]["date"]), fy_of(p["held"]["date"]))], "years": years, "history": history, "defaults": doc["defaults"],
            "kinds": [{"id": k, **v} for k, v in KINDS.items() if k != PARKING or has_parking(doc)], "opening_set": doc["opening"].get(str(fy)),
            "every": [{"id": k, "label": v} for k, v in EVERY.items()], "all_regular": doc["regular"],
            "readings": sorted((r for r in doc["readings"] if fy_of(r["date"]) == fy), key=lambda r: r["date"], reverse=True)}


def deduction(fy: int, held: set[str] | None = None) -> dict[str, Any]:
    """For Tax claims' total: the year's car deduction by the logbook method."""
    f = _figures(load(), fy, held)
    return {"work_pct": f["work_pct"], "spent": f["spent"], "deduction": f["deduction"], "work_km": f["work_km"], "total_km": f["total_km"],
            "tax_rate": f["tax_rate"], "tax_back": f["tax_back"]}


def _share(kind: str, amount: float, work_pct: float) -> str:
    return "none: see Tax claims" if kind == PARKING else f"{amount * work_pct / 100:.2f}"


def csv_rows(fy: int) -> list[list[Any]]:
    y = year(fy)
    held = {p["held"]["id"] for p in y["twice"]}
    rows: list[list[Any]] = [[f"Car logbook {y['label']}"],
                             ["Odometer at start", f"{y['opening_km'] or 0:.0f}", "Latest", f"{y['latest_km'] or 0:.0f}"],
                             ["Total km", f"{y['total_km']:g}", "Work km", f"{y['work_km']:g}", "Work use %", f"{y['work_pct']:g}"],
                             [], ["Trips"], ["Date", "Start km", "End km", "Km", "Where", "Why"]]
    for t in sorted(y["trip_list"], key=lambda t: (t["date"], t.get("start_km") or 0)):
        rows.append([t["date"], "" if t.get("start_km") is None else f"{t['start_km']:g}", "" if t.get("end_km") is None else f"{t['end_km']:g}", f"{t['km']:g}", t.get("destination", ""), t.get("purpose", "")])
    rows += [[], ["Expenses"], ["Date", "From", "What", "Kind", "Amount", "Work share", "Receipt"]]
    for e in sorted(y["expenses"], key=lambda e: e["date"]):
        amt = e.get("amount") or 0
        rows.append([e["date"], e.get("vendor", ""), e.get("description", ""), KINDS[e["kind"]]["label"], f"{amt:.2f}",
                     "not counted: looks like another entry" if e["id"] in held else _share(e["kind"], amt, y["work_pct"]), "yes" if e.get("has_receipt") else "no"])
    if y["regular"]:
        rows += [[], ["Regular costs"], ["Name", "Kind", "Each time", "How often", "Times so far", "So far", "Work share"]]
        for r in y["regular"]:
            rows.append([r["name"], KINDS[r["kind"]]["label"], f"{r['amount']:.2f}", EVERY[r["every"]], r["times"], f"{r['so_far']:.2f}",
                         _share(r["kind"], r["so_far"], y["work_pct"])])
    if y["parking"]["count"]:
        rows += [[], ["Parking and tolls", f"{y['parking']['spent']:.2f}", "Not in the total or the deduction: a work trip's is claimed in Tax claims"]]
    rows += [[], ["Total spent", f"{y['spent']:.2f}", "Deduction", f"{y['deduction']:.2f}"],
             ["Marginal rate %", f"{y['tax_rate']:g}", "Likely tax back", f"{y['tax_back']:.2f}"]]
    return rows
