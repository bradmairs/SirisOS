"""The UPS (NEXT_VERSION): is the house on mains or battery, and how long is left?

A UPS plugged into a NAS or a computer is usually shared on the network by NUT (Network UPS Tools), on port 3493. SirisOS
asks it every 30 seconds, only ever reading: no user name or password, and nothing here can switch the UPS off.

- **Power cut:** one notification when it starts, one if the battery gets low, and one when the power's back. While it
  lasts it's in the Inbox too.
- **Not answering** for 10 minutes: one notification, since a power cut would now go unnoticed.
- **Battery wants replacing**, when the UPS says so.
- The last 50 power cuts are kept, with how long each was and how low the battery got.

Each machine still has to shut itself down (NUT's `upsmon` on it). SirisOS only shows which ones are listening.
Kept in ups.json: the address, what's happening now, and the power cuts.
"""

from __future__ import annotations

import asyncio
import re
import shlex
import time
from datetime import datetime, timezone
from typing import Any

from app import quiet
from app.services import json_store

PORT = 3493
CHECK_EVERY_SECONDS = 30
TIMEOUT_SECONDS = 5.0
GONE_AFTER_SECONDS = 600
BACK_FOR_SECONDS = 3600  # "the power's back" is only news for an hour
KEEP_CUTS = 50
MAX_LINES = 500
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
HOST = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.-]{0,252}$")

_live: dict[str, Any] = {}  # the last look, and why it failed if it did


class UpsError(Exception):
    """What went wrong, in words to show."""


def _path():
    return json_store.data_path("SIRISOS_UPS_PATH", "ups.json")


def load() -> dict[str, Any]:
    raw = json_store.read(_path(), {})
    doc = raw if isinstance(raw, dict) else {}
    doc.setdefault("cuts", [])
    return doc


def save(doc: dict[str, Any]) -> None:
    json_store.write(_path(), doc)


def reset() -> None:
    _live.clear()


# -- asking the UPS -------------------------------------------------------------------------------------------------


async def _ask(reader: asyncio.StreamReader, writer: asyncio.StreamWriter, question: str) -> list[list[str]]:
    """The rows of one LIST, as words."""
    writer.write(f"LIST {question}\n".encode())
    await writer.drain()
    rows: list[list[str]] = []
    for _ in range(MAX_LINES):
        line = (await reader.readline()).decode("utf-8", "replace").strip()
        if not line:
            raise UpsError("It stopped answering part way.")
        if line.startswith("ERR"):
            code = line[4:].split(" ")[0]
            raise UpsError({"ACCESS-DENIED": "It won't let SirisOS look. Allow this server's address where the UPS is shared.",
                            "UNKNOWN-UPS": "There's no UPS by that name there.", "DRIVER-NOT-CONNECTED": "The UPS's cable looks unplugged.",
                            "DATA-STALE": "It has lost touch with the UPS. Check the USB cable."}.get(code, f"It said {code}."))
        if line.startswith("END LIST"):
            return rows
        if not line.startswith("BEGIN LIST"):
            try:
                rows.append(shlex.split(line))
            except ValueError:
                continue
    raise UpsError("It sent more than a UPS would.")


async def _look(host: str, name: str | None) -> dict[str, Any]:
    reader, writer = await asyncio.open_connection(host, PORT)
    try:
        if not name:
            found = [r[1] for r in await _ask(reader, writer, "UPS") if len(r) > 1]
            if not found:
                raise UpsError("It answered, but there's no UPS plugged into it.")
            name = found[0]
        if not NAME.match(name):
            raise UpsError("It has a name SirisOS can't use.")
        values = {r[2]: r[3] for r in await _ask(reader, writer, f"VAR {name}") if len(r) > 3}
        try:
            clients = sorted({r[2] for r in await _ask(reader, writer, f"CLIENT {name}") if len(r) > 2})
        except UpsError:  # older ones can't say who's listening
            clients = None
        return {"name": name, "values": values, "clients": clients}
    finally:
        writer.close()


async def look(host: str, name: str | None = None) -> dict[str, Any]:
    try:
        return await asyncio.wait_for(_look(host, name), TIMEOUT_SECONDS)
    except (TimeoutError, asyncio.TimeoutError):
        raise UpsError(f"Nothing at {host} answered.") from None
    except OSError:
        raise UpsError(f"Nothing at {host} is sharing a UPS (port {PORT}).") from None


