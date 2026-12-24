"""Where you are, from Home Assistant (12.55).

Two ways, and either is enough:

- **Straight from Home Assistant**, with SIRISOS_HOME_ASSISTANT_URL and SIRISOS_HOME_ASSISTANT_TOKEN in SirisOS's .env
  (a long-lived access token: Home Assistant → your profile → Security).
- **Through SirisAI** (GET /siris/hub/v1/whereabouts, 4.36), when SirisAI is connected to Home Assistant.

Straight from Home Assistant wins when both work, but SirisAI's guest mode still hides where you are. The person is the
one picked in Home → Times of day, else SIRISOS_HOME_ASSISTANT_PERSON, else the first; driving comes from the phone's
activity sensor (SIRISOS_HOME_ASSISTANT_ACTIVITY, else the first sensor.*_activity). `problem` says in plain words what
stops it working, so Times of day can show that instead of nothing.
"""

from __future__ import annotations

import asyncio
import os
import re
import time
from typing import Any

import httpx

from app import quiet
from app.hub import sirisai_api
from app.hub.service import Hub, shared_client
from app.smart import where

KEEP_SECONDS = 20
_states: tuple[float, str, list[dict[str, Any]]] | None = None


def _env(name: str) -> str:
    return os.getenv(name, "").strip()


def configured() -> bool:
    return bool(_env("SIRISOS_HOME_ASSISTANT_URL") and _env("SIRISOS_HOME_ASSISTANT_TOKEN"))


def reset() -> None:
    global _states
    _states = None


def person() -> str:
    """The Home Assistant person that's you, when one is picked."""
    return where.person() or _env("SIRISOS_HOME_ASSISTANT_PERSON")


async def _read_states() -> list[dict[str, Any]]:
    global _states
    base = _env("SIRISOS_HOME_ASSISTANT_URL").rstrip("/")
    if _states and _states[1] == base and time.monotonic() - _states[0] < KEEP_SECONDS:
        return _states[2]
    r = await shared_client().get(f"{base}/api/states", headers={"Authorization": f"Bearer {_env('SIRISOS_HOME_ASSISTANT_TOKEN')}"}, timeout=8.0)
    r.raise_for_status()
    body = r.json()
    if not isinstance(body, list):
        raise ValueError("not a list of states")
    _states = (time.monotonic(), base, body)
    return body


def from_states(states: list[dict[str, Any]]) -> dict[str, Any]:
    """The same answer as SirisAI's whereabouts, from Home Assistant's states."""
    def state(s: dict[str, Any] | None) -> str | None:
        v = s.get("state") if s else None
        return None if v in (None, "", "unknown", "unavailable") else str(v)

    def starting(prefix: str) -> list[dict[str, Any]]:
        return [s for s in states if str(s.get("entity_id", "")).startswith(prefix)]

    def name(s: dict[str, Any]) -> str:
        return str((s.get("attributes") or {}).get("friendly_name") or s["entity_id"].split(".", 1)[1])

    people = starting("person.")
    me = next((s for s in people if s["entity_id"] == person()), people[0] if people else None)
    activities = [s for s in states if re.fullmatch(r"sensor\.\w+_activity", str(s.get("entity_id", "")))]
    act = next((s for s in states if s.get("entity_id") == _env("SIRISOS_HOME_ASSISTANT_ACTIVITY")), activities[0] if activities else None)
    return {
        "guest_mode": False, "available": True, "person": me["entity_id"] if me else None, "zone": state(me),
        "driving": state(act).lower() == "automotive" if state(act) else None, "since": me.get("last_changed") if me else None,
        "zones": sorted({name(s) for s in starting("zone.") if s["entity_id"] != "zone.home"}),
        "people": [{"id": s["entity_id"], "name": name(s)} for s in people],
    }


async def _direct() -> dict[str, Any] | None:
    if not configured():
        return None
    try:
        return {**from_states(await _read_states()), "source": "home-assistant"}
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        why = "Home Assistant turned down SIRISOS_HOME_ASSISTANT_TOKEN: make a new long-lived access token." if code in (401, 403) else f"Home Assistant answered {code} at SIRISOS_HOME_ASSISTANT_URL."
    except Exception:  # noqa: BLE001 - not reachable, or not Home Assistant
        quiet.note()
        why = "SirisOS can't reach Home Assistant at SIRISOS_HOME_ASSISTANT_URL."
    return {"available": False, "source": "home-assistant", "problem": why}


async def _through_sirisai(hub: Hub) -> dict[str, Any] | None:
    picked = person()
    try:  # an older SirisAI without it (404) just means Home goes by the time of day
        r = await sirisai_api.get(hub, "/siris/hub/v1/whereabouts", params={"person": picked} if picked else None, timeout=5.0)
    except Exception:  # noqa: BLE001
        quiet.note()
        return None
    return {**r, "source": "sirisai"} if r else None


async def read(hub: Hub) -> dict[str, Any] | None:
    direct, ai = await asyncio.gather(_direct(), _through_sirisai(hub))
    if ai and ai.get("guest_mode"):
        return ai
    if direct and direct.get("available"):
        return direct
    if ai and ai.get("available", True):
        return ai
    return direct or ai


def problem(now: dict[str, Any] | None) -> str | None:
    """Why SirisOS can't tell where you are, and what to do; None when it can."""
    if now and now.get("guest_mode"):
        return "Guest mode is on, so where you are is hidden."
    if now and now.get("problem"):
        return str(now["problem"])
    if not now or not now.get("available", True):
        return ("SirisAI isn't connected to Home Assistant." if now else "SirisAI didn't say where you are.") + (
            " Put SIRISOS_HOME_ASSISTANT_URL and SIRISOS_HOME_ASSISTANT_TOKEN in SirisOS's .env, then run make up.")
    if not now.get("person"):
        return "Home Assistant has no person to follow. Add yourself under Settings → People."
    if not now.get("zone"):
        return (f"Home Assistant doesn't know where {now['person']} is. In Home Assistant, open Settings → People, pick yourself and "
                "choose your iPhone under device trackers; on the iPhone, allow the Home Assistant app Location: Always.")
    return None
