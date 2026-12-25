"""Smarter notifications (10.6): fewer, and the right ones.

Every notification SirisOS would send passes through `route` first:

1. **Seen already:** each card in the app reports the notification key it stands for once it's been on screen
   (POST /api/v1/push/seen). A notification whose key has been seen isn't sent, and a held one is dropped.
2. **Still true:** before a held notification goes out it's checked again (an inbox item still open, the garden
   still not watered). If it no longer applies it's dropped.
3. **In the app now:** while SirisOS is open on any device (a heartbeat in the last few minutes), non-urgent
   notifications show as a banner in the app instead of a push.
4. **One device:** a push goes to the device used most recently, not all of them. Urgent ones go everywhere.
5. **Asleep or busy:** between tonight's bedtime and waking (Health), non-urgent ones wait for the morning roundup;
   during a calendar event or a focus block they wait until it ends.
6. **Home things at home:** bins, garden, bedroom and appliance (12.18) notifications wait until someone's home (SirisAI presence).
7. **Learns what's ignored:** five pushes of a kind in a row that weren't opened (or seen in the app) move that kind
   to the roundup. Each kind can be set to normal, roundup only or off; the week's numbers are in the report.
8. **A daily cap and replacing:** at most `cap` non-urgent pushes a day (the rest wait for a roundup), and a newer
   notification of the same kind replaces the last one on the lock screen.

Urgent ones and those at a time you chose (a task, the fuel stop, bedtime nudges, travel) still come straight away,
unless you've already seen them. Kept in push-smart.json.
"""

from __future__ import annotations

import logging
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any

from app import quiet
from app.services import json_store

logger = logging.getLogger(__name__)

ACTIVE_MINUTES = 5
DEFAULT_CAP = 6
IGNORED_AFTER_HOURS = 12
IGNORED_STREAK = 5
LATER_HOURS = 18
# At a time you chose: never held for sleep, meetings or the cap, never moved to the roundup by being ignored.
EXPLICIT = ("task", "fuel", "nudge", "sirisai-wind-down", "sirisai-bedtime", "travel", "push-check", "timesheet", "cashflow", "bedroom", "rested", "plants",
            "odometer", "tracker-focus", "tracker-still", "tracker-stopped")
# NEXT_VERSION: shown through a Focus (iOS's Time Sensitive), if you let SirisOS do that. Urgent ones always are.
TIMELY = ("task", "fuel", "nudge", "sirisai-wind-down", "sirisai-bedtime", "odometer", "tracker-focus", "tracker-still")
# 11.8.0: a reminder at a time you chose is only "seen already" if you saw it in the app this close to it. The fuel card
# is on Home from 6pm the evening before with the same key as the 5:30am push, so seeing it on Tuesday evening dropped
# Wednesday morning's reminder.
EXPLICIT_SEEN_HOURS = 2
HOME_ONLY = ("bins", "garden", "plants", "plant-check", "bedroom", "appliance")  # 12.18: the washing's done waits for someone home
# One notification per item: these never replace each other on the lock screen.
PER_ITEM = ("inbox", "task", "renewal", "homejob", "shoes", "security", "app-back", "habit-run", "gym-record", "goal-reached", "walk", "budget-over",
            "returns", "ask", "career", "travel")
