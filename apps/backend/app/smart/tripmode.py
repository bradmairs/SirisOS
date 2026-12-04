"""Trip mode (12.14): more on Trips, before, during and after.

- **Packing from past trips:** what you added to a packing list yourself and ticked on an earlier trip is added to
  the next one's ("Kindle", "Gym gear"), once it's been packed on PACKED_TIMES trips, marked "from past trips".
- **Documents that run out:** a passport, licence, insurance or Medicare card in Life's documents that expires
  before you're back, or, for a passport overseas, within six months of coming home (many countries want six
  months left).
- **The house while you're away:** away mode was already a button. While a trip is on, Home watch is stricter: a
  door open five minutes is worth saying, and high power counts at any hour (smart/homewatch.py).
- **The trip, after:** for a week after you're back, a recap on Home: the days, walks, workouts, what you spent
  (and where most), and the walks' photos count.
"""

from __future__ import annotations

from collections import Counter
from datetime import date, timedelta
from typing import Any

PACKED_TIMES = 1
RECAP_DAYS = 7
PASSPORT_MONTHS = 6
TRIP_DOCS = ("passport", "licence", "insurance", "medicare")


def _trips() -> list[dict[str, Any]]:
    from app.travel import service as travel

    return travel.load()


def away(today: date) -> bool:
    return any(date.fromisoformat(t["start"]) <= today <= date.fromisoformat(t["end"]) for t in _trips())


def learned_packing(trip: dict[str, Any], trips: list[dict[str, Any]] | None = None) -> list[str]:
    """Items added by hand and packed on earlier trips that this trip's list doesn't have yet."""
    from app.travel import service as travel

    trips = trips if trips is not None else _trips()
    have = {p["item"].lower() for p in trip.get("packing") or []}
    counts: Counter[str] = Counter()
    names: dict[str, str] = {}
    for t in trips:
        if t["id"] == trip.get("id") or t["start"] >= trip["start"]:
            continue
        base = {i.lower() for i in travel.packing(t, [])}  # what the list would have started with (weather aside)
        for p in t.get("packing") or []:
            key = p["item"].strip().lower()
            if p.get("done") and key not in base and not p.get("learned"):
                counts[key] += 1
                names[key] = p["item"].strip()
    return [names[k] for k, n in counts.most_common() if n >= PACKED_TIMES and k not in have][:10]


def add_learned(trip: dict[str, Any]) -> dict[str, Any]:
    extra = learned_packing(trip)
    trip["packing"] = [*(trip.get("packing") or []), *({"item": i, "done": False, "learned": True} for i in extra)]
    return trip


def documents(trip: dict[str, Any], items: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Documents that run out during the trip, or a passport too close to its end for an overseas one."""
    from app.renewals import service as renewals

    items = items if items is not None else renewals._load()  # noqa: SLF001
    end = date.fromisoformat(trip["end"])
    overseas = bool(trip.get("country")) and trip["country"] != "AU"
    out = []
    for i in items:
        kind, expires = i.get("kind"), i.get("expires")
        if kind not in TRIP_DOCS or not expires:
            continue
        when = date.fromisoformat(str(expires)[:10])
        if when <= end:
            out.append({"name": i.get("name") or kind.title(), "expires": when.isoformat(), "why": "It runs out before you're back."})
        elif kind == "passport" and overseas and when < end + timedelta(days=PASSPORT_MONTHS * 30):
            out.append({"name": i.get("name") or "Passport", "expires": when.isoformat(),
                        "why": "Less than six months left when you're back: many countries won't let you in."})
    return out


def recap(today: date, trips: list[dict[str, Any]] | None = None) -> dict[str, Any] | None:
    """The trip that ended in the last RECAP_DAYS days, summed up from the timeline."""
    from app import timeline

    trips = trips if trips is not None else _trips()
    done = [t for t in trips if 0 <= (today - date.fromisoformat(t["end"])).days < RECAP_DAYS]
    if not done:
        return None
    t = max(done, key=lambda x: x["end"])
    start, end = date.fromisoformat(t["start"]), date.fromisoformat(t["end"])
    events = timeline.events(start, end, include_private=False)
    walks = [e for e in events if e["kind"] == "walk"]
    gym = [e for e in events if e["kind"] == "workout"]
    shops: Counter[str] = Counter()
    from app.budget import actuals

    spent = 0.0
    for tx in actuals.load().get("transactions") or []:
        if tx.get("amount", 0) < 0 and start.isoformat() <= tx["date"] <= end.isoformat() and not tx.get("ignored"):
            spent += -tx["amount"]
            shops[actuals.merchant(tx["description"])] += -tx["amount"]
    from app.trails import service as trails

    ids = {w.get("id") for w in walks}
    photos = sum(len(w.get("photos") or []) for w in trails.load()["walks"] if w.get("id") in ids)
    return {"id": t["id"], "destination": t.get("place") or t["destination"], "start": t["start"], "end": t["end"],
            "days": (end - start).days + 1, "walks": [{"title": w["title"], "detail": w.get("detail") or "", "day": w["day"]} for w in walks[:6]],
            "workouts": len(gym), "spent": round(spent, 2), "top_shops": [{"shop": k.title(), "amount": round(v, 2)} for k, v in shops.most_common(3)],
            "photos": photos}
