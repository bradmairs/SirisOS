"""Sections, features and tools you don't use, or hardly use (12.19, 12.67).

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

12.67 counts more, and how often:

- **Tabs** inside a page (Sleep on Health), **pages** inside a section (Minutes in Engineering), and every **tool**
  (the evening wrap-up, ticking off tasks, quick capture: app/assist/tools.py), used only when it's really used.
- The **days** each was used over the last three months. One that's been counted for three months and used on only a
  few of those days ("hardly used") is asked about too, after the ones not used at all. How few depends on how often
  it's meant to be used; things that are only for now and then (tax, trips, the car) are never called hardly used,
  and once-a-year ones are asked about only after a year.
- A tool that has cards or a page of its own stands for them: one question, not three.

A few pages are never asked about (Home, Sections you use, Security, System Status), nor the cards on Home or
Sections you use. Kept in feature-use.json.
"""

from __future__ import annotations

import re
import threading
from datetime import date, timedelta
from typing import Any

from app import quiet
from app.assist import tools
from app.services import json_store

UNUSED_DAYS = 90
KEEP_DAYS = 180
LATER_DAYS = 7
PRESENT_DAYS = 30          # a card not seen on its page this long is gone from the app: not asked about
NEVER_ASK = {"/", "/sections", "/security", "/status"}   # these pages themselves
NEVER_ASK_CARDS = {"/", "/sections"}                     # and the cards on these
MAX_FEATURES = 900
YEAR_DAYS = 365            # once-a-year tools and pages
SHOWN_DAYS = 10            # a card has to have been on its page this many days to be "hardly used"
# Only for now and then, so using them on a few days in three months is normal. Not used at all is still asked about.
NOW_AND_THEN = {"/travel", "/gifts", "/tax", "/tax/car", "/costs", "/car", "/things", "/changes", "/speed", "/done-for-you", "/jobs", "/cron", "/homelab",
                "/handbook", "/terminal", "/site-visit", "/engineering/standards", "/engineering/projects"}
YEARLY = {"/year/review"}
_lock = threading.RLock()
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


def _kind(fid: str, asked: str | None = None) -> str:
    if fid.startswith(tools.PREFIX):
        return "tool"
    return "sub" if "#" in fid else "tab" if "?" in fid else "page" if asked == "page" else "section"


def _count(f: dict[str, Any], day: str, field: str = "days") -> None:
    """One more day it was used (or, for a card, shown); three months of them are kept."""
    days = f.setdefault(field, [])
    if not days or days[-1] < day:
        days.append(day)
    elif day not in days:
        days.append(day)
        days.sort()
    cutoff = (date.fromisoformat(day) - timedelta(days=UNUSED_DAYS)).isoformat()
    f[field] = [d for d in days if d > cutoff]


def _with_tools(doc: dict[str, Any], today: date) -> bool:
    """Every tool in the app is known from the day this version first ran, with any history it already has."""
    day = today.isoformat()
    new = [fid for fid in tools.BY_ID if fid not in doc["features"]]
    for fid in new:
        past = [d for d in tools.history(fid) if d <= day]
        f = doc["features"][fid] = {"kind": "tool", "first": day, "used": None, "since": day}
        if past:
            f["first"] = f["since"] = max(past[0], (today - timedelta(days=UNUSED_DAYS)).isoformat())
            f["used"] = past[-1]
            f["days"] = [d for d in past if d > (today - timedelta(days=UNUSED_DAYS)).isoformat()]
    return bool(new)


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
        f["days"] = sorted(set(days))
    f["since"] = f["first"]


def record(present: list[dict[str, Any]], used: list[str], today: date) -> None:
    """`present`: sections or cards the app has now ({id, kind, label, section?}); `used`: ids used today."""
    with _lock:
        _record(present, used, today)