LABELS = {
    "ups": "Power cuts", "inbox": "Inbox and app alerts", "brief": "Daily brief", "task": "Tasks at their time", "nudge": "Nudges (bedtime, breaks)",
    "sirisai-wind-down": "Wind down", "sirisai-bedtime": "Lights out and go-to-bed nudges", "digest": "Roundups", "wrapup": "Wrap up your day", "work-wrapup": "Wrap up work",
    "review": "Weekly review", "recap": "Monthly recap", "timesheet": "Timesheet reminder", "cashflow": "Money before pay",
    "renewal": "Renewals", "homejob": "Jobs around the house", "travel": "Trips", "fuel": "Fuel on the way",
    "bins": "Bin night", "garden": "Garden", "plants": "Plants to water", "plant-check": "Look at a plant again", "shoes": "Shoes worn out", "hot-day": "Hot day plan", "bedroom": "Bedroom before bed", "weekend": "Weekend outside",
    "catchup": "Catch-ups", "internet-slow": "Slow internet", "netdev": "New network devices", "career": "Career",
    "gym": "SETSTRA", "push-check": "Weekly 'still working' check",
    "home-watch": "Something's not right at home", "stale-tasks": "Tasks that keep slipping", "repeats": "Things that repeat",
    "spending": "Did you mean to?", "together": "Usually comes next", "energy-story": "Your week's power", "picks": "This weekend's picks",
    "read-later": "Read later digest", "returns": "Return windows closing", "appliance": "Appliances finishing", "gifts": "Birthdays and gift ideas",
    "breach": "Data breaches", "rested": "How rested do you feel?", "slow-screen": "A screen getting slower",
    "odometer": "Odometer on work trips", "tracker-focus": "Focus block done", "tracker-still": "Still on this job?", "tracker-stopped": "Timer stopped for you",
    "ask": "SirisAI's answers", "job-failing": "A background job failing", "job-stale": "A background job stopped", "feed-stale": "Data stopped coming in",
    "standard-updated": "Standards updated", "goals": "Goals to set or review", "goal-steer": "Goals that slip", "pattern": "Patterns", "price-up": "Price rises",
    "car": "Car service and tyres", "year-review": "Year in review", "mind": "A moment for you",
    # NEXT_VERSION (push/events.py)
    "security": "Sign-ins, passkeys and devices", "updated": "SirisOS updated", "update-ready": "A new version waiting", "app-back": "An app is back",
    "night": "Last night's sleep", "sleep-owed": "Sleep owed", "habits": "Habits left today", "habit-run": "Habit runs and goals",
    "gym-record": "New bests", "gym-missed": "A missed workout", "gym-lighter": "A lighter week", "goal-reached": "Goals reached", "walk": "New walks",
    "work-break": "Time for a break", "site-visit": "A site visit left open", "budget-over": "Budget lines gone over", "budget-sort": "Spends to sort",
    "dinner": "Tonight's dinner", "today-tasks": "Today's tasks", "power-day": "A day of heavy power use", "memory": "One year ago",
    "decision": "How decisions turned out",
}
# NEXT_VERSION: how Inbox → Notifications groups them. A kind that isn't here is under "Everything else".
GROUPS: dict[str, tuple[str, ...]] = {
    "SirisAI and your day": ("inbox", "ask", "brief", "task", "today-tasks", "stale-tasks", "repeats", "together", "wrapup", "review", "recap", "memory",
                             "decision", "goals", "goal-steer", "goal-reached", "pattern", "catchup", "gifts", "read-later", "year-review"),
    "Health and habits": ("night", "sleep-owed", "rested", "nudge", "sirisai-wind-down", "sirisai-bedtime", "bedroom", "habits", "habit-run", "mind"),
    "Training and walks": ("gym", "gym-record", "gym-missed", "gym-lighter", "walk", "shoes", "weekend", "hot-day"),
    "Work": ("work-wrapup", "work-break", "tracker-focus", "tracker-still", "tracker-stopped", "site-visit", "odometer", "career", "standard-updated"),
    "Money": ("budget-over", "budget-sort", "spending", "cashflow", "price-up", "renewal", "returns"),
    "Home and travel": ("dinner", "bins", "garden", "plants", "plant-check", "homejob", "appliance", "home-watch", "power-day", "energy-story", "car", "fuel",
                        "travel", "picks"),
    "SirisOS and security": ("security", "breach", "netdev", "internet-slow", "ups", "app-back", "updated", "update-ready", "job-failing", "job-stale", "feed-stale",
                             "slow-screen"),
}
_HHMM = re.compile(r"(?:T|\b)([01]\d|2[0-3]):([0-5]\d)")


def _path():
    return json_store.data_path("SIRISOS_PUSH_SMART_PATH", "push-smart.json")


def load() -> dict[str, Any]:
    doc = json_store.read(_path(), {}) or {}
    for k, v in (("on", True), ("cap", DEFAULT_CAP), ("seen", {}), ("active", {}), ("busy_until", None), ("inapp", []),
                 ("later", []), ("kinds", {}), ("pending", {}), ("log", []), ("today", {"date": None, "count": 0}), ("context", {})):
        doc.setdefault(k, v)
    doc.pop("channels", None)  # 12.45 to 12.54: web push and the app switched separately; web push is archived now
    return doc


def save(doc: dict[str, Any]) -> None:
    json_store.write(_path(), doc)


def kind(key: str) -> str:
    return str(key).split(":", 1)[0]


