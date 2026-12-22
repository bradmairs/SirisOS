"""Many reads in one request (NEXT_VERSION).

Opening Home asked for about 50 things, each its own request, and a browser only sends a handful at a time: away from
home most of the wait was the queue. Now the web app sends the list once (POST /api/v1/batch), and each answer comes
back on its own line as soon as it's ready, so a slow card never holds up a quick one.

Each read goes through the whole app as if it had come by itself: the same sign-in check, the same route, its own time
on the Speed page. Only GETs under /api/ that answer in JSON; anything else is marked for the browser to ask for itself.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from typing import Any
from urllib.parse import unquote

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.auth import require_user

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/batch", tags=["system"], dependencies=[Depends(require_user)])

AT_ONCE = 12
MOST = 120
_DROP = {b"content-length", b"content-type", b"transfer-encoding", b"accept-encoding", b"connection"}


class Batch(BaseModel):
    paths: list[str] = Field(min_length=1, max_length=MOST)


class _NotJson(Exception):
    pass


def _line(i: int, status: int, body: bytes = b"null") -> bytes:
    # One answer to a line. A newline in JSON is only ever spacing: inside a text it's written \\n.
    return b'{"i":%d,"status":%d,"body":%s}\n' % (i, status, body.replace(b"\r", b" ").replace(b"\n", b" ") or b"null")


async def _ask(request: Request, path: str) -> tuple[int, bytes]:
    """One read, through the whole app. (0, …) when the browser should ask for it itself."""
    bare, _, query = path.partition("?")
    if not bare.startswith("/api/") or unquote(bare).rstrip("/") == "/api/v1/batch":
        return 0, b"null"
    scope: dict[str, Any] = {
        **{k: request.scope[k] for k in ("asgi", "http_version", "scheme", "server", "client", "root_path") if k in request.scope},
        "type": "http", "method": "GET", "path": unquote(bare), "raw_path": bare.encode(), "query_string": query.encode(),
        "headers": [(k, v) for k, v in request.scope["headers"] if k.lower() not in _DROP], "state": {},
    }
    asked = refused = words = False
    status, parts = 0, []

    async def receive() -> dict[str, Any]:
        nonlocal asked
        if not asked:
            asked = True
            return {"type": "http.request", "body": b"", "more_body": False}
        await asyncio.Event().wait()  # never disconnects by itself: cancelled with the batch
        raise AssertionError

    async def send(message: dict[str, Any]) -> None:
        nonlocal status, refused, words
        if message["type"] == "http.response.start":
            kind = next((v for k, v in message.get("headers") or [] if k.lower() == b"content-type"), b"")
            status = message["status"]
            words = status >= 500 and kind.startswith(b"text/plain")  # a crash is said in plain text
            if not words and not kind.startswith(b"application/json"):
                refused = True
                raise _NotJson  # a page, a picture, or a stream that would never end
        elif message["type"] == "http.response.body":
            parts.append(message.get("body", b""))

    try:
        await request.app(scope, receive, send)
    except Exception:  # noqa: BLE001 - one card failing is only that card's
        if refused:  # not always as _NotJson: a stream wraps what stops it
            return 0, b"null"
        logger.exception("%s failed in a batch", bare)
        return 500, json.dumps({"detail": "Internal Server Error"}).encode()
    body = b"".join(parts)
    return status, json.dumps({"detail": body.decode(errors="replace")}).encode() if words else body


@router.post("")
async def batch(body: Batch, request: Request) -> StreamingResponse:
    """Several GETs at once: {"paths": [...]}. Each answer is a line, {"i", "status", "body"}, as it's ready."""

    async def answers() -> AsyncIterator[bytes]:
        gate = asyncio.Semaphore(AT_ONCE)

        async def one(i: int, path: str) -> bytes:
            async with gate:
                return _line(i, *await _ask(request, path))

        tasks = [asyncio.create_task(one(i, p)) for i, p in enumerate(body.paths)]
        try:
            for done in asyncio.as_completed(tasks):
                yield await done
        finally:  # the page went away
            for t in tasks:
                t.cancel()

    return StreamingResponse(answers(), media_type="application/x-ndjson", headers={"X-Accel-Buffering": "no", "Cache-Control": "no-store"})