def _record(present: list[dict[str, Any]], used: list[str], today: date) -> None:
    doc = _load()
    _with_tools(doc, today)
    day = today.isoformat()
    for p in present[:300]:
        fid = str(p.get("id") or "")[:160]
        if not fid or fid.startswith(tools.PREFIX) or fid in NEVER_ASK or _page(fid) in NEVER_ASK_CARDS:
            continue
        f = doc["features"].get(fid)
        if f is None:
            f = doc["features"][fid] = {"kind": _kind(fid, p.get("kind")), "first": day, "used": None}
            if f["kind"] == "section":
                _seed(doc, f, fid)
        f["label"] = str(p.get("label") or f.get("label") or fid)[:120]
        if p.get("section"):
            f["section"] = str(p["section"])[:120]
        f["present"] = day
        f.setdefault("since", day)
        if f["kind"] == "section" and "days" not in f:  # known since before 12.67: the visits already counted
            _seed(doc, f, fid)
        if f["kind"] == "sub":
            _count(f, day, "shown")
    for fid in used[:300]:
        fid = str(fid)[:160]
        f = doc["features"].get(fid)
        if f is None:
            if fid.startswith(tools.PREFIX):
                continue
            f = doc["features"][fid] = {"kind": _kind(fid), "first": day, "label": _name(fid), "present": day}
        f["used"] = day
        f.setdefault("since", day)
        _count(f, day)
        d = doc["decisions"].get(fid)
        if d and d.get("choice") == "later":
            doc["decisions"].pop(fid, None)
    _save(doc)


def _page(fid: str) -> str:
    return tools.BY_ID[fid].page if fid in tools.BY_ID else re.split(r"[#?]", fid)[0]


def _name(fid: str) -> str:
    return tools.BY_ID[fid].label if fid in tools.BY_ID else re.split(r"#|\?tab=", fid)[-1]


def _every(fid: str) -> int:
    if fid in tools.BY_ID:
        return tools.BY_ID[fid].every
    return YEAR_DAYS if fid in YEARLY else 30 if _page(fid) in NOW_AND_THEN else 7


def rare_at(every: int) -> int | None:
    """Used on this many days or fewer in three months is "hardly used". None: only not using it at all counts."""
    return 4 if every <= 1 else 2 if every <= 7 else None


def _days(f: dict[str, Any], today: date, field: str = "days") -> int:
    cutoff = (today - timedelta(days=UNUSED_DAYS)).isoformat()
    return sum(1 for d in f.get(field) or [] if d > cutoff)


def _status(fid: str, f: dict[str, Any], doc: dict[str, Any], today: date) -> dict[str, Any]:
    last = f.get("used")
    since = last or f["first"]
    idle = (today - date.fromisoformat(since)).days
    tool = tools.BY_ID.get(fid)
    counted = min(UNUSED_DAYS, (today - date.fromisoformat(f.get("since") or today.isoformat())).days)
    return {"id": fid, "kind": f["kind"], "label": tool.label if tool else f.get("label") or _name(fid), "section": tool.section if tool else f.get("section"), "page": _page(fid),
            "why": "unused" if idle >= UNUSED_DAYS else "rare", "days_used": _days(f, today), "counted_days": max(0, counted),
            "last_used": last, "first_seen": f["first"], "idle_days": idle, "decision": (doc["decisions"].get(fid) or {}).get("choice")}


