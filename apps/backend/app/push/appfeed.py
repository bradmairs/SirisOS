"""Notifications for the SirisOS iPhone app (12.25).

The only way SirisOS notifies since 12.55 (web push is archived, see push/webpush.py). Each paired iPhone that turns notifications on gets a queue here. The push loop
adds to it whatever it would have pushed to that phone, and the app collects it when iOS lets it: on opening, with
iOS's background refresh, and each time Apple Health wakes it. It then shows each one as a real iOS notification,
with buttons.

A device is "app:<device id>" wherever the push code expects an endpoint (smart.targets, /push/active), so the
"send to the device used last" rule treats the iPhone app like any other device.
"""

from __future__ import annotations

import hashlib
import json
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


def register(device: str, topics: list[str], label: str, apns: str | None = None, apns_env: str | None = None,
             replies: bool = False) -> dict[str, Any]:
    doc = _load()
    entry = doc["devices"].setdefault(device, {"queue": [], "seq": 0})
    entry.update(topics=topics, label=label, replies=replies, registered_at=entry.get("registered_at") or _now().isoformat(timespec="seconds"))
    if apns:  # 12.32: the phone's push token, for instant notifications through Apple (push/apns.py)
        if entry.get("apns") != apns:
            entry["last_error"] = None  # a new token: what went wrong with the old one is over
        entry.update(apns=apns, apns_env=entry["apns_env"] if entry.get("apns") == apns and entry.get("last_ok") and entry.get("apns_env") else apns_env or "production")
    json_store.write(_path(), doc)
    return status(device)


def unregister(device: str) -> bool:
    doc = _load()
    gone = doc["devices"].pop(device, None) is not None
    json_store.write(_path(), doc)
    return gone


def status(device: str) -> dict[str, Any]:
    from app.push import apns

    entry = _load()["devices"].get(device)
    if not entry:
        return {"registered": False, "topics": [], "seq": 0, "instant": False}
    return {"registered": True, "topics": entry.get("topics") or [], "seq": entry.get("seq", 0),
            "last_collected": entry.get("last_collected"), "instant": bool(entry.get("apns")) and apns.configured(),
            "categories": buttons(bool(entry.get("replies")))}


def category(shown: list[dict[str, Any]]) -> str:
    """12.89.0: a set of buttons by name. Its titles count too: "Done, Snooze" isn't one set when the snoozes differ."""
    raw = json.dumps(shown, sort_keys=True).encode()
    return f"sirisos-{hashlib.sha256(raw).hexdigest()[:12]}"


def buttons(replies: bool) -> list[dict[str, Any]]:
    """12.89.0: the sets of buttons to have ready (actions.known), as this app can show them."""
    from app.push import actions

    sets = [_usable(s, replies) for s in actions.known()]
    return [{"id": category(s), "actions": s} for i, s in enumerate(sets) if s and s not in sets[:i]]


def _usable(shown: list[dict[str, Any]], replies: bool) -> list[dict[str, Any]]:
    """An app from before 0.27.0 can't take typed text, so it isn't offered a button that needs it."""
    return shown if replies else [a for a in shown if not a.get("input")]


def add(device: str, payload: dict[str, Any], urgency: str = "normal") -> None:
    """Queue one notification (what the service worker would have got) for an app device."""
    doc = _load()
    entry = doc["devices"].get(device)
    if entry is None:
        return
    entry["seq"] = entry.get("seq", 0) + 1
    item = {k: payload[k] for k in ("title", "body", "url", "tag", "key", "topic", "timely") if k in payload}
    usable = _usable(payload.get("actions") or [], bool(entry.get("replies")))
    if usable:
        item["actions"] = usable
        if entry.get("replies"):
            item["category"] = category(usable)
        url = str(payload.get("url") or "")
        if url.startswith("/act?t="):
            item["token"] = url.removeprefix("/act?t=")
    item.update(seq=entry["seq"], at=_now().isoformat(timespec="seconds"), urgency=urgency)
    cutoff = (_now() - timedelta(days=KEEP_DAYS)).isoformat(timespec="seconds")
    entry["queue"] = [i for i in entry.get("queue", []) if i.get("at", "") >= cutoff][-(KEEP - 1):] + [item]
    json_store.write(_path(), doc)
    if entry.get("apns"):
        _push(device, entry["apns"], entry.get("apns_env") or "production", item)


def phones() -> list[dict[str, Any]]:
    """12.55: every paired iPhone with the app's notifications on, for Inbox → Notifications: how they reach it, and the
    last time Apple took one or why it didn't."""
    from app.push import apns

    on = apns.configured()
    docs = _load()["devices"]
    return [{"device": t.device, "label": t.label or "iPhone", "topics": t.topics, "instant": on and bool(docs[t.device].get("apns")),
             "token": bool(docs[t.device].get("apns")), "last_collected": docs[t.device].get("last_collected"),
             "last_ok": docs[t.device].get("last_ok"), "last_error": docs[t.device].get("last_error")} for t in targets()]


def test(device: str) -> dict[str, Any]:
    """12.55: a real notification to one phone, and how it went."""
    if device not in {t.device for t in targets()}:
        return {"sent": False, "instant": False, "detail": "That iPhone doesn't have the app's notifications on."}
    add(device, {"title": "SirisOS notifications are on", "body": "This came from your SirisOS server.", "url": "/inbox", "tag": "test"})
    phone = next(p for p in phones() if p["device"] == device)
    if phone["instant"] and not phone["last_error"]:
        return {"sent": True, "instant": True, "detail": "Sent through Apple. It should arrive in a few seconds."}
    if phone["last_error"]:
        return {"sent": False, "instant": False, "detail": phone["last_error"]}
    return {"sent": True, "instant": False, "detail": "Waiting for the app to collect it (on opening, or when iOS lets it). "
            + ("Open the app once so it can send its push token." if apns_on() else "Add Apple's push key for instant ones.")}


def wake(device: str) -> bool:
    """NEXT_VERSION: run the app quietly on this phone, when Apple's push is set up."""
    from app.push import apns

    entry = _load()["devices"].get(device) or {}
    return bool(entry.get("apns")) and apns.configured() and apns.wake(entry["apns"], entry.get("apns_env") or "production")


def apns_on() -> bool:
    from app.push import apns

    return apns.configured()


def _push(device: str, token: str, env: str, item: dict[str, Any]) -> None:
    """12.32: straight to the phone through Apple, when SirisOS has an APNs key. The item stays queued either way;
    one Apple took is marked `pushed`, so the app doesn't show it again when it collects."""
    from app.push import apns

    if not apns.configured():
        return
    result, why = apns.send(token, env, item)
    if result == "wrong-env":  # 12.55: a build from Xcode and one from TestFlight use different services: try the other
        other = "sandbox" if env == "production" else "production"
        result, _ = apns.send(token, other, item)
        if result == "sent":
            env = other
        elif result == "wrong-env":
            result = "gone"
    doc = _load()
    entry = doc["devices"].get(device)
    if entry is None:
        return
    if result == "gone" and entry.get("apns") == token:
        entry.pop("apns", None)
        entry.pop("apns_env", None)
    entry["last_error"] = None if result == "sent" else why
    if result == "sent":
        entry["last_ok"] = _now().isoformat(timespec="seconds")
        if entry.get("apns") == token:
            entry["apns_env"] = env
        for queued in entry.get("queue", []):
            if queued.get("seq") == item["seq"]:
                queued["pushed"] = True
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
