"""Instant notifications for the SirisOS iPhone app through Apple's push service (APNs), 12.32.

Without it, the app collects its queue (push/appfeed.py) when iOS lets it: on opening, with background refresh (often
within the hour) and when Apple Health wakes it. With it, each notification is sent the moment SirisOS queues it, with
its buttons, and the app skips the ones Apple has already shown (`pushed` on the queued item).

12.55: the key can also be added in SirisOS, under Inbox → Notifications (the .p8 file, its Key ID and the Team ID; kept
in the data folder, owner-only, and never sent back). The .env lines below still work, and win.

Off until set up. Make an APNs key at developer.apple.com → Certificates, Identifiers & Profiles → Keys (tick Apple Push
Notifications service), download the .p8 file once, and put it in SirisOS's data folder as `apns-key.p8`
(data/app/apns-key.p8 beside docker-compose.yml, or point SIRISOS_APNS_KEY_PATH at it). Then set SIRISOS_APNS_KEY_ID
(the key's ID) and SIRISOS_APNS_TEAM_ID (your team ID, from Membership). SIRISOS_APNS_TOPIC is the app's bundle ID
(com.bradmairs.sirisos unless it changes). The key stays on the server and is never sent anywhere but in Apple's
signed token. TestFlight and App Store builds use Apple's production service; a build from Xcode, the sandbox: the app
says which.
"""

from __future__ import annotations

import logging
import os
import re
import threading
import time
from pathlib import Path
from typing import Any

import httpx
import jwt

from app.services import json_store

logger = logging.getLogger(__name__)

HOSTS = {"production": "https://api.push.apple.com", "sandbox": "https://api.sandbox.push.apple.com"}
TOKEN_MINUTES = 50  # Apple wants a new signed token at least hourly, and no more than every 20 minutes
_lock = threading.Lock()
_signed: tuple[str, float] | None = None
_clients: dict[str, httpx.Client] = {}


def key_path() -> Path:
    return json_store.data_path("SIRISOS_APNS_KEY_PATH", "apns-key.p8")


def _ids_path() -> Path:
    return json_store.data_path("SIRISOS_APNS_IDS_PATH", "apns.json")


def _id(env: str, name: str) -> str:
    """The Key ID or Team ID: from .env, else as added in SirisOS (12.55)."""
    kept = json_store.read(_ids_path(), {}) or {}
    return os.getenv(env, "").strip() or str(kept.get(name) or "").strip()


def key_id() -> str:
    return _id("SIRISOS_APNS_KEY_ID", "key_id")


def team_id() -> str:
    return _id("SIRISOS_APNS_TEAM_ID", "team_id")


def save_key(p8: str, key: str, team: str) -> None:
    """Keep an APNs key added in SirisOS. ValueError, in plain words, when it isn't one."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    key, team = key.strip().upper(), team.strip().upper()
    for name, value in (("Key ID", key), ("Team ID", team)):
        if not re.fullmatch(r"[A-Z0-9]{10}", value):
            raise ValueError(f"The {name} is 10 letters and numbers.")
    try:
        loaded = serialization.load_pem_private_key(p8.strip().encode() + b"\n", password=None)
    except (ValueError, TypeError) as exc:
        raise ValueError("That isn't an Apple .p8 key file.") from exc
    if not isinstance(loaded, ec.EllipticCurvePrivateKey) or not isinstance(loaded.curve, ec.SECP256R1):
        raise ValueError("That isn't an Apple push key: it's a different kind of key.")
    path = key_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.tmp")
    temp.unlink(missing_ok=True)
    with os.fdopen(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as handle:
        handle.write(p8.strip() + "\n")
    temp.replace(path)
    json_store.write(_ids_path(), {"key_id": key, "team_id": team})
    reset()


def topic() -> str:
    return os.getenv("SIRISOS_APNS_TOPIC", "").strip() or "com.bradmairs.sirisos"


def configured() -> bool:
    return bool(key_id() and team_id() and key_path().is_file())


def status() -> dict[str, Any]:
    """For Settings: whether it's on, and what's missing (names only)."""
    missing = [name for name, ok in (("the Key ID", key_id()), ("the Team ID", team_id()),
                                     ("the .p8 key file", key_path().is_file())) if not ok]
    return {"on": not missing, "missing": missing, "topic": topic()}


def _token(now: float | None = None) -> str:
    global _signed
    now = now or time.time()
    with _lock:
        if _signed and now - _signed[1] < TOKEN_MINUTES * 60:
            return _signed[0]
        key = key_path().read_text(encoding="utf-8")
        token = jwt.encode({"iss": team_id(), "iat": int(now)}, key, algorithm="ES256",
                           headers={"kid": key_id()})
        _signed = (token, now)
        return token


def reset() -> None:
    global _signed
    with _lock:
        _signed = None
        for client in _clients.values():
            client.close()
        _clients.clear()


def _client(env: str) -> httpx.Client:
    with _lock:
        if env not in _clients:
            _clients[env] = httpx.Client(base_url=HOSTS[env], http2=True, timeout=10)
        return _clients[env]


def payload(item: dict[str, Any], category: str | None) -> dict[str, Any]:
    """What Apple shows, and what the app reads when a notification or one of its buttons is pressed."""
    urgency = item.get("urgency") or "normal"
    aps: dict[str, Any] = {
        "alert": {"title": item.get("title") or "SirisOS", "body": item.get("body") or ""},
        "sound": "default",
        "thread-id": item.get("topic") or item.get("tag") or item.get("key") or "sirisos",
        "interruption-level": "time-sensitive" if urgency == "high" or item.get("timely") else "passive" if urgency == "very-low" else "active",
    }
    if category:
        aps["category"] = category
    if urgency == "very-low":
        aps.pop("sound")
    out: dict[str, Any] = {"aps": aps, "url": item.get("url") or "/", "seq": item.get("seq"), "key": item.get("key")}  # key: so a tap counts as opened
    if item.get("token"):
        out["token"] = item["token"]
    return out


def category(item: dict[str, Any]) -> str | None:
    """As the app names it (AppNotification.category): the buttons' actions, joined."""
    actions = item.get("actions") or []
    if not actions or not item.get("token"):
        return None
    if item.get("category"):  # 12.89.0: named by the server
        return str(item["category"])
    return "sirisos." + ".".join(str(a.get("action")) for a in actions)