def _number(values: dict[str, str], key: str) -> float | None:
    try:
        return float(values[key])
    except (KeyError, ValueError):
        return None


def read(values: dict[str, str]) -> dict[str, Any]:
    """NUT's values as what matters. Watts are worked out from the load when the UPS doesn't say."""
    flags = values.get("ups.status", "").split()
    state = "off" if "OFF" in flags else "battery" if "OB" in flags or "FSD" in flags else "mains" if "OL" in flags else "unknown"
    seconds, load_, rated, watts = (_number(values, k) for k in ("battery.runtime", "ups.load", "ups.realpower.nominal", "ups.realpower"))
    if watts is None and load_ is not None and rated:
        watts = load_ * rated / 100
    whole = lambda n: None if n is None else round(n)  # noqa: E731
    model = values.get("device.model") or values.get("ups.model") or "UPS"
    return {"state": state, "low": "LB" in flags or "FSD" in flags, "charging": "CHRG" in flags, "replace_battery": "RB" in flags,
            "overloaded": "OVER" in flags, "model": model.strip(), "charge": whole(_number(values, "battery.charge")),
            "minutes_left": None if seconds is None else int(seconds // 60), "load": whole(load_), "watts": whole(watts),
            "volts": whole(_number(values, "input.voltage"))}


# -- what's happening -----------------------------------------------------------------------------------------------


def _stamp(now: float) -> str:
    return datetime.fromtimestamp(now, timezone.utc).isoformat(timespec="seconds")


def observe(doc: dict[str, Any], seen: dict[str, Any] | None, now: float) -> bool:
    """Fold one look into `doc` (None: it didn't answer). True when there's something to save."""
    before = {k: doc.get(k) for k in ("cut", "gone_since", "replace_since")}
    cut = dict(before["cut"]) if before["cut"] else None
    changed = False
    if seen is None:
        doc["gone_since"] = before["gone_since"] or now
        return doc["gone_since"] != before["gone_since"]
    doc["gone_since"] = None
    doc["replace_since"] = (before["replace_since"] or now) if seen["replace_battery"] else None
    if seen["state"] == "battery":
        cut = cut or {"start": now, "charge": seen["charge"], "minutes_left": seen["minutes_left"], "low_at": None}
        if seen["charge"] is not None and (cut["charge"] is None or seen["charge"] < cut["charge"]):
            cut["charge"] = seen["charge"]
        if seen["low"] and not cut["low_at"]:
            cut["low_at"] = now
        doc["cut"] = cut
    elif cut and seen["state"] == "mains":
        doc["cuts"] = [{"start": cut["start"], "end": now, "charge": cut["charge"]}, *doc["cuts"]][:KEEP_CUTS]
        doc["cut"] = None
        changed = True
    return changed or before != {k: doc.get(k) for k in before}


async def check(now: float | None = None) -> None:
    now = now or time.time()
    doc = load()
    if not doc.get("host"):
        return
    try:
        found = await look(doc["host"], doc.get("name"))
        seen: dict[str, Any] | None = read(found["values"])
        _live.update({"at": now, "seen": seen, "clients": found["clients"], "error": None})
    except UpsError as exc:
        seen = None
        _live["error"] = str(exc)
    if observe(doc, seen, now):
        save(doc)


async def loop() -> None:
    from app import jobs

    while True:
        try:
            if load().get("host"):
                with jobs.track("ups"):
                    jobs.check_on("ups")
                    await check()
        except Exception:  # noqa: BLE001 - keep the loop alive
            quiet.note()
        await asyncio.sleep(CHECK_EVERY_SECONDS)


# -- settings, the card, the inbox and the phone ----------------------------------------------------------------------


async def connect(host: str) -> None:
    """Looks before it saves, so a wrong address is said straight away."""
    host = host.strip()
    if not HOST.match(host):
        raise UpsError("Type the address of the machine the UPS is plugged into, like 192.0.2.10 or nas.local.")
    found = await look(host)
    doc = load()
    doc.update({"host": host, "name": found["name"], "cut": None, "gone_since": None, "replace_since": None})
    save(doc)
    reset()
    await check()


def disconnect() -> None:
    doc = load()
    doc.update({"host": None, "name": None, "cut": None, "gone_since": None, "replace_since": None})  # the power cuts stay
    save(doc)
    reset()


def _minutes(seconds: float) -> int:
    return max(1, round(seconds / 60))


def _long(seconds: float) -> str:
    m = _minutes(seconds)
    if m < 60:
        return f"{m} minute{'' if m == 1 else 's'}"
    h, m = divmod(m, 60)
    return f"{h} h {m} min" if m else f"{h} hour{'' if h == 1 else 's'}"


def view(now: float | None = None) -> dict[str, Any]:
    now = now or time.time()
    doc = load()
    cuts = [{"start": _stamp(c["start"]), "minutes": _minutes(c["end"] - c["start"]), "charge": c["charge"]} for c in doc["cuts"]]
    if not doc.get("host"):
        return {"set_up": False, "cuts": cuts}
    cut = doc.get("cut")
    seen = _live.get("seen")
    clients = _live.get("clients")
    return {"set_up": True, "host": doc["host"], "answering": bool(seen) and not _live.get("error"), "error": _live.get("error"),
            "at": _stamp(_live["at"]) if _live.get("at") else None, "now": seen,
            "cut": {"start": _stamp(cut["start"]), "minutes": _minutes(now - cut["start"])} if cut else None,
            # The machine it's plugged into listens to itself, as 127.0.0.1.
            "listening": None if clients is None else [doc["host"] if c in ("127.0.0.1", "::1", "localhost") else c for c in clients], "cuts": cuts}


def _watching(doc: dict[str, Any]) -> bool:
    """Not when its job is switched off: a power cut would never be seen to end."""
    from app import jobs

    return bool(doc.get("host")) and not jobs.is_off("ups")


def _left() -> str:
    seen = _live.get("seen") or {}
    parts = [f"{seen['charge']}% charged" if seen.get("charge") is not None else "",
             f"about {_long(seen['minutes_left'] * 60)} left" if seen.get("minutes_left") else ""]
    return ", ".join(p for p in parts if p)


def push_messages(now: float | None = None) -> list[dict[str, Any]]:
    from app.push.notifier import message

    now = now or time.time()
    doc = load()
    if not _watching(doc):
        return []
    out = []
    cut = doc.get("cut")
    if cut:
        left = _left()
        out.append(message(f"ups:cut:{int(cut['start'])}", "home", "Power cut: running on battery", f"The UPS is {left}." if left else "The UPS has taken over.", "/status", "high"))
        if cut.get("low_at"):
            out.append(message(f"ups:low:{int(cut['start'])}", "home", "The UPS battery is nearly out", "Anything listening to it is shutting down now.", "/status", "high"))
    elif doc["cuts"] and now - doc["cuts"][0]["end"] < BACK_FOR_SECONDS:
        last = doc["cuts"][0]
        out.append(message(f"ups:back:{int(last['start'])}", "home", "The power's back", f"It was out for {_long(last['end'] - last['start'])}."
                           + (f" The battery got down to {last['charge']}%." if last["charge"] is not None else ""), "/status", "high"))
    gone = doc.get("gone_since")
    if gone and now - gone >= GONE_AFTER_SECONDS:
        out.append(message(f"ups:gone:{int(gone)}", "home", "The UPS isn't answering", "You wouldn't be told about a power cut. " + (_live.get("error") or ""), "/status"))
    if doc.get("replace_since"):
        out.append(message(f"ups:battery:{int(doc['replace_since'])}", "home", "The UPS needs a new battery", "It says its battery has worn out, so it may not last through a power cut.", "/status"))
    return out


def items() -> list[dict[str, Any]]:
    """The Inbox: only a power cut happening now. The rest is said once, on the phone and on the card."""
    doc = load()
    cut = doc.get("cut")
    if not cut or not _watching(doc):
        return []
    left = _left()
    return [{"key": f"ups:cut:{int(cut['start'])}", "kind": "alert", "severity": "urgent", "title": "Power cut: running on battery",
             "body": f"The UPS is {left}." if left else "The UPS has taken over.", "source": "ups", "app": "SirisOS", "url": "/status"}]
