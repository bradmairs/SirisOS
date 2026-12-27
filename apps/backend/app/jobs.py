"""What runs in the background, and how fresh the data is (12.7).

**Jobs**: every background loop says when it ran, how long it took, whether it worked and why not
(`with jobs.track("weather"): ...`). The Jobs page shows each one: running fine, failing (with the error), stale
(it hasn't run for STALE_TIMES its interval: the loop may have died), or off. Kept in jobs.json, so a restart
doesn't forget a failure.

**Feeds**: the data that comes from outside (Apple Health, the bank, SirisAI, backups) and how old the newest is.
Cards show it ("as of 2 days ago"), and a feed past its own limit is flagged.

A job failing FAIL_ALERT times in a row, or a feed going stale, sends one notification (topic "apps").

**Turning one off** (12.72): each job can be switched off on the Jobs page, and stays off through a restart and an update
(jobs-off.json). Its loop keeps turning but does nothing: the first line inside `track` is `check_on(name)`. A job that's
off is never failing or stale, and one with a parent is off when its parent is.
"""

from __future__ import annotations

import threading
import time
import traceback
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Iterator

from app import quiet
from app.services import json_store

STALE_TIMES = 3
FAIL_ALERT = 3
SAVE_EVERY_S = 300

# name: (label, what it does, how often it runs in seconds, parent)
JOBS: dict[str, tuple[str, str, int, str | None]] = {
    "push": ("Notifications", "Works out and sends phone notifications.", 60, None),
    "status": ("App status history", "Checks every app on Home and keeps its history.", 300, None),
    "backup": ("Nightly backup", "Backs up SirisOS's data each night (checked every 15 minutes), and test-restores it weekly.", 900, None),
    "power": ("Power and standby", "Reads power use and turns plugs off overnight and when you're away.", 300, None),
    "ups": ("UPS", "Asks the UPS whether the house is on mains or battery.", 30, None),
    "watch": ("SirisAI watch", "Checks SirisAI is answering.", 60, None),
    "gym-resend": ("Workouts to SirisAI", "Sends SirisAI any workouts it missed while it was down.", 300, None),
    "selftest": ("Daily self-test", "Checks SirisOS's own screens and data once a day.", 900, None),
    "standards": ("Standards updates", "Looks for new versions of your engineering standards (weekly).", 1800, None),
    "photo-receipts": ("Receipts from photos", "Reads the receipts your iPhone finds in Apple Photos and files them.", 60, None),
    "trails": ("SirisTrail", "Names new walks, then the jobs below, every ten minutes.", 600, None),
    "trails-naming": ("Walk names", "Names walks from OpenStreetMap.", 600, "trails"),
    "trails-weather": ("Walk weather", "Looks up the weather on each walk (Open-Meteo).", 600, "trails"),
    "trails-wishlist": ("Wishlist", "Finishes looking up tracks and ticks off ones you've walked.", 600, "trails"),
    "trails-streets": ("Streets explored", "Looks up a suburb's streets (OpenStreetMap), one a run.", 600, "trails"),
    "trails-photos": ("Walk photos from Immich", "Adds the photos you took on each walk from Immich (off until SIRISOS_IMMICH_URL and _API_KEY are set).", 600, "trails"),
}
_lock = threading.Lock()
_mem: dict[str, dict[str, Any]] = {}
_last_save = 0.0


# 12.12: each source of notifications, checked every minute with the notifications (push/notifier._source). One that
# fails shows here with its error, and on Home, instead of the reminder quietly not coming.
REMINDERS: dict[str, str] = {
    "inbox": "Inbox alerts", "jobs": "Job and feed alerts", "standards": "Standards updates", "wrapup": "Wrap up your day",
    "review": "Weekly review", "work": "Wrap up work", "cashflow": "Money before pay",
    "travel": "Trips", "goals": "Goals", "bins": "Bin night", "weekend": "Weekend outside", "garden": "Garden", "plants": "Plants to water", "shoes": "Shoes worn out", "hot-day": "Hot day plan",
    "fuel": "Fuel on the way", "bedroom": "Bedroom before bed", "internet": "Slow internet", "catchups": "Catch-ups",
    "price-rises": "Price rises", "goals-steer": "Goals that slip", "patterns": "Patterns", "recap": "Monthly recap",
    "tasks": "Tasks at their time", "maintenance": "Jobs around the house", "network": "New network devices", "ups": "Power cuts",
    "nudges": "Nudges", "pay-reminders": "Pay day reminders", "renewals": "Renewals", "mind": "Mind",
    "gym": "SETSTRA reminders", "career": "Career", "extras": "12.12's checks", "home-watch": "Something's not right at home",
    "stale-tasks": "Tasks that keep slipping", "repeats": "Things that repeat",
    "spending": "Did you mean to?", "together": "Usually comes next", "energy-story": "Your week's power", "picks": "This weekend's picks",
    "read-later": "Read later", "returns": "Return windows", "appliance": "Appliances finishing", "gifts": "Gift ideas",
    "breach": "Data breach watch", "tracker": "Still on this job?", "odometer": "Odometer on work trips", "car": "Car service and tyres",
    "year-review": "Year in review", "rested": "How rested do you feel?", "speed": "Screens getting slower",
}
def _event_labels() -> dict[str, str]:
    from app.push import events

    return {name: label for name, (label, _) in events.SOURCES.items()}


