"""Did you mean to? (12.14): spending worth a second look, from the bank data the budget already has.

Over the last 30 days of transactions:

- **twice**: the same shop and amount within 3 days (a double charge);
- **unusual**: much more than you usually spend there (over 3 times the usual and $100 more, with 4 or more visits
  to go on);
- **overseas**: a foreign currency, an international or FX fee, or "overseas" in its description;
- **new and big**: $200 or more at a shop you've never paid before.

Each one is a card on Home and Budget, and a notification once: **That's fine** learns (that shop isn't flagged
for that again, or, for unusual, not until it's more than this), and **Cancel it** adds a task to dispute or cancel
it, due today. Kept in spending-checks.json.
"""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import date, datetime, timedelta
from statistics import median
from typing import Any

from app.services import json_store

DAYS = 30
TWICE_DAYS = 3
UNUSUAL_TIMES, UNUSUAL_MORE, UNUSUAL_VISITS = 3.0, 100.0, 4
NEW_BIG = 200.0
OVERSEAS = re.compile(r"\b(usd|eur|gbp|nzd|jpy|cad|sgd|hkd|intl|international|overseas|foreign|fx fee|currency conversion|"
                      r"int'?l (?:txn|transaction))\b", re.I)


def _path():
    return json_store.data_path("SIRISOS_SPENDING_CHECKS_PATH", "spending-checks.json")


def load() -> dict[str, Any]:
    doc = json_store.read(_path(), {}) or {}
    doc.setdefault("fine", {})       # "<kind>:<shop>" -> amount it's fine up to (unusual) or true
    doc.setdefault("handled", {})    # finding id -> "fine" | "cancel"
    doc.setdefault("pushed", [])
    return doc


def save(doc: dict[str, Any]) -> None:
    doc["pushed"] = doc["pushed"][-300:]
    json_store.write(_path(), doc)


def _money(x: float) -> str:
    return f"${x:,.2f}"


def _today() -> date:
    """SirisOS's today (its time zone, and the tests' clock), as everything else uses."""
    from app.tasks import service as tasks

    return tasks.today()


def findings(today: date | None = None, txs: list[dict[str, Any]] | None = None, doc: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    from app.budget import actuals

    today = today or _today()
    doc = doc or load()
    if txs is None:
        txs = actuals.load().get("transactions") or []
    spends = sorted((t for t in txs if t.get("amount", 0) < 0 and not t.get("ignored")), key=lambda t: t["date"])
    since = (today - timedelta(days=DAYS)).isoformat()
    by_shop: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for t in spends:
        by_shop[actuals.merchant(t["description"])].append(t)
    out: list[dict[str, Any]] = []

    def add(kind: str, t: dict[str, Any], title: str, why: str, other: dict[str, Any] | None = None) -> None:
        shop = actuals.merchant(t["description"])
        fid = f"{kind}:{t['id']}"
        fine = doc["fine"].get(f"{kind}:{shop}")
        if fid in doc["handled"] or fine is True or (kind == "unusual" and isinstance(fine, (int, float)) and -t["amount"] <= fine):
            return
        out.append({"id": fid, "kind": kind, "shop": shop, "tx": t["id"], "date": t["date"], "amount": round(-t["amount"], 2),
                    "description": t["description"][:80], "title": title, "why": why, **({"other": other["id"]} if other else {})})

    for shop, rows in by_shop.items():
        if not shop:
            continue
        recent = [t for t in rows if t["date"] >= since]
        for i, t in enumerate(recent):
            amount = -t["amount"]
            # twice: the same amount at the same shop within a few days
            twin = next((u for u in recent[:i] if u["amount"] == t["amount"] and u["id"] != t["id"]
                         and (date.fromisoformat(t["date"]) - date.fromisoformat(u["date"])).days <= TWICE_DAYS), None)
            if twin:
                add("twice", t, f"Charged twice? {_money(amount)} at {t['description'][:40]}",
                    f"The same amount on {twin['date']} and {t['date']}.", twin)
            before = [-u["amount"] for u in rows if u["date"] < t["date"]]
            if len(before) >= UNUSUAL_VISITS:
                usual = median(before)
                if amount > usual * UNUSUAL_TIMES and amount > usual + UNUSUAL_MORE:
                    add("unusual", t, f"{_money(amount)} at {t['description'][:40]}", f"You usually spend about {_money(usual)} there.")
            elif not before and amount >= NEW_BIG:
                add("new", t, f"{_money(amount)} at a new place: {t['description'][:40]}", "You haven't paid them before.")
            if OVERSEAS.search(t["description"]):
                add("overseas", t, f"Overseas: {_money(amount)} at {t['description'][:40]}", "It looks like a foreign currency or an international charge.")
    seen: set[str] = set()
    unique = [f for f in out if not (f["id"] in seen or seen.add(f["id"]))]
    return sorted(unique, key=lambda f: f["date"], reverse=True)


def fine(finding_id: str, today: date | None = None) -> dict[str, Any]:
    """That's fine: don't flag this, and learn from it."""
    found = next((f for f in findings(today) if f["id"] == finding_id), None)
    if found is None:
        raise KeyError(finding_id)
    doc = load()
    doc["handled"][finding_id] = "fine"
    key = f"{found['kind']}:{found['shop']}"
    if found["kind"] == "unusual":
        doc["fine"][key] = max(float(doc["fine"].get(key) or 0), found["amount"])
    elif found["kind"] in ("overseas", "new"):
        doc["fine"][key] = True
    save(doc)
    return {"text": f"OK: {found['description']} is fine" + (", and won't be flagged at that amount again." if found["kind"] == "unusual" else ".")}


def cancel(finding_id: str, today: date | None = None) -> dict[str, Any]:
    """Cancel it: a task to dispute or cancel it, due today."""
    from app.tasks import service as tasks, store

    today = today or _today()
    found = next((f for f in findings(today) if f["id"] == finding_id), None)
    if found is None:
        raise KeyError(finding_id)
    verb = "Dispute the double charge" if found["kind"] == "twice" else "Cancel or dispute"
    task = tasks.add(store.Task(title=f"{verb}: {_money(found['amount'])} at {found['description'][:50]} on {found['date']}", due=today.isoformat(),
                                area="personal", notes=found["why"]))
    doc = load()
    doc["handled"][finding_id] = "cancel"
    save(doc)
    return {"text": f"Added a task for today: {task.title}", "task": f"sirisos:{task.id}"}


async def push_messages(hub: Any, local: datetime) -> list[dict[str, Any]]:
    """Each new finding, once, between 8am and 8pm."""
    if not 8 <= local.hour < 20:
        return []
    doc = load()
    new = [f for f in findings(local.date(), doc=doc) if f["id"] not in doc["pushed"]]
    if not new:
        return []
    from app.push.notifier import message

    doc["pushed"] += [f["id"] for f in new]
    save(doc)
    return [message(f"spending:{f['id']}", "budget", "Did you mean to?", f"{f['title']}. {f['why']}", "/budget?view=checks") for f in new[:3]]