def due(today: date, doc: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    doc = doc or _load()
    cutoff = (today - timedelta(days=UNUSED_DAYS)).isoformat()
    gone = (today - timedelta(days=PRESENT_DAYS)).isoformat()
    removed = _removed_ids(doc)
    out = []
    for fid, f in doc["features"].items():
        if fid in NEVER_ASK or _page(fid) in NEVER_ASK_CARDS or fid in removed or _page(fid) in removed:
            continue
        if f["first"] > cutoff or tools.claimed(fid):  # a tool's own cards and page: the tool is asked about
            continue
        if fid in tools.BY_ID:
            if not _offered(tools.BY_ID[fid], doc, gone):
                continue
        elif (f.get("present") or "") < gone or (f["kind"] == "tool"):
            continue
        every = _every(fid)
        if every >= YEAR_DAYS:
            if (f.get("used") or f["first"]) > (today - timedelta(days=YEAR_DAYS)).isoformat():
                continue
        elif (f.get("used") or "") > cutoff:
            few = rare_at(every)
            if few is None or (f.get("since") or today.isoformat()) > cutoff or _days(f, today) > few:
                continue
            if f["kind"] == "sub" and _days(f, today, "shown") < SHOWN_DAYS:  # it's hardly ever there to use
                continue
        d = doc["decisions"].get(fid) or {}
        if d.get("choice") in ("kept", "later") and (d.get("until") or "") > today.isoformat():
            continue
        out.append(_status(fid, f, doc, today))
    sections = {s["id"] for s in out if s["kind"] == "section"}
    out = [s for s in out if s["kind"] == "section" or not any(s["page"] == p or s["page"].startswith(p + "/") or s["id"].startswith(p + "/") for p in sections)]  # covers what's in it
    out.sort(key=lambda s: (s["why"] != "unused", s["kind"] != "section", -s["idle_days"], s["days_used"], s["label"]))
    return out


def _offered(tool: tools.Tool, doc: dict[str, Any], gone: str) -> bool:
    """Is it in the app to be used? One whose cards aren't shown (SETSTRA replaced it, nothing to answer) isn't asked about."""
    if not tool.hides or any("#" not in h for h in tool.hides):
        return True
    page = doc["features"].get(tool.page) or {}
    cards = [doc["features"].get(h) or {} for h in tool.hides if not h.startswith("*")]
    if not cards or (page.get("used") or "") < gone:  # a page not opened can't say
        return True
    return any((c.get("present") or "") >= gone for c in cards)


def _removed_ids(doc: dict[str, Any]) -> set[str]:
    """What's out of the app: each thing removed, and what goes with a tool."""
    out = {k for k, d in doc["decisions"].items() if d.get("choice") == "removed"}
    return out | {h for k in out if k in tools.BY_ID for h in tools.BY_ID[k].hides}


def parts(today: date) -> dict[str, Any]:
    """Every tool, tab and page inside a section, the least used first, for Sections you use."""
    with _lock:
        doc = _load()
        if _with_tools(doc, today):
            _save(doc)
    out_ids = _removed_ids(doc)
    gone = (today - timedelta(days=PRESENT_DAYS)).isoformat()
    rows = []
    for fid, f in doc["features"].items():
        if f["kind"] == "tool" and fid not in tools.BY_ID or f["kind"] not in ("tool", "tab", "page") or tools.claimed(fid) or fid in out_ids or _page(fid) in out_ids:
            continue
        if f["kind"] != "tool" and (f.get("present") or "") < gone:
            continue
        rows.append({**_status(fid, f, doc, today), "every": _every(fid)})
    rows.sort(key=lambda r: (r["days_used"], r["last_used"] or "", r["label"]))
    return {"parts": rows, "unused_days": UNUSED_DAYS}


def removed() -> list[dict[str, Any]]:
    doc = _load()
    out = []
    for fid, d in doc["decisions"].items():
        if d.get("choice") == "removed":
            f = doc["features"].get(fid) or {"kind": _kind(fid), "first": d.get("at"), "label": _name(fid)}
            out.append({**_status(fid, f, doc, date.today()), "removed_on": d.get("at")})
    return sorted(out, key=lambda s: s["removed_on"] or "", reverse=True)


def overview(today: date) -> dict[str, Any]:
    doc = _load()
    first = min((f["first"] for f in doc["features"].values()), default=None)
    return {"due": due(today, doc), "removed": removed(), "removed_ids": sorted(_removed_ids(doc)),
            "counting_since": first, "unused_days": UNUSED_DAYS}


def _notify(fid: str, on: bool) -> list[str]:
    from app.push import smart

    kinds = tools.BY_ID[fid].notifies if fid in tools.BY_ID else NOTIFIES.get(fid, ())
    for k in kinds:
        try:
            smart.set_mode(k, "auto" if on else "off")
        except Exception:  # noqa: BLE001 - never blocks the choice itself
            quiet.note()
            pass
    return list(kinds)


def decide(fid: str, choice: str, today: date) -> dict[str, Any]:
    with _lock:
        return _decide(fid, choice, today)


def _decide(fid: str, choice: str, today: date) -> dict[str, Any]:
    doc = _load()
    _with_tools(doc, today)
    if fid not in doc["features"] and fid not in doc["decisions"]:
        raise KeyError("SirisOS doesn't know that one.")
    label = (doc["features"].get(fid) or {}).get("label") or _name(fid)
    if choice == "keep":
        doc["decisions"][fid] = {"choice": "kept", "at": today.isoformat(), "until": (today + timedelta(days=KEEP_DAYS)).isoformat()}
        text = f"Kept {label}. SirisOS won't ask again for six months."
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
