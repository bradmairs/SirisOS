"""Paired devices (12.21): the SirisOS iPhone and Apple Watch apps.

A native app can't use the web app's passkey without Apple checking the
server's domain, which a home server on a private name can't offer. So a
device is paired once instead: signed in on the web, you make a short code
(ten minutes, used once), and the app swaps it for its own device key. The
key is long and random, shown to the app once and kept here only as a hash.
The app trades it for a one-hour session whenever it needs one. Taking a
device off the list locks it out at once: app.auth checks a device's
session against this list on every request.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
import time
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field

from app.services import json_store

CODE_SECONDS = 600
# No 0/O, 1/I/L: the code is read off one screen and typed on another.
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 8
MAX_DEVICES = 20
# 12.22: the oldest SirisOS-Apple build this server works with. Raise it when a server change needs a newer app,
# and the app asks to be updated (TestFlight). The app checks the other way: its own lowest SirisOS version.
APP_MIN_VERSION = "0.1.0"


class Device(BaseModel):
    id: str
    name: str = Field(max_length=60)
    platform: str = Field(default="", max_length=20)
    key_hash: str
    created_at: str
    last_seen: str | None = None
    app_version: str | None = Field(default=None, max_length=20)  # 12.22: the app's version, as it last said


def _path():
    return json_store.data_path("SIRISOS_DEVICES_PATH", "devices.json")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def devices() -> list[Device]:
    return [Device.model_validate(d) for d in json_store.read(_path(), {}).get("devices", [])]


def _save(items: list[Device]) -> None:
    json_store.write(_path(), {"devices": [d.model_dump() for d in items]})


def version_tuple(v: str | None) -> tuple[int, ...]:
    """"0.10.2" -> (0, 10, 2); anything unreadable sorts first."""
    try:
        return tuple(int(x) for x in (v or "").strip().split("."))
    except ValueError:
        return ()


def app_outdated(app_version: str | None) -> bool:
    return bool(app_version) and version_tuple(app_version) < version_tuple(APP_MIN_VERSION)


def public(d: Device) -> dict[str, Any]:
    return {"id": d.id, "name": d.name, "platform": d.platform, "created_at": d.created_at, "last_seen": d.last_seen,
            "app_version": d.app_version, "app_outdated": app_outdated(d.app_version)}


# -- pairing codes: one at a time, ten minutes, used once -------------------------

_code: tuple[str, float] | None = None  # (hash of the code, expires)
_lock = threading.Lock()


def normalise(code: str) -> str:
    return "".join(ch for ch in code.upper() if ch.isalnum())


def new_code() -> str:
    """A new pairing code. Any earlier one stops working."""
    global _code
    raw = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
    with _lock:
        _code = (_hash(raw), time.monotonic() + CODE_SECONDS)
    return f"{raw[:4]}-{raw[4:]}"


def cancel_code() -> None:
    global _code
    with _lock:
        _code = None


def take_code(code: str) -> bool:
    """True when the code is the live one. Right or wrong, a code is only ever tried against once it's right."""
    global _code
    given = _hash(normalise(code))
    with _lock:
        live = _code
        if live is None or live[1] < time.monotonic() or not hmac.compare_digest(given, live[0]):
            return False
        _code = None
    return True


def add(name: str, platform: str, app_version: str | None = None) -> tuple[Device, str]:
    """A new device and its key (returned this once)."""
    items = devices()
    if len(items) >= MAX_DEVICES:
        raise ValueError(f"{MAX_DEVICES} devices are paired already: remove one first.")
    key = "sdk_" + secrets.token_urlsafe(32)
    d = Device(id=secrets.token_hex(8), name=name.strip()[:60] or "Device", platform=platform.strip()[:20],
               key_hash=_hash(key), created_at=_now(), app_version=(app_version or "").strip()[:20] or None)
    _save(items + [d])
    from app.push import events

    events.security("Device paired", f"{d.name} can now use SirisOS. If that wasn't you, remove it under Security.")
    return d, key


def by_key(key: str, app_version: str | None = None) -> Device | None:
    """The device this key belongs to, marked as seen now (with the app's version, when it says)."""
    if not key.startswith("sdk_"):
        return None
    given = _hash(key)
    items = devices()
    found = next((d for d in items if hmac.compare_digest(d.key_hash, given)), None)
    if found is not None:
        found.last_seen = _now()
        if app_version:
            found.app_version = app_version.strip()[:20]
        _save(items)
    return found


def remove(device_id: str) -> bool:
    items = devices()
    kept = [d for d in items if d.id != device_id]
    _save(kept)
    for d in items:
        if d.id == device_id:
            from app.push import events

            events.security("Device removed", f"{d.name} can't use SirisOS any more.")
    return len(kept) != len(items)


def reset() -> None:
    cancel_code()
