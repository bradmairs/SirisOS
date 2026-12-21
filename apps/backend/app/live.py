"""Live updates (12.65): a change made on the phone shows on the computer straight away.

    GET /api/v1/live?since=<at>    Server-Sent Events: {"lists": ["tasks"], "by": ["<device>"], "at": "…"} as lists change

Every save of a list goes through json_store.write, which says so here; each open SirisOS is told which list changed
(never what's in it) and fetches again what it's showing of it. The web app names itself in X-Sirisos-Client, so it can
ignore its own changes. Several quick changes arrive as one. Coming back after being away, it sends the last `at` it
heard and is told at once what changed meanwhile ("*" for everything, when SirisOS has restarted since).
"""

from __future__ import annotations

import asyncio
import json
import threading
import time
import uuid
from collections.abc import AsyncIterator
from contextvars import ContextVar
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse

from app.auth import require_user

router = APIRouter(prefix="/api/v1/live", tags=["live"], dependencies=[Depends(require_user)])

KEEPALIVE_S = 20.0
GATHER_S = 0.25  # one save often touches two or three files
LONGEST_S = 1800.0  # then the app opens a new one, signing in again: an unpaired device stops hearing
QUIET_FILES = {"home-layout.json", "home-schedule.json"}

client_id: ContextVar[str] = ContextVar("live_client", default="")


class Listener:
    def __init__(self) -> None:
        self.loop = asyncio.get_running_loop()
        self.ready = asyncio.Event()
        self.lists: set[str] = set()
        self.by: set[str] = set()

    def hear(self, name: str, by: str) -> None:
        self.lists.add(name)
        self.by.add(by)
        self.ready.set()


_listeners: set[Listener] = set()
_lock = threading.Lock()
_boot = uuid.uuid4().hex[:8]
_count = 0
_when: dict[str, int] = {}  # each list: the count at its newest change


def saved(path: Path, before: str | None, after: str) -> None:
    if before == after:
        return
    from app import changes

    file = changes.file_of(path)
    if file is None or file in QUIET_FILES:
        return
    tell(file.removesuffix(".json"))


def tell(name: str) -> None:
    global _count
    by = client_id.get()
    with _lock:
        _count += 1
        _when[name] = _count
        listeners = list(_listeners)
    for each in listeners:
        try:
            each.loop.call_soon_threadsafe(each.hear, name, by)
        except RuntimeError:  # its loop has closed
            with _lock:
                _listeners.discard(each)


def missed(since: str) -> list[str]:
    """What changed after `since`."""
    boot, _, count = since.partition("-")
    if boot != _boot or not count.isdigit():
        return ["*"]
    with _lock:
        return sorted(n for n, at in _when.items() if at > int(count))


@router.get("")
async def live(request: Request, since: str = Query("", max_length=40), max_events: int = Query(0, ge=0, le=100)) -> StreamingResponse:
    async def events() -> AsyncIterator[str]:
        mine = Listener()
        with _lock:
            _listeners.add(mine)
        started, sent = time.monotonic(), 0
        try:
            yield f"data: {json.dumps({'lists': missed(since) if since else [], 'by': [], 'at': f'{_boot}-{_count}'})}\n\n"
            while time.monotonic() - started < LONGEST_S and not await request.is_disconnected():
                try:
                    await asyncio.wait_for(mine.ready.wait(), KEEPALIVE_S)
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
                    continue
                await asyncio.sleep(GATHER_S)
                body: dict[str, Any] = {"lists": sorted(mine.lists), "by": sorted(mine.by), "at": f"{_boot}-{_count}"}
                mine.lists, mine.by = set(), set()
                mine.ready.clear()
                yield f"data: {json.dumps(body)}\n\n"
                sent += 1
                if max_events and sent >= max_events:
                    return
        finally:
            with _lock:
                _listeners.discard(mine)

    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
