"""Service access for SirisAI (ADR 110).

SirisAI is the only assistant, but the engineering library lives here, so
SirisAI needs to read it: `Authorization: Bearer <SIRISOS_SERVICE_KEY>`.
The key opens only the routes in SERVICE_ROUTES: reads, calculations and,
since 12.98.0 with Brad's OK, things to do with his tasks -- add one, tick
one off, move one to another day or time and, since 12.99.0, delete one.
Never anything else that uploads, edits or deletes. Everything else answers
403 to it.

Implemented as one ASGI middleware instead of a change to every route's
auth check: a request carrying the service key on an allowed route has its
Authorization swapped for a short-lived session token for the admin user,
so the routes' existing checks apply unchanged. The key must be at least
24 characters; a shorter one is ignored (and logged) rather than trusted.
"""

from __future__ import annotations

import hmac
import logging
import os
import re
from datetime import datetime, timedelta, timezone

import jwt
from app.secrets_config import jwt_secret

logger = logging.getLogger(__name__)

MIN_KEY_LENGTH = 24

SERVICE_ROUTES: list[tuple[str, re.Pattern[str]]] = [
    ("GET", re.compile(r"^/api/v1/hub/apps$")),
    ("GET", re.compile(r"^/api/v1/engineering/standards$")),
    ("GET", re.compile(r"^/api/v1/engineering/calculators$")),
    ("POST", re.compile(r"^/api/v1/engineering/calculators/[A-Za-z0-9_-]+/run$")),
    ("GET", re.compile(r"^/api/v1/projects$")),
    ("GET", re.compile(r"^/api/v1/engineering/sirishydro/evidence$")),
    # The Career record, for SirisAI's career_cpd_status and career_chartership_status (ADR 111).
    ("GET", re.compile(r"^/api/v1/career$")),
    ("GET", re.compile(r"^/api/v1/career/overview$")),
    # SirisGym's workouts, for SirisAI's gym_sessions ("what did I do on Monday", "my last leg day"). Read only.
    ("GET", re.compile(r"^/api/v1/gym/sessions$")),
    ("GET", re.compile(r"^/api/v1/gym/sessions/[A-Za-z0-9_-]{1,40}$")),
    # 11.3: SirisOS's own data for SirisAI's sirisos_facts ("what did I spend on fuel", "when did we last have spag bol"). Read only.
    ("GET", re.compile(r"^/api/v1/facts$")),
    # 12.78.0: the week's recovery, training, sleep and measurements together, for SirisAI's health_week. Read only.
    ("GET", re.compile(r"^/api/v1/health/week$")),
    # 12.98.0: the only ones that change anything: add, tick off and move one of SirisOS's own tasks (Apple Reminders follows),
    # and delete one (12.99.0, Brad's OK of 2026-12-28: when he asks). Not edit (PATCH), not /many, and not a task kept in
    # a note (its id starts "siris:").
    ("POST", re.compile(r"^/api/v1/tasks$")),
    ("POST", re.compile(r"^/api/v1/tasks/sirisos:[A-Za-z0-9_-]{1,40}/(?:done|snooze)$")),
    ("DELETE", re.compile(r"^/api/v1/tasks/sirisos:[A-Za-z0-9_-]{1,40}$")),
]

_warned_short = False


def service_key() -> str | None:
    global _warned_short
    key = os.getenv("SIRISOS_SERVICE_KEY", "").strip()
    if not key:
        return None
    if len(key) < MIN_KEY_LENGTH:
        if not _warned_short:
            logger.warning("SIRISOS_SERVICE_KEY is shorter than %d characters and is ignored.", MIN_KEY_LENGTH)
            _warned_short = True
        return None
    return key


def allowed(method: str, path: str) -> bool:
    return any(method == m and pattern.match(path) for m, pattern in SERVICE_ROUTES)


def _session_token() -> str:
    now = datetime.now(timezone.utc)
    payload = {"sub": os.getenv("SIRISOS_ADMIN_USERNAME", "brad"), "iat": now, "exp": now + timedelta(minutes=5),
               "iss": "sirisos-api", "via": "service-key"}
    return jwt.encode(payload, jwt_secret(), algorithm="HS256")


class ServiceKeyMiddleware:
    def __init__(self, app) -> None:  # noqa: ANN001 - any ASGI app
        self.app = app

    async def __call__(self, scope, receive, send) -> None:  # noqa: ANN001
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        key = service_key()
        if key is None:
            return await self.app(scope, receive, send)
        headers = list(scope.get("headers") or [])
        auth = next((v.decode("latin-1") for k, v in headers if k == b"authorization"), "")
        presented = auth[7:].strip() if auth.startswith("Bearer ") else ""
        if not presented or not hmac.compare_digest(presented.encode(), key.encode()):
            return await self.app(scope, receive, send)
        if not allowed(scope["method"], scope["path"]):
            body = b'{"detail":"The service key only opens SirisOS\'s read and compute routes, and adding, ticking off, moving and deleting a task."}'
            await send({"type": "http.response.start", "status": 403,
                        "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
            await send({"type": "http.response.body", "body": body})
            return
        swapped = [(k, v) for k, v in headers if k != b"authorization"]
        swapped.append((b"authorization", f"Bearer {_session_token()}".encode()))
        return await self.app({**scope, "headers": swapped}, receive, send)
