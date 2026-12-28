"""What the home costs to run (12.66): power, gas, water and internet, month by month against last year.

Where each figure comes from, in this order:

- **your bank**: payments already in Budget whose shop is a power, gas, water or internet company. A company SirisOS
  isn't sure of (one that sells both power and gas, or a phone company) is asked about; your answer is kept for it.
- **by hand**: a bill you add, with the days it covers if you want it spread over them.
- **email**: a bill SirisAI found, only when no payment or bill of the same amount is there within 45 days of it, so a
  bill and its payment never count twice.

A payment counts in the month it was paid; a bill with its days is shared between the months it covers. Refunds aren't
counted. Kept in running-costs.json (SIRISOS_RUNNING_COSTS_PATH).
"""

from __future__ import annotations

import re
import secrets
from datetime import date, timedelta
from typing import Any

from app.services import json_store

KINDS: dict[str, str] = {"power": "Power", "gas": "Gas", "water": "Water", "internet": "Internet"}
SAME_BILL_DAYS = 45

SURE: list[tuple[str, str]] = [
    (r"\b(aussie broadband|superloop|tpg|iinet|internode|launtel|leaptel|tangerine|exetel|mate communicate|starlink|dodo internet|buddy telco)\b", "internet"),
    (r"\b(yarra valley water|south east water|greater western water|city west water|western water|goulburn valley water|gippsland water|barwon water"
     r"|coliban water|north east water|central highlands water|east gippsland water|westernport water|wannon water|sydney water|hunter water"
     r"|urban utilities|unitywater|sa water|icon water|taswater|water corporation)\b", "water"),
    (r"\b(powershop|red energy|amber electric|globird|momentum energy|ovo energy|tango energy|powerdirect|diamond energy|electricity)\b", "power"),
    (r"\b(elgas|kleenheat|origin lpg|supagas|natural gas|gas bill)\b", "gas"),
]
# Sells more than one of them, or sells phones too: a guess, and it asks.
ASK: list[tuple[str, str]] = [
    (r"\b(agl|origin energy|origin|energy ?australia|alinta|simply energy|engie|lumo|dodo|sumo|nectr|kogan energy|1st energy|covau|energy locals|energy)\b", "power"),
    (r"\b(telstra|optus|vodafone|belong|internet|broadband|nbn)\b", "internet"),
]


def _path():
    return json_store.data_path("SIRISOS_RUNNING_COSTS_PATH", "running-costs.json")


def load() -> dict[str, Any]:
    raw = json_store.read(_path(), {})
    doc = raw if isinstance(raw, dict) else {}
    doc.setdefault("bills", [])      # added by hand
    doc.setdefault("companies", {})  # "agl energy": "power" | "gas" | "water" | "internet" | "none"
    return doc


def save(doc: dict[str, Any]) -> None:
    json_store.write(_path(), doc)


def guess(text: str) -> tuple[str | None, bool]:
    """(kind, sure) for a payment's description."""
    low = text.lower()
    for sure, table in ((True, SURE), (False, ASK)):
        for pattern, kind in table:
            if re.search(pattern, low):
                return kind, sure
    return None, False


def _spread(amount: float, start: date, end: date) -> dict[str, float]:
    """A bill's amount over the months it covers, by days."""
    days = (end - start).days + 1
    out: dict[str, float] = {}
    for i in range(days):
        m = (start + timedelta(days=i)).isoformat()[:7]
        out[m] = out.get(m, 0.0) + amount / days
    return out


