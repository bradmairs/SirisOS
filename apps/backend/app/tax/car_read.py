"""Reading a car receipt that's uploaded (12.34.0).

A photo or PDF goes to SirisAI, which reads it (a PDF's own text, a photo through its vision model on Brad's machine)
and keeps it with his documents. SirisOS then picks out what the car logbook needs: the date on the receipt, who it's
from, the total, what kind of cost it is, and for fuel the litres and odometer if they're printed. SirisOS's own local
model does that when one is set up (OLLAMA_URL and SIRISOS_OLLAMA_CHAT_MODEL); either way the text is also read by rules,
which fill in anything the model left out, so it works with no model at all.
"""

from __future__ import annotations

import json
import re
from datetime import date
from typing import Any

from app.tax import car

MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}

PROMPT = (
    "You read a receipt or invoice for a car's running costs, for an Australian tax logbook. Reply with JSON only: "
    '{"date": "YYYY-MM-DD (the date on the receipt) or null", "vendor": "who it is from, e.g. \'Ampol Shepparton\'", '
    '"description": "a few words on what it was, e.g. \'Unleaded 52.3 L\' or \'60,000 km service\'", '
    '"total": the total paid including GST as a number, or null, '
    '"kind": "one of fuel, service, parts, registration, insurance, roadside, loan, parking (tolls too), other", '
    '"litres": number or null, "odometer": number or null}. '
    "Dates are Australian, day first (03/09/2026 is 3 September). Use the amount actually paid (the total), not a "
    "subtotal or the GST. Don't invent anything: null when it isn't there."
)

_AMOUNT = r"\$?\s?(\d{1,3}(?:,\d{3})*(?:\.\d{2})|\d+\.\d{2})"


def _num(text: str) -> float | None:
    try:
        return float(text.replace(",", ""))
    except (TypeError, ValueError):
        return None


def total_in(text: str) -> float | None:
    """The amount paid: a line saying total / amount paid / balance, not a subtotal or the GST, else the largest."""
    best: float | None = None
    for line in (text or "").splitlines():
        low = line.lower()
        if re.search(r"sub.?total|gst|tax amount|change|rounding|discount|saving", low):
            continue
        if re.search(r"\btotal\b|amount (paid|due|charged)|total paid|balance|eftpos|purchase|you paid|card", low):
            found = re.findall(_AMOUNT, line)
            if found:
                v = _num(found[-1])
                if v and (best is None or "total" in low):
                    best = v
                    if "total" in low:
                        return best
    if best is not None:
        return best
    amounts = [v for v in (_num(a) for a in re.findall(r"\$\s?(\d{1,3}(?:,\d{3})*(?:\.\d{2})?)", text or "")) if v]
    return max(amounts) if amounts else None


def date_in(text: str, latest: date | None = None) -> str | None:
    """The first date on the receipt: 03/09/2026, 3-9-26, 2026-09-03 or 3 Sep 2026. Never after `latest` (today)."""
    latest = latest or car._today()
    found: list[date] = []
    for m in re.finditer(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b|\b(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})\b"
                         r"|\b(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]{3,9})\.?,?\s+(\d{4})\b", text or ""):
        try:
            if m.group(1):
                d = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            elif m.group(4):
                y = int(m.group(6))
                d = date(y + 2000 if y < 100 else y, int(m.group(5)), int(m.group(4)))
            else:
                mon = MONTHS.get(m.group(8)[:3].lower())
                if not mon:
                    continue
                d = date(int(m.group(9)), mon, int(m.group(7)))
        except ValueError:
            continue
        if date(2000, 1, 1) <= d <= latest:
            found.append(d)
    return found[0].isoformat() if found else None


def litres_in(text: str) -> float | None:
    m = re.search(r"(\d{1,3}(?:\.\d{1,3})?)\s?(?:l|litres?|liters?|ltrs?)\b", text or "", re.IGNORECASE)
    return _num(m.group(1)) if m else None


def odometer_in(text: str) -> float | None:
    m = re.search(r"(?:odometer|odo|kms?|mileage)[^\d\n]{0,12}(\d{1,3}(?:[, ]\d{3})+|\d{4,7})", text or "", re.IGNORECASE)
    if not m:
        return None
    v = _num(m.group(1).replace(" ", ""))
    return v if v and 100 <= v < 3_000_000 else None


