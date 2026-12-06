"""Notifications for the SirisOS iPhone app (12.25).

Web Push can't reach the web app inside the iPhone app (a web view gets no push), and Apple's own push service needs
the paid Apple Developer Program. So each paired iPhone that turns notifications on gets a queue here. The push loop
adds to it whatever it would have pushed to that phone, and the app collects it when iOS lets it: on opening, with
iOS's background refresh, and each time Apple Health wakes it. It then shows each one as a real iOS notification,
with buttons.

A device is "app:<device id>" wherever the push code expects an endpoint (smart.targets, /push/active), so the
"send to the device used last" rule treats the iPhone app like any other device.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from app.services import json_store

KEEP = 200  # a phone that's been off for days gets the newest
KEEP_DAYS = 3
PREFIX = "app:"


def _path() -> Path:
    return json_store.data_path("SIRISOS_PUSH_APP_PATH", "push-app.json")


def _load() -> dict[str, Any]:
    return json_store.read(_path(), {"devices": {}})


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Target:
    """An app device, shaped enough like a push Subscription for smart.targets and deliver."""

    def __init__(self, device: str, topics: list[str], label: str) -> None:
        self.device = device
        self.endpoint = PREFIX + device
        self.topics = topics
        self.label = label


def targets() -> list[Target]:
    from app.devices import service as devices

    paired = {d.id for d in devices.devices()}
    return [Target(d, v.get("topics") or [], v.get("label") or "") for d, v in _load()["devices"].items() if d in paired]


def register(device: str, topics: list[str], label: str) -> dict[str, Any]:
    doc = _load()
    entry = doc["devices"].setdefault(device, {"queue": [], "seq": 0})
    entry.update(topics=topics, label=label, registered_at=entry.get("registered_at") or _now().isoformat(timespec="seconds"))
    json_store.write(_path(), doc)
    return status(device)


def unregister(device: str) -> bool:
    doc = _load()
    gone = doc["devices"].pop(device, None) is not None
    json_store.write(_path(), doc)
    return gone


def status(device: str) -> dict[str, Any]:
    entry = _load()["devices"].get(device)
    if not entry:
        return {"registered": False, "topics": [], "seq": 0}
    return {"registered": True, "topics": entry.get("topics") or [], "seq": entry.get("seq", 0),
            "last_collected": entry.get("last_collected")}


def add(device: str, payload: dict[str, Any], urgency: str = "normal") -> None:
    """Queue one notification (what the service worker would have got) for an app device."""
    doc = _load()
    entry = doc["devices"].get(device)
    if entry is None:
        return
    entry["seq"] = entry.get("seq", 0) + 1
    item = {k: payload[k] for k in ("title", "body", "url", "tag", "key") if k in payload}
    if payload.get("actions"):
        item["actions"] = payload["actions"]
        url = str(payload.get("url") or "")
        if url.startswith("/act?t="):
            item["token"] = url.removeprefix("/act?t=")
    item.update(seq=entry["seq"], at=_now().isoformat(timespec="seconds"), urgency=urgency)
    cutoff = (_now() - timedelta(days=KEEP_DAYS)).isoformat(timespec="seconds")
    entry["queue"] = [i for i in entry.get("queue", []) if i.get("at", "") >= cutoff][-(KEEP - 1):] + [item]
    json_store.write(_path(), doc)


def collect(device: str, after: int) -> dict[str, Any]:
    """What's waiting after `after` (the last seq the app showed). Collected items stay until they age out, so a
    missed reply is safe: the app asks again from the same seq."""
    doc = _load()
    entry = doc["devices"].get(device)
    if entry is None:
        return {"registered": False, "items": [], "seq": 0}
    entry["last_collected"] = _now().isoformat(timespec="seconds")
    json_store.write(_path(), doc)
    seq = entry.get("seq", 0)
    after = after if 0 <= after <= seq else 0  # a reset queue (a restored server) starts again
    return {"registered": True, "items": [i for i in entry.get("queue", []) if i["seq"] > after], "seq": seq}