REMINDERS |= _event_labels()  # 12.89.0
for _name, _label in REMINDERS.items():
    JOBS[f"reminder-{_name}"] = (f"Reminder: {_label}", "Works out whether this notification is due.", 60, "push")

# What you'd miss, said before one of these is turned off. The rest go straight off.
WARN: dict[str, str] = {
    "push": "Every notification from SirisOS stops, including SirisAI's alerts and every reminder below.",
    "reminder-inbox": "SirisAI's alerts, security ones included, stop coming to your phone. They still show in the Inbox.",
    "reminder-jobs": "You won't be told when a background job fails or data stops coming in.",
    "reminder-network": "You won't be told when a new device joins your network.",
    "reminder-home-watch": "You won't be told about a door left open, a warm fridge or a leak.",
    "reminder-breach": "You won't be told when your email turns up in a data breach.",
    "ups": "You won't be told about a power cut, and it isn't added to the list.",
    "reminder-security": "You won't be told when a passkey or device is added, or when someone keeps getting the password wrong.",
    "reminder-ups": "You won't be told about a power cut.",
    "backup": "SirisOS's data is no longer backed up each night.",
    "watch": "You won't be told when SirisAI stops answering.",
    "selftest": "SirisOS stops checking its own screens and data each morning.",
    "gym-resend": "Workouts SirisAI missed while it was down aren't sent again.",
    "power": "Power use isn't recorded, so its history has a gap, and nothing is switched off overnight or when you're away.",
    "status": "App history has a gap for as long as it's off.",
}
# Only holds the reminders that each have a switch of their own.
NO_SWITCH = frozenset({"reminder-extras"})


class TurnedOff(Exception):
    """Raised inside `track` by a job that's off, and swallowed there: nothing ran, so there's nothing to record."""


def _path():
    return json_store.data_path("SIRISOS_JOBS_PATH", "jobs.json")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _load() -> None:
    if not _mem:
        raw = json_store.read(_path(), {})
        _mem.update((raw if isinstance(raw, dict) else {}).get("jobs") or {})


def _save(force: bool = False) -> None:
    global _last_save
    if force or time.monotonic() - _last_save > SAVE_EVERY_S:
        _last_save = time.monotonic()
        try:
            json_store.write(_path(), {"jobs": _mem})
        except OSError:
            pass


def _off_path():
    return json_store.data_path("SIRISOS_JOBS_OFF_PATH", "jobs-off.json")


def turned_off() -> dict[str, str]:
    """{job: when you turned it off}. Can't be read: nothing is off, since a job that runs is the safer mistake."""
    try:
        raw = json_store.read(_off_path(), {})
    except (OSError, ValueError):
        return {}
    return {k: str(v) for k, v in raw.items() if k in JOBS} if isinstance(raw, dict) else {}


def is_off(name: str, off: dict[str, str] | None = None) -> bool:
    off = turned_off() if off is None else off
    parent = JOBS.get(name, (None, None, None, None))[3]
    return name in off or (parent is not None and parent in off)


def check_on(name: str) -> None:
    """The first line of a job, inside `track`: goes no further when it's been turned off."""
    if is_off(name):
        raise TurnedOff(name)


def switch(name: str, on: bool) -> None:
    if name not in JOBS:
        raise KeyError(name)
    if name in NO_SWITCH:
        raise ValueError("That one only holds other jobs. Turn those off one by one.")
    if not _enabled().get(name, True) and on:
        raise ValueError("That one is off in SirisOS's settings on the server, so it can't be turned on here.")
    with _lock:
        _load()
        off = turned_off()
        if on:
            off.pop(name, None)
            for n, (_, _, _, parent) in JOBS.items():   # it hasn't run while it was off: that isn't "stopped"
                if name in (n, parent) and n in _mem:
                    _mem[n].pop("last_run", None)
                    _mem[n]["streak"] = 0
        else:
            off.setdefault(name, _now().isoformat(timespec="seconds"))
        json_store.write(_off_path(), off)
        _save(force=True)
    if name == "watch" and not on:
        from app.hub import watch

        watch._silent_since = None  # noqa: SLF001 - its "isn't answering" card would never clear