def _bank(companies: dict[str, str]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Payments that are running costs, and the companies to ask about."""
    from app.budget import actuals

    found: list[dict[str, Any]] = []
    asking: dict[str, dict[str, Any]] = {}
    kinds: dict[str, tuple[str, str | None, bool]] = {}  # each description is only looked at once
    for t in actuals.load()["transactions"]:
        if t.get("ignored") or t["amount"] >= 0:
            continue
        text = t.get("description") or ""
        if text not in kinds:
            kinds[text] = (actuals.merchant(text), *guess(text))
        who, kind, sure = kinds[text]
        said = companies.get(who)
        if said == "none" or not (said or kind):
            continue
        row = {"id": t["id"], "date": t["date"], "amount": round(-t["amount"], 2), "name": text, "company": who,
               "kind": said or kind, "from": "bank", "sure": bool(said) or sure}
        found.append(row)
        if not row["sure"]:
            a = asking.setdefault(who, {"company": who, "name": text, "guess": kind, "count": 0, "total": 0.0, "latest": ""})
            a["count"] += 1
            a["total"] = round(a["total"] + row["amount"], 2)
            a["latest"] = max(a["latest"], t["date"])
    return found, sorted(asking.values(), key=lambda a: -a["total"])


def _email(bills: list[dict[str, Any]] | None, have: list[dict[str, Any]], companies: dict[str, str]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for b in bills or []:
        day = str(b.get("due_date") or b.get("sent_at") or "")[:10]
        amount = b.get("amount")
        if b.get("kind") != "bill_due" or b.get("status") == "ignored" or not amount or not day:
            continue
        name = b.get("service") or b.get("subject") or ""
        kind = companies.get(name.lower()) or guess(f"{name} {b.get('subject') or ''}")[0]
        if not kind or kind == "none":
            continue
        try:
            on = date.fromisoformat(day)
        except ValueError:
            continue
        if any(abs(h["amount"] - amount) < 0.01 and abs((date.fromisoformat(h["date"]) - on).days) <= SAME_BILL_DAYS for h in [*have, *out]):
            continue
        out.append({"id": f"email-{b.get('id')}", "date": day, "amount": round(float(amount), 2), "name": name, "company": name.lower(), "kind": kind,
                    "from": "email", "sure": True})
    return out


def _same_day(year: int, today: date) -> date:
    return today.replace(year=year, day=28) if (today.month, today.day) == (2, 29) else today.replace(year=year)


def overview(today: date, email_bills: list[dict[str, Any]] | None = None, year: int | None = None) -> dict[str, Any]:
    """`year` against the one before, a month at a time. This year so far is held against last year to the same day."""
    from app.power import service as power

    year = year or today.year
    doc = load()
    bank, asking = _bank(doc["companies"])
    hand = [{**b, "from": "hand", "sure": True, "company": ""} for b in doc["bills"]]
    rows = [*bank, *hand]
    rows += _email(email_bills, rows, doc["companies"])

    upto = _same_day(year - 1, today) if year == today.year else date(year - 1, 12, 31)
    by: dict[str, dict[str, float]] = {k: {} for k in KINDS}
    last_so_far = dict.fromkeys(KINDS, 0.0)
    for r in rows:
        if r.get("start") and r.get("end"):
            start, end = date.fromisoformat(r["start"]), date.fromisoformat(r["end"])
            shares = _spread(r["amount"], start, end)
            days = (end - start).days + 1
            first = date(year - 1, 1, 1)
            covered = max(0, (min(end, upto) - max(start, first)).days + 1)
            last_so_far[r["kind"]] += r["amount"] * covered / days
        else:
            shares = {r["date"][:7]: r["amount"]}
            if f"{year - 1}-01-01" <= r["date"] <= upto.isoformat():
                last_so_far[r["kind"]] += r["amount"]
        for m, a in shares.items():
            by[r["kind"]][m] = by[r["kind"]].get(m, 0.0) + a

    kwh = power.by_month()
    months = []
    for n in range(1, 13):
        this, before = f"{year}-{n:02d}", f"{year - 1}-{n:02d}"
        months.append({"month": this, "future": this > today.isoformat()[:7],
                       "kinds": {k: round(by[k].get(this, 0.0), 2) for k in KINDS}, "total": round(sum(by[k].get(this, 0.0) for k in KINDS), 2),
                       "last": {k: round(by[k].get(before, 0.0), 2) for k in KINDS}, "last_total": round(sum(by[k].get(before, 0.0) for k in KINDS), 2),
                       "kwh": kwh.get(this), "last_kwh": kwh.get(before)})
    kinds = []
    for k, label in KINDS.items():
        whole = sum(by[k].get(f"{year}-{n:02d}", 0.0) for n in range(1, 13))
        last_whole = sum(by[k].get(f"{year - 1}-{n:02d}", 0.0) for n in range(1, 13))
        kinds.append({"kind": k, "label": label, "total": round(whole, 2), "last_so_far": round(last_so_far[k], 2), "last_total": round(last_whole, 2),
                      "change": round(whole - last_so_far[k], 2) if last_whole else None})
    years = sorted({int(m[:4]) for v in by.values() for m in v} | {today.year}, reverse=True)
    shown = [r for r in rows if (r.get("end") or r["date"])[:4] == str(year) or r["date"][:4] == str(year)]
    total, last_far = sum(k["total"] for k in kinds), sum(k["last_so_far"] for k in kinds)
    return {"year": year, "today": today.isoformat(), "kwh_whole": power.covers(power.load()["days"], today)["whole_house"], "so_far": year == today.year, "months": months, "kinds": kinds,
            "total": round(total, 2), "last_so_far": round(last_far, 2), "last_total": round(sum(k["last_total"] for k in kinds), 2),
            "change": round(total - last_far, 2) if any(k["last_total"] for k in kinds) else None,
            "bills": sorted(shown, key=lambda r: r["date"], reverse=True), "ask": asking, "years": years,
            "companies": [{"company": c, "kind": k} for c, k in sorted(doc["companies"].items())]}


def _clean(body: dict[str, Any], old: dict[str, Any] | None = None) -> dict[str, Any]:
    b = {**(old or {}), **body}
    if b.get("kind") not in KINDS:
        raise ValueError("Say what it's for: power, gas, water or internet.")
    if not b.get("start") or not b.get("end"):
        b["start"] = b["end"] = None
    elif b["end"] < b["start"]:
        raise ValueError("The bill's last day is before its first.")
    elif (date.fromisoformat(b["end"]) - date.fromisoformat(b["start"])).days > 400:
        raise ValueError("A bill covers up to a year.")
    b["amount"] = round(float(b["amount"]), 2)
    b["name"] = (b.get("name") or "").strip() or KINDS[b["kind"]]
    return b


def add(body: dict[str, Any]) -> dict[str, Any]:
    doc = load()
    bill = {"id": "bill_" + secrets.token_hex(5), **_clean(body)}
    doc["bills"].append(bill)
    save(doc)
    return bill


def change(bill_id: str, body: dict[str, Any]) -> dict[str, Any]:
    doc = load()
    for i, b in enumerate(doc["bills"]):
        if b["id"] == bill_id:
            doc["bills"][i] = _clean(body, b)
            save(doc)
            return doc["bills"][i]
    raise KeyError(bill_id)


def remove(bill_id: str) -> None:
    doc = load()
    kept = [b for b in doc["bills"] if b["id"] != bill_id]
    if len(kept) == len(doc["bills"]):
        raise KeyError(bill_id)
    doc["bills"] = kept
    save(doc)


def set_company(company: str, kind: str | None) -> None:
    """What a company is for: one of KINDS, "none" for not a running cost, or None to forget the answer."""
    doc = load()
    if kind is None:
        doc["companies"].pop(company, None)
    else:
        doc["companies"][company] = kind
    save(doc)