WHY = {
    "BadDeviceToken": "Apple doesn't know this phone's push token. Open the SirisOS app on it once.",
    "Unregistered": "Apple says the app was removed from this phone. Open the SirisOS app on it once.",
    "DeviceTokenNotForTopic": "The push token belongs to another app.",
    "InvalidProviderToken": "Apple turned down the key: check the Key ID and Team ID go with this .p8 file.",
    "TopicDisallowed": "The key isn't allowed to send to the SirisOS app: it must come from the same Apple team.",
    "BadEnvironmentKeyInToken": "The key was made for the sandbox or production only: make one for both.",
}


def wake(device_token: str, env: str) -> bool:
    """Ask iOS to run the app for a moment, with nothing shown (NEXT_VERSION: tasks waiting for Reminders). iOS decides."""
    try:
        r = _client(env if env in HOSTS else "production").post(
            f"/3/device/{device_token}", json={"aps": {"content-available": 1}, "sync": "reminders"},
            headers={"authorization": f"bearer {_token()}", "apns-topic": topic(), "apns-push-type": "background", "apns-priority": "5",
                     "apns-expiration": str(int(time.time()) + 3600), "apns-collapse-id": "sirisos-sync"})
    except Exception as exc:  # noqa: BLE001 - it syncs when the app next opens instead
        logger.info("APNs: couldn't wake the app: %s", type(exc).__name__)
        return False
    return r.status_code == 200


def send(device_token: str, env: str, item: dict[str, Any]) -> tuple[str, str]:
    """One notification to one iPhone: "sent", "wrong-env" (the token is for Apple's other service), "gone" (the app was
    deleted or the token changed), or "failed"; with why it didn't go, in plain words."""
    env = env if env in HOSTS else "production"
    try:
        signed = _token()
    except Exception as exc:  # noqa: BLE001 - a damaged key file never stops the other notifications
        logger.warning("APNs: the key can't be used: %s", type(exc).__name__)
        return "failed", "The .p8 key on the server can't be read. Add it again."
    headers = {
        "authorization": f"bearer {signed}",
        "apns-topic": topic(),
        "apns-push-type": "alert",
        "apns-priority": "5" if (item.get("urgency") == "very-low") else "10",
        "apns-expiration": str(int(time.time()) + 3 * 86400),
    }
    collapse = item.get("tag") or item.get("key")
    if collapse:
        headers["apns-collapse-id"] = str(collapse)[:64]
    try:
        r = _client(env).post(f"/3/device/{device_token}", json=payload(item, category(item)), headers=headers)
    except httpx.HTTPError as exc:
        logger.info("APNs: couldn't reach Apple: %s", exc)
        return "failed", "Couldn't reach Apple's push service from the server."
    if r.status_code == 200:
        return "sent", ""
    reason = ""
    try:
        reason = (r.json() or {}).get("reason") or ""
    except ValueError:
        pass
    why = WHY.get(reason, f"Apple answered {r.status_code}{f' ({reason})' if reason else ''}.")
    if reason == "BadDeviceToken":
        return "wrong-env", why
    if r.status_code == 410 or reason in {"Unregistered", "DeviceTokenNotForTopic"}:
        return "gone", why
    if r.status_code == 403 and reason in {"ExpiredProviderToken", "InvalidProviderToken"}:
        reset()
    logger.warning("APNs: %s %s", r.status_code, reason)
    return "failed", why