@contextmanager
def track(name: str) -> Iterator[dict[str, Any]]:
    """Wrap one pass of a job. `note["detail"] = "60 walks"` says what it did. Errors are recorded and raised again."""
    note: dict[str, Any] = {}
    started = time.monotonic()
    try:
        yield note
    except TurnedOff:
        return
    except BaseException as exc:
        if type(exc).__name__ == "CancelledError":
            raise
        finished(name, False, time.monotonic() - started, f"{type(exc).__name__}: {exc}"[:400], note.get("detail"),
                 "".join(traceback.format_exception_only(type(exc), exc))[-400:])
        raise
    else:
        finished(name, True, time.monotonic() - started, None, note.get("detail"))


def finished(name: str, ok: bool, seconds: float, error: str | None = None, detail: str | None = None, trace: str | None = None) -> None:
    with _lock:
        _load()
        j = _mem.setdefault(name, {"runs": 0, "failures": 0})
        now = _now().isoformat(timespec="seconds")
        was_failing = bool(j.get("streak"))
        j["runs"] = j.get("runs", 0) + 1
        j["last_run"] = now
        j["seconds"] = round(seconds, 2)
        if detail is not None:
            j["detail"] = str(detail)[:200]
        if ok:
            j["last_ok"] = now
            j["streak"] = 0
        else:
            j["failures"] = j.get("failures", 0) + 1
            j["streak"] = j.get("streak", 0) + 1
            j["last_error"] = {"at": now, "error": error, "trace": trace}
        _save(force=(not ok) or was_failing)


def state(name: str, now: datetime | None = None, enabled: bool = True) -> str:
    """ok, failing, stale, waiting (never run yet) or off."""
    if not enabled:
        return "off"
    j = _mem.get(name) or {}
    if not j.get("last_run"):
        return "waiting"
    if j.get("streak"):
        return "failing"
    every = JOBS.get(name, ("", "", 600, None))[2]
    if (now or _now()) - datetime.fromisoformat(j["last_run"]) > timedelta(seconds=every * STALE_TIMES + 120):
        return "stale"
    return "ok"


def _enabled() -> dict[str, bool]:
    """Which loops this SirisOS starts (entrypoint.lifespan's rules)."""
    import os

    from app import selftest
    from app.backup import service as backups
    from app.hub import watch
    from app.power import service as power
    from app.push import notifier
    from app.trails import places

    from app.photo_receipts import service as photo_receipts
    from app.ups import service as ups

    out = {"push": notifier.enabled(), "status": os.getenv("SIRISOS_STATUS_SAMPLER", "1") not in ("0", "false", "no"),
           "backup": backups.enabled(), "power": power.enabled(), "watch": watch.enabled(), "gym-resend": watch.enabled(),
           "selftest": selftest.enabled(), "standards": os.getenv("SIRISOS_STANDARDS_UPDATES", "on").lower() not in ("off", "0", "false"),
           "trails": places.enabled(), "ups": bool(ups.load().get("host")),
           "photo-receipts": photo_receipts.enabled()}
    for name, (_, _, _, parent) in JOBS.items():
        if parent:
            out[name] = out.get(parent, True)
    from app.trails import immich

    out["trails-photos"] = out.get("trails", True) and immich.configured()
    return out


def jobs(now: datetime | None = None) -> list[dict[str, Any]]:
    now = now or _now()
    with _lock:
        _load()
        on, off = _enabled(), turned_off()
        return [{"id": name, "label": label, "what": what, "every_s": every, "parent": parent,
                 "state": state(name, now, on.get(name, True) and not is_off(name, off)),
                 # 12.72: turned off by you (`parent_off`: by its parent's switch), and what you'd miss
                 "turned_off": off.get(name), "parent_off": parent in off, "can_switch": on.get(name, True) and name not in NO_SWITCH, "warning": WARN.get(name),
                 **{k: v for k, v in (_mem.get(name) or {}).items()}} for name, (label, what, every, parent) in JOBS.items()]


# -- feeds ---------------------------------------------------------------------------------------------------------

