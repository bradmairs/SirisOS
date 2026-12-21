"""An app that has stopped answering doesn't hold SirisOS up (12.63).

Switched off, an app refuses a connection straight away. Frozen, it takes the connection and never replies, so every
card that asks it something waited out its own timeout, some of them one after another (up to 30 seconds).

Once two different questions to the same app have run out of time with nothing answered in between, reads from it fail
straight away and the cards show what they have. Every PROBE_S one read is let through, briefly; the first answer to
anything puts it back to normal. Things you ask for (anything but a GET) always go through.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

import httpx

PROBE_S = 20.0
PROBE_TIMEOUT_S = 5.0


@dataclass
class _App:
    unanswered: set[str] = field(default_factory=set)
    answered_at: float = 0.0
    probe_at: float = 0.0

    @property
    def frozen(self) -> bool:
        return len(self.unanswered) >= 2


class PatientClient(httpx.AsyncClient):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._apps: dict[str, _App] = {}

    async def send(self, request: httpx.Request, **kwargs: Any) -> httpx.Response:
        app = self._apps.setdefault(request.url.netloc.decode(), _App())
        started = time.monotonic()
        if app.frozen and request.method == "GET":
            if started < app.probe_at:
                raise httpx.ConnectTimeout("It has stopped answering.", request=request)
            app.probe_at = started + PROBE_S
            limits = request.extensions.get("timeout") or {}
            request.extensions = {**request.extensions, "timeout": {
                k: min(limits.get(k) or PROBE_TIMEOUT_S, PROBE_TIMEOUT_S) for k in ("connect", "read", "write", "pool")}}
        try:
            response = await super().send(request, **kwargs)
        except (httpx.ReadTimeout, httpx.ConnectTimeout):
            if request.method == "GET" and app.answered_at < started:  # nothing else was answered meanwhile either
                app.unanswered.add(request.url.path)
                app.probe_at = time.monotonic() + PROBE_S
            raise
        app.unanswered.clear()
        app.answered_at = time.monotonic()
        return response
