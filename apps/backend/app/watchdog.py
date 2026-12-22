"""An outside watchdog (12.64).

SirisOS can't tell you it's down, or that the house has no internet: the notification would have to come from the thing
that's broken. So every few minutes it checks in with a service on the internet (healthchecks.io, Cronitor, an Uptime
Kuma elsewhere: anything with a "ping this address" check). When the check-ins stop, that service tells you.

Set SIRISOS_WATCHDOG_URL to the address the service gives you. If SirisOS is up but something on it needs a look (a job
failing, SirisAI not answering), the check-in still goes: that's shown and notified here. The address is a secret (anyone
with it could check in for you), so it's never shown.
"""

from __future__ import annotations

import asyncio
import logging
import os
from datetime import datetime, timezone
from typing import Any

import httpx

logger = logging.getLogger(__name__)
EVERY_S = 300.0
_last: dict[str, Any] = {"ok_at": None, "error": None}


def url() -> str | None:
    raw = os.getenv("SIRISOS_WATCHDOG_URL", "").strip()
    return raw if raw.startswith(("https://", "http://")) else None


def status() -> dict[str, Any]:
    return {"configured": url() is not None, "every_minutes": round(EVERY_S / 60), **_last}


async def ping() -> bool:
    address = url()
    if address is None:
        return False
    try:
        async with httpx.AsyncClient(timeout=20, follow_redirects=True) as client:
            r = await client.get(address)
        if r.status_code >= 400:
            raise RuntimeError(f"it answered HTTP {r.status_code}")
    except (httpx.HTTPError, RuntimeError, httpx.InvalidURL) as exc:
        _last["error"] = str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__  # never the address
        raise RuntimeError(f"The outside watchdog couldn't be reached: {_last['error']}") from None
    _last.update(ok_at=datetime.now(timezone.utc).isoformat(timespec="seconds"), error=None)
    return True


async def loop() -> None:
    from app import jobs

    while True:
        try:
            with jobs.track("watchdog"):
                jobs.check_on("watchdog")
                await ping()
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - the loop never dies
            logger.info("%s", exc)
        await asyncio.sleep(EVERY_S)