def _iso(value: Any) -> str | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    if dt.tzinfo is None:
        from app.brief.service import zone

        dt = dt.replace(tzinfo=zone())
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def _feed(fid: str, label: str, at: Any, stale_h: float | None, url: str, what: str, now: datetime) -> dict[str, Any]:
    when = _iso(at)
    age_h = round((now - datetime.fromisoformat(when)).total_seconds() / 3600, 1) if when else None
    stale = stale_h is not None and (age_h is None or age_h > stale_h)
    return {"id": fid, "label": label, "at": when, "age_hours": age_h, "stale_after_hours": stale_h, "stale": stale, "url": url, "what": what}


def feeds(now: datetime | None = None) -> list[dict[str, Any]]:
    now = now or _now()
    out: list[dict[str, Any]] = []

    def add(fn) -> None:  # noqa: ANN001 - one feed failing never hides the others
        try:
            item = fn()
            if item:
                out.append(item)
        except Exception:  # noqa: BLE001
            quiet.note()
            pass

    def health() -> dict[str, Any] | None:
        from app.training import health_import

        s = health_import.status()
        if not s.get("has_key") and not s.get("last_ok"):
            return None
        return _feed("health", "Apple Health", (s.get("last_ok") or {}).get("at"), 36, "/fitness", "Health Auto Export's last delivery", now)

    def bank() -> dict[str, Any] | None:
        from app.budget import actuals

        imports = actuals.load().get("imports") or []
        if not imports:
            return None
        return _feed("bank", "Bank transactions", max(i.get("at") or "" for i in imports) or None, 24 * 10, "/budget", "Your last bank CSV import", now)

    def backup() -> dict[str, Any] | None:
        from app.backup import service as backups

        if not backups.enabled() or is_off("backup"):
            return None
        return _feed("backup", "Backups", backups.status(now).get("newest"), 36, "/status", "The newest backup", now)

    def walks() -> dict[str, Any] | None:
        from app.trails import service as trails

        w = trails.load()["walks"]
        if not w:
            return None
        newest = max(w, key=lambda x: x.get("added") or x["start"])
        return _feed("walks", "Walks", newest.get("added") or newest["start"], None, "/trails", "The last walk that came in", now)

    def sirisai() -> dict[str, Any] | None:
        from app.hub import watch

        if not watch.enabled():
            return None
        j = _mem.get("watch") or {}
        silent = watch._silent_since  # noqa: SLF001
        item = _feed("sirisai", "SirisAI", j.get("last_ok") if silent is None else silent.isoformat(), None, "/status",
                     "Answering" if silent is None else "Not answering since then", now)
        item["stale"] = silent is not None and (now - silent).total_seconds() > watch.ALERT_AFTER_S
        return item

    for fn in (health, bank, backup, walks, sirisai):
        add(fn)
    return out


def overview(now: datetime | None = None) -> dict[str, Any]:
    js, fs = jobs(now), feeds(now)
    return {"jobs": js, "feeds": fs, "problems": sum(j["state"] in ("failing", "stale") for j in js) + sum(f["stale"] for f in fs)}


def push_messages(now: datetime) -> list[dict[str, Any]]:
    """One notification per problem (its key includes when it started, so it's sent once)."""
    from app.push.notifier import message

    out = []
    for j in jobs(now):
        if j["state"] == "failing" and j.get("streak", 0) >= FAIL_ALERT:
            started = (j.get("last_ok") or "never")[:13]
            out.append(message(f"job-failing:{j['id']}:{started}", "apps", f"{j['label']} keeps failing",
                               (j.get("last_error") or {}).get("error") or "", "/jobs"))
        elif j["state"] == "stale":
            out.append(message(f"job-stale:{j['id']}:{(j.get('last_run') or '')[:13]}", "apps", f"{j['label']} has stopped running",
                               "It hasn't run for a while. Restarting SirisOS starts it again.", "/jobs"))
    for f in feeds(now):
        if f["stale"] and f["stale_after_hours"] is not None:
            out.append(message(f"feed-stale:{f['id']}:{(f['at'] or 'never')[:10]}", "apps", f"{f['label']} hasn't come in",
                               f"{f['what']} was {_ago(f['age_hours'])}." if f["age_hours"] is not None else f"Nothing from {f['label']} yet.", f["url"]))
    return out


def _ago(hours: float | None) -> str:
    if hours is None:
        return "never"
    if hours < 1:
        return "under an hour ago"
    if hours < 48:
        return f"{round(hours)} hours ago"
    return f"{round(hours / 24)} days ago"
