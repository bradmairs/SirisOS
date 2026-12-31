"""The same purchase in twice: once in Tax claims and once in the car logbook, or two times in the logbook (12.103.0).

One fill-up can get in by more than one way: an email, a photo of the docket, typed in on the Car page, claimed by hand.
Two entries look like one purchase when the amount is the same to the cent, the days are close, and they're for the same
sort of thing. Until you say which it is, the pair **counts once**: the first is counted, the other is held and shown
beside it. Nothing is removed until you say so, and two that really were separate purchases both count once you do.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from app.services import json_store
from app.tax import car
from app.tax import service as tax

NEAR_DAYS = 3
_PLAIN = {"the", "and", "pty", "ltd", "from", "for", "receipt", "invoice", "tax", "order", "your", "payment", "australia", "shop", "store"}


def _words(e: dict[str, Any]) -> set[str]:
    return {w for w in re.findall(r"[a-z]{3,}", f"{e.get('vendor') or ''} {e.get('description') or ''}".lower())} - _PLAIN


def _garage() -> set[str]:
    """Logbook entries the Car page has more about (litres, what was done): the ones to keep."""
    from app import car as garage

    doc = garage.load()
    return set(doc["fills"]) | {w["expense"] for w in doc["work"] if w.get("expense")}


def _entries() -> list[dict[str, Any]]:
    rich = _garage()
    cars = [{**e, "where": "car"} for e in car.load()["expenses"] if e.get("amount")]
    cars.sort(key=lambda e: (e["id"] not in rich, str(e.get("added") or "")))
    claims = [{**c, "where": "claims", "kind": car.guess_kind(c.get("vendor", ""), c.get("description", ""))}
              for c in tax.load()["claims"] if not c.get("reimbursed")]
    return cars + claims


def _alike(a: dict[str, Any], b: dict[str, Any]) -> bool:
    for x, y in ((a, b), (b, a)):   # parking in the car log takes nothing off your tax, so claiming it too isn't twice
        if x.get("where") == "car" and x.get("kind") == car.PARKING and y.get("where") == "claims":
            return False
    if a.get("doc_id") and a.get("doc_id") == b.get("doc_id"):
        return True   # one receipt, whatever was changed since
    if a["amount"] != b["amount"] or abs((date.fromisoformat(a["date"]) - date.fromisoformat(b["date"])).days) > NEAR_DAYS:
        return False
    if car.PARKING in (a.get("kind"), b.get("kind")) and a["date"] != b["date"]:
        return False   # the same car park charges the same each day
    return bool(a.get("kind") and a.get("kind") == b.get("kind")) or bool(_words(a) & _words(b))


def pairs() -> list[dict[str, Any]]:
    """Each entry that isn't counted, with the one that is. Two claims are never paired: only the car is in two places."""
    apart = {tuple(p) for p in tax.load().get("apart") or []}
    counted: list[dict[str, Any]] = []
    out = []
    for e in _entries():
        twin = next((k for k in counted if k["where"] == "car" and tuple(sorted((k["id"], e["id"]))) not in apart and _alike(k, e)), None)
        if twin is None:
            counted.append(e)
            continue
        out.append({"counted": _show(twin), "held": _show(e), "same_receipt": bool(e.get("doc_id") and e["doc_id"] == twin.get("doc_id"))})
    return out


def _show(e: dict[str, Any]) -> dict[str, Any]:
    return {**{k: e.get(k) for k in ("id", "where", "date", "vendor", "description", "amount")}, "doc_id": e.get("doc_id")}


def held() -> set[str]:
    return {p["held"]["id"] for p in pairs()}


def of_year(fy: int) -> list[dict[str, Any]]:
    return [p for p in pairs() if fy in (tax.fy_of(p["counted"]["date"]), tax.fy_of(p["held"]["date"]))]


def like(amount: float | None, day: str, vendor: str, description: str, kind: str | None) -> dict[str, Any] | None:
    """A car entry already there that a receipt still to sort may be the same purchase as."""
    if not amount:
        return None
    e = {"amount": amount, "date": day, "vendor": vendor, "description": description, "kind": kind}
    return next((_show(x) for x in _entries() if x["where"] == "car" and _alike(x, e)), None)