def kind_of(sender: str, title: str, text: str) -> str:
    guess = car.guess_kind(sender, title)
    if guess:
        return guess
    low = (text or "").lower()
    for pattern, kind in [
        (r"unleaded|diesel|premium 9[58]|e10|\bulp\b|litres|\bpump\b", "fuel"),
        (r"\bcar ?park\b|\bparking (fee|ticket|receipt|session|time|charge)|\bcasual parking\b|\btoll (trip|road|charge)", car.PARKING),
        (r"\bservice\b|labour|log ?book|mechanic|wheel alignment|inspection", "service"),
        (r"\btyres?\b|battery|wiper|brake pads?|filter|globe|parts?\b", "parts"),
        (r"registration|vicroads|\btac\b", "registration"),
        (r"car insurance|motor (vehicle )?insurance|policy|premium", "insurance"),
        (r"roadside", "roadside"),
        (r"car ?wash", "other"),
    ]:
        if re.search(pattern, low):
            return kind
    return "other"


def by_rules(doc: dict[str, Any]) -> dict[str, Any]:
    text = str(doc.get("text") or "")
    sender, title = str(doc.get("sender") or ""), str(doc.get("title") or "")
    kind = kind_of(sender, title, text)
    litres = litres_in(text) if kind == "fuel" else None
    return {
        "date": date_in(text), "vendor": sender or title, "total": total_in(text) or car.amount_in(str(doc.get("summary") or "")),
        "kind": kind, "litres": litres, "odometer": odometer_in(text),
        "description": (f"Fuel {litres:g} L" if litres else title)[:120],
    }


def _parse_json(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    m = re.search(r"\{.*\}", raw, re.DOTALL)
    try:
        out = json.loads(m.group(0)) if m else {}
    except ValueError:
        return {}
    return out if isinstance(out, dict) else {}


async def by_model(text: str) -> dict[str, Any]:
    from app.services.ollama_service import OllamaChatClient

    client = OllamaChatClient()   # reads its settings now, so a test or a changed .env is seen
    if not client.enabled or not text.strip():
        return {}
    got = _parse_json(await client.complete(system=PROMPT, prompt=text[:6000]))
    out: dict[str, Any] = {}
    try:
        if got.get("date") and date(2000, 1, 1) <= date.fromisoformat(str(got["date"])[:10]) <= car._today():
            out["date"] = str(got["date"])[:10]
    except ValueError:
        pass
    for key in ("vendor", "description"):
        if isinstance(got.get(key), str) and got[key].strip():
            out[key] = got[key].strip()[:120]
    for key, top in (("total", 100_000), ("litres", 500), ("odometer", 3_000_000)):
        v = got.get(key)
        if isinstance(v, (int, float)) and 0 < v < top:
            out[key] = round(float(v), 2)
    if got.get("kind") in car.KINDS:
        out["kind"] = got["kind"]
    return out


async def read(doc: dict[str, Any]) -> dict[str, Any]:
    """What the logbook needs from a receipt SirisAI has read: the model's reading, with the rules' for anything missing."""
    rules = by_rules(doc)
    model = await by_model(str(doc.get("text") or ""))
    out = {**rules, **{k: v for k, v in model.items() if v not in (None, "")}}
    out["read_by"] = "model" if model else "rules"
    out["missing"] = [k for k in ("date", "total") if not out.get(k)]
    return out


def as_expense(doc: dict[str, Any], got: dict[str, Any]) -> dict[str, Any]:
    """An expense for the logbook from a receipt that was read, to check."""
    note = []
    if got.get("litres"):
        note.append(f"{got['litres']:g} L")
    if got.get("odometer"):
        note.append(f"odometer {got['odometer']:,.0f}")
    return {
        "date": got.get("date") or str(doc.get("added_at") or car._today().isoformat())[:10],
        "vendor": got.get("vendor") or str(doc.get("sender") or doc.get("title") or "Receipt"),
        "description": got.get("description") or str(doc.get("title") or ""),
        "kind": got.get("kind") or "other", "amount": got.get("total"), "doc_id": doc.get("id"), "has_receipt": True,
        "note": ", ".join(note), "check": True, "read_by": got.get("read_by"),
    }