def _utc(now: datetime) -> datetime:
    return now.astimezone(timezone.utc)


def _iso(now: datetime) -> str:
    return _utc(now).isoformat(timespec="seconds")


def _parse(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


# -- what the app tells us ------------------------------------------------------------------------------------------

def mark_seen(keys: list[str], now: datetime) -> int:
    """Cards on screen. A pending push of the same key counts as opened (you saw it in the app)."""
    doc = load()
    at = _iso(now)
    keys = [k for k in dict.fromkeys(keys) if isinstance(k, str) and 0 < len(k) <= 160][:50]
    for k in keys:
        doc["seen"][k] = at
        _engaged(doc, k)
    doc["inapp"] = [m for m in doc["inapp"] if m["key"] not in keys]
    cutoff = _iso(now - timedelta(days=21))
    doc["seen"] = {k: v for k, v in doc["seen"].items() if v >= cutoff}
    save(doc)
    return len(keys)


def opened(key: str, now: datetime) -> bool:
    doc = load()
    if key not in doc["pending"]:
        return False
    _engaged(doc, key)
    doc["seen"][key] = _iso(now)
    save(doc)
    return True


def _engaged(doc: dict[str, Any], key: str) -> None:
    if key in doc["pending"]:
        doc["pending"].pop(key)
        k = doc["kinds"].setdefault(kind(key), {})
        k["opened"] = k.get("opened", 0) + 1
        k["streak"] = 0
        _log(doc, key, "opened")


def heartbeat(device: str, endpoint: str | None, label: str | None, focus_until: str | None, now: datetime) -> list[dict[str, Any]]:
    """The app is open on this device. Returns the banners waiting to show."""
    doc = load()
    doc["active"][device[:80]] = {"at": _iso(now), "endpoint": endpoint, "label": (label or "")[:60]}
    cutoff = _iso(now - timedelta(days=30))
    doc["active"] = {k: v for k, v in doc["active"].items() if v["at"] >= cutoff}
    until = _parse(focus_until)
    if until and until > _utc(now):
        doc["busy_until"] = _utc(until).isoformat(timespec="seconds")
    elif focus_until is None and doc.get("busy_source") == device:
        doc["busy_until"] = None
    if until:
        doc["busy_source"] = device
    doc["inapp"] = [m for m in doc["inapp"] if m["at"] >= _iso(now - timedelta(hours=12))]
    save(doc)
    return list(doc["inapp"])


def using_now(doc: dict[str, Any], now: datetime) -> bool:
    cutoff = _iso(now - timedelta(minutes=ACTIVE_MINUTES))
    return any(v["at"] >= cutoff for v in doc["active"].values())


def latest_endpoint(doc: dict[str, Any]) -> str | None:
    """The subscribed device used most recently, if the app knows its push endpoint."""
    have = [v for v in doc["active"].values() if v.get("endpoint")]
    return max(have, key=lambda v: v["at"])["endpoint"] if have else None


# -- context: asleep, busy, at home ------------------------------------------------------------------------------------

async def context(hub: Any, now: datetime) -> dict[str, Any]:
    """Bedtime, waking time, today's timed events and presence, from SirisAI. Kept ten minutes (only asked when
    there's something to send)."""
    from app.hub import sirisai_api

    doc = load()
    ctx = doc["context"]
    if ctx.get("at") and ctx["at"] >= _iso(now - timedelta(minutes=10)):
        return ctx
    local = now
    day = local.date()
    try:
        health = await sirisai_api.get(hub, "/siris/hub/v1/health/overview", timeout=8.0) or {}
    except Exception:  # noqa: BLE001
        quiet.note()
        health = {}
    try:
        cal = await sirisai_api.get(hub, "/siris/hub/v1/calendar", params={"start": day.isoformat(), "end": (day + timedelta(days=1)).isoformat()}, timeout=8.0) or {}
    except Exception:  # noqa: BLE001
        quiet.note()
        cal = {}
    try:
        presence = await sirisai_api.get(hub, "/siris/hub/v1/presence", timeout=5.0)
    except Exception:  # noqa: BLE001
        quiet.note()
        presence = None
    bed = _hhmm(((health.get("bedtime") or {}).get("bedtime")) if isinstance(health.get("bedtime"), dict) else None)
    wake = _hhmm((((health.get("sleep") or {}).get("last_night") or {}).get("end")) if isinstance(health.get("sleep"), dict) else None)
    events = [{"start": e["start"], "end": e["end"]} for e in (cal.get("events") or [])
              if isinstance(e, dict) and e.get("start") and e.get("end") and not e.get("all_day") and "T" in str(e["start"])]
    ctx = {"at": _iso(now), "bed": bed or "22:30", "wake": wake or "06:30", "slept": bool(wake), "events": events,
           "home": (presence or {}).get("home") if isinstance(presence, dict) else None}
    doc["context"] = ctx
    save(doc)
    return ctx


def _hhmm(text: str | None) -> str | None:
    m = _HHMM.search(text or "")
    return f"{m.group(1)}:{m.group(2)}" if m else None


def asleep(ctx: dict[str, Any], local: datetime) -> bool:
    t, bed, wake = local.strftime("%H:%M"), ctx.get("bed") or "22:30", ctx.get("wake") or "06:30"
    # Half an hour's grace after bedtime for the wind-down; waking is the end of last night's sleep.
    return (t >= bed or t < wake) if bed > wake else (bed <= t < wake)


def busy_until(doc: dict[str, Any], ctx: dict[str, Any], now: datetime) -> datetime | None:
    """The end of a meeting or focus block happening now."""
    ends = []
    focus = _parse(doc.get("busy_until"))
    if focus and focus > _utc(now):
        ends.append(focus)
    for e in ctx.get("events") or []:
        s, f = _parse(e["start"]), _parse(e["end"])
        if s and f and s <= _utc(now) < f and f - s <= timedelta(hours=10):
            ends.append(f)
    return max(ends) if ends else None


# -- per kind: how it's going, and your choice --------------------------------------------------------------------------

def mode(doc: dict[str, Any], k: str) -> str:
    """normal | roundup | off: your choice, or roundup when it's been ignored."""
    entry = doc["kinds"].get(k) or {}
    choice = entry.get("mode") or "auto"
    if choice != "auto":
        return choice
    return "roundup" if entry.get("demoted") and not k.startswith(EXPLICIT) else "normal"


def set_mode(k: str, choice: str) -> dict[str, Any]:
    if choice not in ("auto", "normal", "roundup", "off"):
        raise ValueError("Choose auto, normal, roundup or off.")
    doc = load()
    entry = doc["kinds"].setdefault(k, {})
    entry["mode"] = choice
    if choice in ("auto", "normal"):
        entry["demoted"] = False
        entry["streak"] = 0
    save(doc)
    return report(datetime.now(timezone.utc))


def change(on: bool | None = None, cap: int | None = None) -> None:
    doc = load()
    if on is not None:
        doc["on"] = on
    if cap is not None:
        doc["cap"] = max(1, min(30, int(cap)))
    save(doc)


def _ignored(doc: dict[str, Any], now: datetime) -> None:
    """Pushes not opened within IGNORED_AFTER_HOURS count against their kind."""
    cutoff = _iso(now - timedelta(hours=IGNORED_AFTER_HOURS))
    for key, at in list(doc["pending"].items()):
        if at < cutoff:
            doc["pending"].pop(key)
            entry = doc["kinds"].setdefault(kind(key), {})
            entry["streak"] = entry.get("streak", 0) + 1
            entry["ignored"] = entry.get("ignored", 0) + 1
            if entry["streak"] >= IGNORED_STREAK and not kind(key).startswith(EXPLICIT) and (entry.get("mode") or "auto") == "auto":
                if not entry.get("demoted"):
                    entry["demoted"] = True
                    entry["demoted_at"] = _iso(now)
            _log(doc, key, "ignored")


def _log(doc: dict[str, Any], key: str, what: str, now: datetime | None = None) -> None:
    doc["log"] = [*doc["log"], {"key": key, "what": what, "at": _iso(now or datetime.now(timezone.utc))}][-800:]


def _titles(doc: dict[str, Any], msgs: list[dict[str, Any]]) -> None:
    """12.12: what each notification said, for the notification log (only keys still in the log are kept)."""
    titles = doc.setdefault("titles", {})
    for m in msgs:
        if m.get("key") and m.get("title"):
            titles[m["key"]] = str(m["title"])[:140]
    if len(titles) > 900:
        keep = {e["key"] for e in doc["log"]}
        doc["titles"] = {k: v for k, v in titles.items() if k in keep}


# What each step in the log means, in words (12.12).
WHY = {
    "pushed": "Sent to your phone", "opened": "Opened", "ignored": "Sent, not opened", "seen": "Not sent: you'd seen it in the app",
    "off": "Not sent: this kind is turned off", "in the app": "Shown as a banner in the app instead (you were using it)",
    "roundup": "Held for the roundup", "asleep: morning roundup": "Held while you were asleep, for the morning roundup",
    "busy: after": "Held until your meeting or focus block ended", "waiting for home": "Held until someone was home",
}


def log_view(now: datetime, days: int = 7) -> list[dict[str, Any]]:
    """12.12: every notification of the last `days`, newest first: what it said and each thing that happened to it, and why."""
    doc = load()
    cutoff = _iso(now - timedelta(days=days))
    by: dict[str, dict[str, Any]] = {}
    for e in doc["log"]:
        if e["at"] < cutoff:
            continue
        item = by.setdefault(e["key"], {"key": e["key"], "kind": kind(e["key"]), "label": LABELS.get(kind(e["key"]), kind(e["key"]).replace("-", " ").capitalize()),
                                        "title": (doc.get("titles") or {}).get(e["key"]), "steps": []})
        item["steps"].append({"at": e["at"], "what": e["what"], "why": WHY.get(e["what"], e["what"])})
    out = sorted(by.values(), key=lambda x: x["steps"][-1]["at"], reverse=True)
    for item in out:
        item["outcome"] = item["steps"][-1]["why"]
        item["at"] = item["steps"][-1]["at"]
    return out


# -- the routing ------------------------------------------------------------------------------------------------------

def lapsed(m: dict[str, Any], now: datetime | None = None) -> bool:
    """NEXT_VERSION: past the time it was any use (tonight's dinner, once dinner's over)."""
    until = _parse(m.get("until"))
    return bool(until and until < _utc(now or datetime.now(timezone.utc)))


async def still_true(hub: Any, msgs: list[dict[str, Any]], today: date, now: datetime | None = None) -> list[dict[str, Any]]:
    """Drop held notifications that no longer apply."""
    if not msgs:
        return msgs
    keep = [m for m in msgs if not lapsed(m, now)]
    if any(kind(m["key"]) == "inbox" for m in msgs):
        try:
            from app.attention import service as attention

            open_ids = {f"inbox:{i['id']}" for i in (await attention.inbox(hub))["items"]}
            keep = [m for m in keep if kind(m["key"]) != "inbox" or m["key"] in open_ids]
        except Exception:  # noqa: BLE001 - can't check: keep it
            quiet.note()
            pass
    if any(kind(m["key"]) == "garden" for m in keep):
        from app.outdoors import garden

        if garden.load().get("last_watered") == today.isoformat():
            keep = [m for m in keep if kind(m["key"]) != "garden"]
    if any(kind(m["key"]) == "plants" for m in keep):  # watered while it waited for you to be home
        from app.plants import service as plants

        if not (await plants.overview(hub, today))["due"]:
            keep = [m for m in keep if kind(m["key"]) != "plants"]
    return keep


def already_seen(doc: dict[str, Any], key: str, now: datetime | None = None) -> bool:
    """Seen in the app, so it needn't be pushed. A reminder at a time you chose counts only if seen within the last
    EXPLICIT_SEEN_HOURS: seeing it the night before isn't seeing the reminder."""
    at = doc["seen"].get(key)
    if not at:
        return False
    if kind(key).startswith(EXPLICIT):
        when = _parse(at)
        return bool(when and when >= _utc(now or datetime.now(timezone.utc)) - timedelta(hours=EXPLICIT_SEEN_HOURS))
    return True


def seen_filter(doc: dict[str, Any], msgs: list[dict[str, Any]], now: datetime | None = None) -> list[dict[str, Any]]:
    return [m for m in msgs if not already_seen(doc, m["key"], now)]


async def route(hub: Any, fresh: list[dict[str, Any]], now: datetime) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    """Sort new notifications: (send now, for the roundup, keys done with). Waiting ones are kept here."""
    from app.push import digest

    doc = load()
    done: list[str] = []
    if not doc["on"]:
        now_, later = digest.split(fresh)
        return now_, later, []
    if not fresh and not _any_due(doc, now):
        _ignored(doc, now)
        save(doc)
        return [], [], []
    ctx = await context(hub, now)
    doc = load()  # context() saved it
    _ignored(doc, now)
    released = await still_true(hub, seen_filter(doc, _release(doc, now), now), now.date(), now)
    candidates = fresh + released
    _titles(doc, candidates)
    send, roundup = [], []
    local = now
    for m in candidates:
        k = kind(m["key"])
        urgent = m.get("urgency") == "high"
        explicit = k.startswith(EXPLICIT)
        choice = mode(doc, k)
        if choice == "off" and not urgent:
            done.append(m["key"]); _log(doc, m["key"], "off", now)
            continue
        if already_seen(doc, m["key"], now):
            done.append(m["key"]); _log(doc, m["key"], "seen", now)
            continue
        if urgent:
            send.append(m)
            continue
        if k in HOME_ONLY and ctx.get("home") is False:
            _later(doc, m, now, need_home=True); done.append(m["key"]); _log(doc, m["key"], "waiting for home", now)
            continue
        if not explicit and asleep(ctx, local):
            roundup.append(m); _log(doc, m["key"], "asleep: morning roundup", now)
            continue
        if not explicit:
            until = busy_until(doc, ctx, now)
            if until:
                _later(doc, m, now, until=until); done.append(m["key"]); _log(doc, m["key"], "busy: after", now)
                continue
        if choice == "roundup":
            roundup.append(m); _log(doc, m["key"], "roundup", now)
            continue
        send.append(m)
    save(doc)
    # The roundup's own rules (what can wait) for the rest, then the cap.
    always = {k for k, v in doc["kinds"].items() if v.get("mode") == "normal"}  # "Always" means now, not the next roundup
    straight, wait = digest.split(send, always)
    roundup += wait
    return straight, roundup, done


# What's kept of a notification that waits. NEXT_VERSION: its buttons too; they're signed when it goes out.
HELD = ("key", "topic", "title", "body", "url", "urgency", "target", "actions", "until")


def _later(doc: dict[str, Any], m: dict[str, Any], now: datetime, until: datetime | None = None, need_home: bool = False) -> None:
    if any(x["msg"]["key"] == m["key"] for x in doc["later"]):
        return
    doc["later"].append({"msg": {k: m.get(k) for k in HELD},
                         "until": _utc(until).isoformat(timespec="seconds") if until else None, "home": need_home, "at": _iso(now)})


def _any_due(doc: dict[str, Any], now: datetime) -> bool:
    home = (doc.get("context") or {}).get("home")
    # Someone waiting for home: ask again (presence is kept ten minutes, so this is cheap).
    return any((x.get("until") and x["until"] <= _iso(now)) or x.get("home") for x in doc["later"])


def _release(doc: dict[str, Any], now: datetime) -> list[dict[str, Any]]:
    """Waiting notifications whose wait is over: the meeting ended, or someone's home. Old ones lapse."""
    out, keep = [], []
    home = (doc.get("context") or {}).get("home")
    for x in doc["later"]:
        if x["at"] < _iso(now - timedelta(hours=LATER_HOURS)):
            continue
        over = (x.get("until") and x["until"] <= _iso(now)) or (x.get("home") and home is not False)
        (out if over else keep).append(x)
    doc["later"] = keep
    return [{"target": None, "actions": [], **x["msg"]} for x in out]


def deliver_plan(msgs: list[dict[str, Any]], now: datetime) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Of the notifications to send now: (push, banner in the app). Also applies the daily cap; what's over it
    goes back for the roundup (returned in push with `hold: True`)."""
    doc = load()
    if not doc["on"]:
        return msgs, []
    push, banners = [], []
    local_day = now.date().isoformat()
    if doc["today"].get("date") != local_day:
        doc["today"] = {"date": local_day, "count": 0}
    active = using_now(doc, now)
    for m in msgs:
        urgent = m.get("urgency") == "high"
        explicit = kind(m["key"]).startswith(EXPLICIT)
        if already_seen(doc, m["key"], now):
            continue
        if active and not urgent and not explicit:
            banners.append(m)
            continue
        if active and explicit:
            banners.append(m)  # 11.8.0: shown where you are and pushed: the open app may be a screen you've walked away from
        if not urgent and not kind(m["key"]).startswith(EXPLICIT) and not m["key"].startswith("digest:") and doc["today"]["count"] >= doc["cap"]:
            push.append(m | {"hold": True})
            continue
        if not urgent:
            doc["today"]["count"] += 1
        push.append(m)
    at = _iso(now)
    have = {b["key"] for b in doc["inapp"]}
    doc["inapp"] = [*doc["inapp"], *({"key": b["key"], "title": b["title"], "body": b.get("body") or "", "url": b.get("url") or "/", "at": at}
                                     for b in banners if b["key"] not in have)][-20:]
    for b in banners:
        _log(doc, b["key"], "in the app", now)
    save(doc)
    return push, banners


def targets(subs: list[Any], msg: dict[str, Any]) -> list[Any]:
    """Every device for urgent ones and reminders at a time you chose (11.8.0: the fuel stop went to the computer used
    last, not the phone in your pocket); otherwise the one used most recently (when the app knows it)."""
    if msg.get("urgency") == "high" or kind(msg.get("key", "")).startswith(EXPLICIT):
        return subs
    doc = load()
    if not doc["on"]:
        return subs
    latest = latest_endpoint(doc)
    one = [s for s in subs if s.endpoint == latest]
    return one or subs


def pushed(keys: list[str], now: datetime) -> None:
    doc = load()
    at = _iso(now)
    for key in keys:
        entry = doc["kinds"].setdefault(kind(key), {})
        entry["sent"] = entry.get("sent", 0) + 1
        doc["pending"][key] = at
        _log(doc, key, "pushed", now)
    save(doc)


def tag(msg: dict[str, Any]) -> str:
    """The lock-screen slot: a newer one of the same kind replaces the last, except per-item kinds."""
    k = kind(msg["key"])
    return msg["key"] if k in PER_ITEM or msg["key"].startswith("digest:") or msg["key"].startswith("push-check:") else f"kind:{k}"


def tick(now: datetime) -> None:
    doc = load()
    _ignored(doc, now)
    save(doc)


def report(now: datetime) -> dict[str, Any]:
    """The last seven days: per kind, pushed, opened (or seen in the app), ignored and how many were spared."""
    doc = load()
    cutoff = _iso(now - timedelta(days=7))
    week: dict[str, dict[str, int]] = {}
    for e in doc["log"]:
        if e["at"] < cutoff:
            continue
        w = week.setdefault(kind(e["key"]), {"pushed": 0, "opened": 0, "ignored": 0, "spared": 0})
        if e["what"] in ("pushed", "opened", "ignored"):
            w[e["what"]] += 1
        elif e["what"] in ("seen", "off", "in the app") or e["what"].startswith(("roundup", "asleep", "busy", "waiting")):
            w["spared"] += 1
    # NEXT_VERSION: every kind there is, so one can be turned off (or made Always) before it first comes.
    kinds = sorted(set(week) | set(LABELS) - {"digest", "timesheet", "push-check"} | {k for k, v in doc["kinds"].items() if v.get("mode") not in (None, "auto") or v.get("demoted")})
    rows = []
    for k in kinds:
        entry = doc["kinds"].get(k) or {}
        w = week.get(k) or {"pushed": 0, "opened": 0, "ignored": 0, "spared": 0}
        rows.append({"kind": k, "label": LABELS.get(k, k.replace("-", " ").capitalize()), **w, "mode": entry.get("mode") or "auto",
                     "effective": mode(doc, k), "demoted": bool(entry.get("demoted")), "explicit": k.startswith(EXPLICIT),
                     "group": next((g for g, ks in GROUPS.items() if k in ks), "Everything else")})
    rows.sort(key=lambda r: (-r["pushed"], r["label"]))
    totals = {x: sum(r[x] for r in rows) for x in ("pushed", "opened", "ignored", "spared")}
    return {"on": doc["on"], "cap": doc["cap"], "kinds": rows, "groups": [*GROUPS, "Everything else"], "week": totals, "using_now": using_now(doc, now),
            "devices": len(doc["active"]), "waiting": len(doc["later"])}


async def prune_held(hub: Any, held: list[dict[str, Any]], today: date, now: datetime | None = None) -> list[dict[str, Any]]:
    """The roundup's waiting notifications, less those seen or no longer true."""
    doc = load()
    if not doc["on"]:
        return held
    keep = seen_filter(doc, held)
    for m in held:
        if m not in keep:
            _log(doc, m["key"], "seen")
    save(doc)
    return await still_true(hub, keep, today, now)