def settle(keep: str, other: str, same: bool) -> None:
    """What you said about a pair: two purchases (both count from now on), or one (`keep` stays, with the receipt, and
    `other` goes; its receipt isn't offered again)."""
    with json_store.scope():
        found = {e["id"]: e for e in _entries()}
        if keep not in found or other not in found or keep == other:
            raise KeyError(other)
        a, b = found[keep], found[other]
        if not _alike(a, b):
            raise ValueError("Those two don't look like the same purchase any more. Reload the page.")
        if not same:
            if a.get("doc_id") and a["doc_id"] == b.get("doc_id"):
                raise ValueError("Both have the very same receipt, so only one can count.")
            doc = tax.load()
            doc["apart"] = [*(doc.get("apart") or []), sorted((keep, other))]
            tax._save(doc)  # noqa: SLF001
            return
        if b["where"] == "car":
            _drop_from_garage(other, keep if a["where"] == "car" else None)
            car.remove_expense(other)
        else:
            tax.remove(other)
        if b.get("doc_id") and not a.get("doc_id"):
            (car.change_expense if a["where"] == "car" else tax.change)(keep, {"doc_id": b["doc_id"], "has_receipt": True})
        elif b.get("doc_id") and b["doc_id"] != a["doc_id"]:   # a second receipt for it: not a cost, and not one to sort
            tax.not_tax(b["doc_id"])
            _put_aside(b["doc_id"])


def _put_aside(doc_id: int) -> None:
    book = car.load()
    book["not_car"] = sorted(set(book["not_car"]) | {doc_id})
    car._save(book)  # noqa: SLF001


def _drop_from_garage(expense_id: str, instead: str | None) -> None:
    """What the Car page kept with an entry that goes moves to the one that stays, unless that one has its own."""
    from app import car as garage

    doc = garage.load()
    fill = doc["fills"].pop(expense_id, None)
    if fill and instead:
        own = doc["fills"].get(instead, {})
        doc["fills"][instead] = {**fill, **{k: v for k, v in own.items() if v is not None}}
    for w in doc["work"]:
        if w.get("expense") == expense_id:
            w["expense"] = instead
    garage.save(doc)


def to_car(claim_id: str) -> dict[str, Any]:
    """A claim that's really a cost of running the car, moved to the logbook when you say so."""
    with json_store.scope():
        c = next((c for c in tax.load()["claims"] if c["id"] == claim_id), None)
        if c is None:
            raise KeyError(claim_id)
        e = car.add_expense({"date": c["date"], "vendor": c.get("vendor", ""), "description": c.get("description", ""), "note": c.get("note", ""),
                             "kind": car.guess_kind(c.get("vendor", ""), c.get("description", "")) or "other", "amount": c["amount"],
                             "doc_id": c.get("doc_id"), "has_receipt": c.get("has_receipt")})
        tax.remove(claim_id)
        return e


def receipts_for(expenses: list[dict[str, Any]], receipts: list[dict[str, Any]]) -> dict[str, int]:
    """Entries with no receipt linked whose receipt is kept all the same: {entry: receipt}. Only when just one fits."""
    used = {e["doc_id"] for e in expenses if e.get("doc_id")} | {c["doc_id"] for c in tax.load()["claims"] if c.get("doc_id")}
    free = [{"id": r["id"], "amount": tax.amount_of(r), "date": str(r.get("added_at") or "")[:10], "vendor": r.get("sender"), "description": r.get("title"),
             "kind": car.kind_of_receipt(r)} for r in receipts or [] if r.get("id") and r["id"] not in used and r.get("added_at")]
    out = {}
    for e in expenses:
        if e.get("doc_id") or not e.get("amount"):
            continue
        fits = [r["id"] for r in free if r["amount"] and _alike({**r, "doc_id": None}, e)]
        if len(fits) == 1:
            out[e["id"]] = fits[0]
    return out
