"""Instant notifications for the SirisOS iPhone app through Apple's push service (APNs), 12.32.

Without it, the app collects its queue (push/appfeed.py) when iOS lets it: on opening, with background refresh (often
within the hour) and when Apple Health wakes it. With it, each notification is sent the moment SirisOS queues it, with
its buttons, and the app skips the ones Apple has already shown (`pushed` on the queued item).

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


def topic() -> str:
    return os.getenv("SIRISOS_APNS_TOPIC", "").strip() or "com.bradmairs.sirisos"


def configured() -> bool:
    return bool(os.getenv("SIRISOS_APNS_KEY_ID", "").strip() and os.getenv("SIRISOS_APNS_TEAM_ID", "").strip() and key_path().is_file())


def status() -> dict[str, Any]:
    """For Settings: whether it's on, and what's missing (names only)."""
    missing = [name for name, ok in (("SIRISOS_APNS_KEY_ID", os.getenv("SIRISOS_APNS_KEY_ID", "").strip()),
                                     ("SIRISOS_APNS_TEAM_ID", os.getenv("SIRISOS_APNS_TEAM_ID", "").strip()),
                                     ("apns-key.p8", key_path().is_file())) if not ok]
    return {"on": not missing, "missing": missing, "topic": topic()}


def _token(now: float | None = None) -> str:
    global _signed
    now = now or time.time()
    with _lock:
        if _signed and now - _signed[1] < TOKEN_MINUTES * 60:
            return _signed[0]
        key = key_path().read_text(encoding="utf-8")
        token = jwt.encode({"iss": os.environ["SIRISOS_APNS_TEAM_ID"].strip(), "iat": int(now)}, key, algorithm="ES256",
                           headers={"kid": os.environ["SIRISOS_APNS_KEY_ID"].strip()})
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
        "thread-id": item.get("tag") or item.get("key") or "sirisos",
        "interruption-level": "time-sensitive" if urgency == "high" else "passive" if urgency == "very-low" else "active",
    }
    if category:
        aps["category"] = category
    if urgency == "very-low":
        aps.pop("sound")
    out: dict[str, Any] = {"aps": aps, "url": item.get("url") or "/", "seq": item.get("seq")}
    if item.get("token"):
        out["token"] = item["token"]
    return out


def category(item: dict[str, Any]) -> str | None:
    """As the app names it (AppNotification.category): the buttons' actions, joined."""
    actions = item.get("actions") or []
    if not actions or not item.get("token"):
        return None
    return "sirisos." + ".".join(str(a.get("action")) for a in actions)


def send(device_token: str, env: str, item: dict[str, Any]) -> str:
    """One notification to one iPhone: "sent", "gone" (the app was deleted or the token changed), or "failed"."""
    env = env if env in HOSTS else "production"
    headers = {
        "authorization": f"bearer {_token()}",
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
        return "failed"
    if r.status_code == 200:
        return "sent"
    reason = ""
    try:
        reason = (r.json() or {}).get("reason") or ""
    except ValueError:
        pass
    if r.status_code == 410 or reason in {"BadDeviceToken", "Unregistered", "DeviceTokenNotForTopic"}:
        return "gone"
    if r.status_code == 403 and reason in {"ExpiredProviderToken", "InvalidProviderToken"}:
        reset()
    logger.warning("APNs: %s %s", r.status_code, reason)
    return "failed"
