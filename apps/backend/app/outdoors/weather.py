"""Hour-by-hour weather from SirisAI (7.3's /siris/hub/v1/forecast/hourly), shared by the weekend planner, the
garden reminder and the fuel suggestion (for where home is)."""

from __future__ import annotations

import time
from typing import Any

from app.hub import sirisai_api
from app.hub.service import Hub


async def hourly(hub: Hub, days: int = 4, past_days: int = 0) -> dict[str, Any] | None:
    body = await sirisai_api.get(hub, "/siris/hub/v1/forecast/hourly", params={"days": days, "past_days": past_days}, timeout=15.0)
    if not isinstance(body, dict) or body.get("unavailable") or not isinstance(body.get("hours"), list):
        return None
    return body


class Kept:
    """A forecast asked for at most every half hour. When SirisAI doesn't answer, the last one stands for up to three
    hours and it's asked again in two minutes, so one missed answer doesn't hide a card for half an hour."""

    FRESH_S, RETRY_S, OLDEST_S = 30 * 60, 120, 3 * 3600

    def __init__(self, days: int, past_days: int = 0) -> None:
        self.days, self.past_days = days, past_days
        self.forget()

    def forget(self) -> None:
        self._got: dict[str, Any] | None = None
        self._got_at = self._ask_at = 0.0

    async def get(self, hub: Hub) -> dict[str, Any] | None:
        now = time.monotonic()
        if not self._ask_at or now >= self._ask_at:
            found = await hourly(hub, days=self.days, past_days=self.past_days)
            if found is not None:
                self._got, self._got_at = found, now
            self._ask_at = now + (self.FRESH_S if found is not None else self.RETRY_S)
        return self._got if now - self._got_at < self.OLDEST_S else None
