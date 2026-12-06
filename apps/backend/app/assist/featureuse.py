"""Sections and features you haven't used in three months (12.19).

SirisOS keeps the last day you used each part of it:

- **Sections**: each page in the menu (Smart Home, Meals, Trips...), used when you open it. The side menu tells
  SirisOS which pages exist; opening one is the visit Sections you use already counts (home-usage.json, kept 90 days),
  which also gives this its starting point.
- **Sub-sections**: each card on a page (Network Watch on Smart Home, Shopping on Meals...), found on the page by its
  name, used when you tap or type in it, or it's on screen for a few seconds. Home's own cards aren't included.

Once SirisOS has known a section or sub-section for three months and you haven't used it in that time, Home asks
about it, one at a time, longest-unused first (a section before its own cards):

- **Keep it**: not asked again unless it goes another six months unused.
- **Remove it**: it leaves the menu (a section) or its page (a card), and notifications that only it sends are turned
  off. Nothing is deleted: **Bring back** on Sections you use undoes it, notifications included.
- **Not now**: asked again in a week.

A few pages are never asked about (Home, Sections you use, Security, System Status), nor the cards on Home or
Sections you use. Kept in feature-use.json.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from app.services import json_store

UNUSED_DAYS = 90
KEEP_DAYS = 180
LATER_DAYS = 7
PRESENT_DAYS = 30          # a card not seen on its page this long is gone from the app: not asked about
NEVER_ASK = {"/", "/sections", "/security", "/status"}   # these pages themselves
NEVER_ASK_CARDS = {"/", "/sections"}                     # and the cards on these
MAX_FEATURES = 600
# Notifications a section or card is the only reason for, by push kind (push/smart.py). Turned off when it's
# removed and back to automatic when it's brought back. Safety alerts (a leak, something not right at home) never are.
NOTIFIES: dict[str, tuple[str, ...]] = {
    "/house#Network watch": ("netdev",),
    "/gym": ("gym",),
    "/career": ("career",),
    "/travel": ("travel",),
    "/wrapup": ("wrapup",),
    "/review": ("review",),
    "/gifts": ("gifts",),
    "/life#Return windows": ("returns",),
    "/security#Data breach watch": ("breach",),
}


def _path():
    return json_store.data_path("SIRISOS_FEATURE_USE_PATH", "feature-use.json")


def _load() -> dict[str, Any]:
    doc = json_store.read(_path(), {}) or {}
    doc.setdefault("features", {})   # id -> {kind, label, section, path, first, present, used}
    doc.setdefault("decisions", {})  # id -> {choice: kept | removed | later, at, until?}
    return doc


def _save(doc: dict[str, Any]) -> None:
    if len(doc["features"]) > MAX_FEATURES:  # drop the longest-gone first
        keep = sorted(doc["features"].items(), key=lambda kv: kv[1].get("present") or "", reverse=True)[:MAX_FEATURES]
        doc["features"] = dict(keep)
    json_store.write(_path(), doc)


def _seed(doc: dict[str, Any], f: dict[str, Any], fid: str) -> None:
    """A section seen for the first time starts from what Sections you use already counted (up to 90 days back)."""
    from app.assist import homeuse

    visits = homeuse.load().get("visits") or {}
    days = sorted(d for places in visits.values() for d in places.get(fid, {}))
    first_any = min((d for places in visits.values() for p in places.values() for d in p), default=None)
    if first_any and first_any < f["first"]:
        f["first"] = first_any
    if days:
        f["used"] = max(f.get("used") or "", days[-1])


def record(present: list[dict[str, Any]], used: list[str], today: date) -> None:
    """`present`: sections or cards the app has now ({id, kind, label, section?}); `used`: ids used today."""
    doc = _load()
    day = today.isoformat()
    for p in present[:300]:
        fid = str(p.get("id") or "")[:160]
        if not fid or fid in NEVER_ASK or _page(fid) in NEVER_ASK_CARDS:
            continue
        f = doc["features"].get(fid)
        if f is None:
            f = doc["features"][fid] = {"kind": "sub" if "#" in fid else "section", "first": day, "used": None}
            if f["kind"] == "section":
                _seed(doc, f, fid)
        f["label"] = str(p.get("label") or f.get("label") or fid)[:120]
        if p.get("section"):
            f["section"] = str(p["section"])[:120]
        f["present"] = day
    for fid in used[:300]:
        fid = str(fid)[:160]
        f = doc["features"].get(fid)
        if f is None:
            f = doc["features"][fid] = {"kind": "sub" if "#" in fid else "section", "first": day, "label": fid.split("#")[-1], "present": day}
        f["used"] = day
        d = doc["decisions"].get(fid)
        if d and d.get("choice") == "later":
            doc["decisions"].pop(fid, None)
    _save(doc)


def _page(fid: str) -> str:
    return fid.split("#")[0]


def _status(fid: str, f: dict[str, Any], doc: dict[str, Any], today: date) -> dict[str, Any]:
    last = f.get("used")
    since = last or f["first"]
    idle = (today - date.fromisoformat(since)).days
    return {"id": fid, "kind": f["kind"], "label": f.get("label") or fid, "section": f.get("section"), "page": _page(fid),
            "last_used": last, "first_seen": f["first"], "idle_days": idle, "decision": (doc["decisions"].get(fid) or {}).get("choice")}


def due(today: date, doc: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    doc = doc or _load()
    cutoff = (today - timedelta(days=UNUSED_DAYS)).isoformat()
    gone = (today - timedelta(days=PRESENT_DAYS)).isoformat()
    removed = {k for k, d in doc["decisions"].items() if d.get("choice") == "removed"}
    out = []
    for fid, f in doc["features"].items():
        if fid in NEVER_ASK or _page(fid) in NEVER_ASK_CARDS or fid in removed or _page(fid) in removed:
            continue
        if f["first"] > cutoff or (f.get("used") or "") > cutoff or (f.get("present") or "") < gone:
            continue
        d = doc["decisions"].get(fid) or {}
        if d.get("choice") in ("kept", "later") and (d.get("until") or "") > today.isoformat():
            continue
        out.append(_status(fid, f, doc, today))
    sections = {s["id"] for s in out if s["kind"] == "section"}
    out = [s for s in out if s["kind"] == "section" or s["page"] not in sections]  # the section's question covers its cards
    out.sort(key=lambda s: (s["kind"] != "section", -s["idle_days"], s["label"]))
    return out


def removed() -> list[dict[str, Any]]:
    doc = _load()
    out = []
    for fid, d in doc["decisions"].items():
        if d.get("choice") == "removed":
            f = doc["features"].get(fid) or {"kind": "sub" if "#" in fid else "section", "first": d.get("at"), "label": fid.split("#")[-1]}
            out.append({**_status(fid, f, doc, date.today()), "removed_on": d.get("at")})
    return sorted(out, key=lambda s: s["removed_on"] or "", reverse=True)


def overview(today: date) -> dict[str, Any]:
    doc = _load()
    first = min((f["first"] for f in doc["features"].values()), default=None)
    return {"due": due(today, doc), "removed": removed(), "removed_ids": [k for k, d in doc["decisions"].items() if d.get("choice") == "removed"],
            "counting_since": first, "unused_days": UNUSED_DAYS}


def _notify(fid: str, on: bool) -> list[str]:
    from app.push import smart

    kinds = NOTIFIES.get(fid, ())
    for k in kinds:
        try:
            smart.set_mode(k, "auto" if on else "off")
        except Exception:  # noqa: BLE001 - never blocks the choice itself
            pass
    return list(kinds)


def decide(fid: str, choice: str, today: date) -> dict[str, Any]:
    doc = _load()
    if fid not in doc["features"] and fid not in doc["decisions"]:
        raise KeyError("SirisOS doesn't know that one.")
    label = (doc["features"].get(fid) or {}).get("label") or fid.split("#")[-1]
    if choice == "keep":
        doc["decisions"][fid] = {"choice": "kept", "at": today.isoformat(), "until": (today + timedelta(days=KEEP_DAYS)).isoformat()}
        text = f"Kept {label}. SirisOS won't ask again unless it goes another six months unused."
    elif choice == "later":
        doc["decisions"][fid] = {"choice": "later", "at": today.isoformat(), "until": (today + timedelta(days=LATER_DAYS)).isoformat()}
        text = f"Asking about {label} again next week."
    elif choice == "remove":
        doc["decisions"][fid] = {"choice": "removed", "at": today.isoformat()}
        kinds = _notify(fid, on=False)
        text = f"Removed {label}" + (" and turned off its notifications" if kinds else "") + ". Bring it back any time from Sections you use."
    elif choice == "restore":
        doc["decisions"].pop(fid, None)
        if fid in doc["features"]:
            doc["features"][fid]["used"] = today.isoformat()  # back on the clock from today
        _notify(fid, on=True)
        text = f"{label} is back."
    else:
        raise ValueError("Keep, remove, later or restore.")
    _save(doc)
    return {"text": text, **overview(today)}
