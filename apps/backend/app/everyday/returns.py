"""Returns windows (12.18): how long you've got to take something back.

Each kept receipt (SirisAI's documents, kind receipt) gets a return-by date:

- **From the receipt itself** when it says ("returns within 30 days", "60 day change of mind").
- **Otherwise from the shop's usual change-of-mind policy**, for the shops below. These are the usual periods, not
  a promise: the app says so, and a shop's own terms on the receipt win. Some (JB Hi-Fi, Apple) are shorter, and
  most exclude opened software, earphones and the like.
- Receipts from anywhere else get no window unless you add one.

You can change the date, add one, or say **Keeping it** or **Returned**. Three days before a window closes, a
notification says so. Windows from receipts more than 120 days old aren't looked at. Kept in returns.json.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any

from app.hub import sirisai_api
from app.services import json_store

WARN_DAYS = 3
LOOK_BACK_DAYS = 120
# The usual change-of-mind return period, in days, by shop (matched in the receipt's sender and title).
USUAL: tuple[tuple[str, int], ...] = (
    ("ikea", 365), ("bunnings", 90), ("kmart", 30), ("target", 30), ("big w", 30), ("bigw", 30), ("officeworks", 30),
    ("myer", 30), ("david jones", 30), ("amazon", 30), ("rebel", 30), ("uniqlo", 30), ("decathlon", 30),
    ("jb hi-fi", 14), ("jb hifi", 14), ("the good guys", 14), ("apple", 14),
)
DAYS_NEAR = re.compile(r"(\d{1,3})[ -]?days?\b", re.I)
RETURN_WORDS = ("return", "refund", "exchange", "change of mind", "change-of-mind")
TOTAL = re.compile(r"total[^$\n]{0,24}\$\s?(\d[\d,]{0,8}\.\d{2})", re.I)


def _path():
    return json_store.data_path("SIRISOS_RETURNS_PATH", "returns.json")


def _load() -> dict[str, Any]:
    doc = json_store.read(_path(), {}) or {}
    doc.setdefault("set", {})      # receipt id -> {"by": ISO date} or {"state": "keeping" | "returned"}
    doc.setdefault("pushed", [])
    return doc


def usual_days(shop: str) -> int | None:
    low = shop.lower()
    return next((d for name, d in USUAL if name in low), None)


def stated_days(text: str) -> int | None:
    """"Returns accepted within 30 days" or "60 day change of mind": the number of days next to a returns word."""
    low = text.lower()
    for m in DAYS_NEAR.finditer(low):
        near = low[max(0, m.start() - 60): m.end() + 60]
        days = int(m.group(1))
        if any(w in near for w in RETURN_WORDS) and 7 <= days <= 365:
            return days
    return None


def bought_on(doc: dict[str, Any]) -> date | None:
    for key in ("date", "added_at"):
        try:
            return datetime.fromisoformat(str(doc.get(key) or "")[:19]).date()
        except ValueError:
            continue
    return None


def amount(text: str) -> float | None:
    m = TOTAL.search(text or "")
    return float(m.group(1).replace(",", "")) if m else None


def windows(receipts: list[dict[str, Any]], today: date, doc: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    doc = doc or _load()
    out = []
    for r in receipts:
        rid = str(r.get("id"))
        bought = bought_on(r)
        if bought is None or (today - bought).days > LOOK_BACK_DAYS:
            continue
        shop = str(r.get("sender") or "").strip() or str(r.get("title") or "")
        mine = doc["set"].get(rid) or {}
        text = f"{r.get('summary') or ''}\n{r.get('text') or ''}"
        stated = stated_days(text)
        usual = usual_days(f"{shop} {r.get('title') or ''}")
        if mine.get("by"):
            by, how = date.fromisoformat(mine["by"]), "yours"
        elif stated:
            by, how = bought + timedelta(days=stated), "receipt"
        elif usual:
            by, how = bought + timedelta(days=usual), "usual"
        else:
            continue
        state = mine.get("state")
        left = (by - today).days
        out.append({"id": rid, "shop": shop[:80], "title": str(r.get("title") or "")[:160], "bought": bought.isoformat(), "by": by.isoformat(),
                    "days_left": left, "from": how, "state": state, "amount": amount(text) or r.get("total"), "open": state is None and left >= 0})
    out.sort(key=lambda w: (not w["open"], w["by"]))
    return out


async def receipts(hub: Any) -> list[dict[str, Any]]:
    return await sirisai_api.get(hub, "/siris/documents", params={"kind": "receipt", "limit": 200}, timeout=20.0) or []


async def current(hub: Any, today: date) -> list[dict[str, Any]]:
    return [w for w in windows(await receipts(hub), today) if w["state"] != "removed" and (w["open"] or w["state"] or 0 <= -w["days_left"] <= 7)]


def change(receipt_id: str, by: str | None = None, state: str | None = None) -> dict[str, Any]:
    doc = _load()
    mine = dict(doc["set"].get(receipt_id) or {})
    if by is not None:
        date.fromisoformat(by)
        mine["by"] = by
    if state is not None:
        if state not in ("keeping", "returned", "removed", ""):  # removed: deleted from Life Admin (12.60)
            raise ValueError("Keeping, returned or removed.")
        mine["state"] = state or None
    doc["set"][receipt_id] = {k: v for k, v in mine.items() if v}
    json_store.write(_path(), doc)
    return doc["set"][receipt_id]


async def push_messages(hub: Any, local: datetime) -> list[dict[str, Any]]:
    if local.hour < 9 or local.hour >= 20:
        return []
    doc = _load()
    due = [w for w in windows(await receipts(hub), local.date(), doc) if w["open"] and w["days_left"] <= WARN_DAYS
           and f"{w['id']}:{w['by']}" not in doc["pushed"]]
    if not due:
        return []
    doc["pushed"] = [*doc["pushed"], *(f"{w['id']}:{w['by']}" for w in due)][-300:]
    json_store.write(_path(), doc)
    from app.push.notifier import message

    out = []
    for w in due:
        when = "today" if w["days_left"] == 0 else "tomorrow" if w["days_left"] == 1 else f"{date.fromisoformat(w['by']):%A}"
        cost = f" (${w['amount']:,.2f})" if w.get("amount") else ""
        out.append(message(f"returns:{w['id']}:{w['by']}", "home", f"Last day to return it {when}" if w["days_left"] <= 1 else f"Return window closes {when}",
                           f"{w['shop']}: {w['title']}{cost}. Keeping it?", "/life?view=returns", "normal",
                           f"returns:{w['id']}", [{"id": "keeping", "title": "Keeping it"}, {"id": "returned", "title": "Returned"}]))
    return out
