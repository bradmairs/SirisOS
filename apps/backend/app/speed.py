"""Speed (12.64): the slowest screens, the slowest requests and any errors, over the last week.

SirisOS times every request it answers (by route, never by what was asked for), and the web app sends how long each screen
took to fill and any error it hit. Kept as counts per day in speed.json, KEEP_DAYS of them; nothing leaves the server.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from datetime import datetime, timedelta
from typing import Any

from app.services import json_store

logger = logging.getLogger(__name__)
KEEP_DAYS = 15  # this week, and the one before to compare
FLUSH_S = 300.0
STEPS = (10, 25, 50, 100, 200, 350, 500, 750, 1000, 1500, 2500, 4000, 7000, 12000, 30000)  # ms: where each time falls
MAX_KEYS = 600
MAX_ERRORS = 60

_lock = threading.Lock()
_days: dict[str, dict[str, Any]] | None = None
_dirty = False


def _path():
    return json_store.data_path("SIRISOS_SPEED_PATH", "speed.json")


def _today() -> str:
    from app.brief.service import zone

    return datetime.now(zone()).date().isoformat()


def _day() -> dict[str, Any]:
    """Today's counts. Call holding _lock."""
    global _days
    if _days is None:
        kept = json_store.read(_path(), {}) or {}
        _days = kept.get("days") if isinstance(kept.get("days"), dict) else {}
    today = _today()
    if today not in _days:
        _days[today] = {"routes": {}, "screens": {}, "errors": {}}
        oldest = (datetime.fromisoformat(today) - timedelta(days=KEEP_DAYS)).date().isoformat()
        for d in [d for d in _days if d < oldest]:
            del _days[d]
    return _days[today]


def _bucket(ms: float) -> str:
    return str(next((s for s in STEPS if ms <= s), 60000))


def timed(kind: str, name: str, ms: float, failed: bool = False) -> None:
    global _dirty
    with _lock:
        rows = _day()[kind]
        if name not in rows and len(rows) >= MAX_KEYS:
            return
        r = rows.setdefault(name, {"n": 0, "ms": 0.0, "max": 0, "failed": 0, "in": {}})
        r["n"] += 1
        r["ms"] = round(r["ms"] + ms, 1)
        r["max"] = max(r["max"], round(ms))
        r["failed"] += failed
        b = _bucket(ms)
        r["in"][b] = r["in"].get(b, 0) + 1
        _dirty = True


def error(where: str, what: str, on: str = "server") -> None:
    """Something went wrong. The same thing twice is one line with a count."""
    global _dirty
    with _lock:
        rows = _day()["errors"]
        key = f"{on}|{where}|{what}"[:400]
        if key not in rows and len(rows) >= MAX_ERRORS:
            return
        r = rows.setdefault(key, {"on": on, "where": where[:160], "what": what[:220], "n": 0})
        r["n"] += 1
        r["at"] = datetime.now().astimezone().isoformat(timespec="seconds")
        _dirty = True


def flush() -> None:
    global _dirty
    with _lock:
        if not _dirty or _days is None:
            return
        _dirty = False
        doc = {"days": _days}
        json_store.write(_path(), doc, merge=False)


async def loop() -> None:
    try:
        while True:
            await asyncio.sleep(FLUSH_S)
            try:
                await asyncio.to_thread(flush)
            except Exception:  # noqa: BLE001 - the loop never dies
                logger.exception("Speed counts weren't saved")
    finally:
        flush()


class SpeedMiddleware:
    def __init__(self, app) -> None:  # noqa: ANN001 - any ASGI app
        self.app = app

    async def __call__(self, scope, receive, send) -> None:  # noqa: ANN001
        if scope["type"] != "http" or not scope["path"].startswith("/api/"):
            return await self.app(scope, receive, send)
        started, status, stream = time.perf_counter(), 0, False

        async def watch(message) -> None:  # noqa: ANN001
            nonlocal status, stream
            if message["type"] == "http.response.start":
                status = message["status"]
                stream = any(k.lower() == b"content-type" and v.startswith((b"text/event-stream", b"application/x-ndjson")) for k, v in message.get("headers") or [])
            await send(message)

        crash: str | None = None
        try:
            await self.app(scope, receive, watch)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            crash = type(exc).__name__
            raise
        finally:
            route = getattr(scope.get("route"), "path", None)
            if route and not stream:
                name = f"{scope['method']} {route}"
                bad = crash is not None or status >= 500
                timed("routes", name, (time.perf_counter() - started) * 1000, bad)
                if bad and status not in (502, 503, 504):  # those are another service not answering: Status covers it
                    error(name, crash or f"HTTP {status}")


# -- the page --------------------------------------------------------------------------------------------


def _pct(counts: dict[str, int], share: float, top: float) -> int:
    total, seen = sum(counts.values()), 0
    for step in sorted(counts, key=int):
        seen += counts[step]
        if seen >= total * share:
            return min(int(step), round(top))
    return round(top)


def _together(days: list[dict[str, Any]], kind: str) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for d in days:
        for name, r in (d.get(kind) or {}).items():
            o = out.setdefault(name, {"n": 0, "ms": 0.0, "max": 0, "failed": 0, "in": {}})
            o["n"] += r["n"]
            o["ms"] += r["ms"]
            o["max"] = max(o["max"], r["max"])
            o["failed"] += r.get("failed", 0)
            for b, n in r["in"].items():
                o["in"][b] = o["in"].get(b, 0) + n
    return out


def _rows(now: dict[str, dict[str, Any]], was: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for name, r in now.items():
        old = was.get(name)
        out.append({"name": name, "count": r["n"], "average_ms": round(r["ms"] / r["n"]), "slow_ms": _pct(r["in"], 0.95, r["max"]), "max_ms": r["max"],
                    "failed": r["failed"], "before_ms": round(old["ms"] / old["n"]) if old and old["n"] >= 5 else None})
    return sorted(out, key=lambda r: r["average_ms"], reverse=True)


# NEXT_VERSION: a screen that takes clearly longer than the week before gets one notification.
SLOWER_BY = 1.4       # 40% longer
SLOWER_MS = 300       # and enough to notice
SLOWER_VISITS = 8     # each week, so one bad moment on the train isn't a trend
TELL_AGAIN_DAYS = 14
_NAMES = {"/": "Home", "/gym": "SETSTRA", "/house": "Smart Home", "/brain": "Siris", "/assistant": "SirisAI", "/life": "Life Admin",
          "/wrapup": "Tonight", "/review": "This week", "/year": "This year", "/week": "Around the week", "/trails": "SirisTrail", "/tax": "Tax"}


def screen_name(path: str) -> str:
    plain = path.replace("/:id", "")
    return _NAMES.get(plain) or plain.strip("/").replace("-", " ").replace("/", ": ").capitalize()


def _split() -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, dict[str, Any]], str]:
    """The last 7 days, the days before them, every day kept, and where the week starts."""
    with _lock:
        _day()
        import copy

        days = copy.deepcopy(_days or {})
    start = (datetime.fromisoformat(_today()) - timedelta(days=6)).date().isoformat()
    return [d for k, d in days.items() if k >= start], [d for k, d in days.items() if k < start], days, start


def _usual(r: dict[str, Any]) -> float:
    """The average without the single slowest time, so one stuck load doesn't count as a trend."""
    return (r["ms"] - r["max"]) / (r["n"] - 1)


def slower() -> list[dict[str, Any]]:
    """Screens clearly slower this week than the week before, the biggest change first."""
    week, before, _, _ = _split()
    now, was = _together(week, "screens"), _together(before, "screens")
    out = []
    for name, r in now.items():
        old = was.get(name)
        if not old or min(r["n"], old["n"]) < SLOWER_VISITS:
            continue
        ms, before_ms = _usual(r), _usual(old)
        if ms >= before_ms * SLOWER_BY and ms - before_ms >= SLOWER_MS:
            out.append({"name": name, "ms": round(ms), "before_ms": round(before_ms)})
    return sorted(out, key=lambda x: x["ms"] - x["before_ms"], reverse=True)


def push_messages(now: datetime) -> list[dict[str, Any]]:
    """One notification for the screens that got slower; each screen at most once in TELL_AGAIN_DAYS."""
    from app.push import store
    from app.push.notifier import message

    since = (now.date() - timedelta(days=TELL_AGAIN_DAYS)).isoformat()
    told = set()
    for key in store.sent():
        if key.startswith("slow-screen:") and key[12:22] > since:
            told.update(key[23:].split(","))
    fresh = [s for s in slower() if s["name"] not in told]
    if not fresh:
        return []

    def took(ms: int) -> str:
        return f"{ms / 1000:.1f} s"

    names = ",".join(s["name"] for s in fresh)
    if len(fresh) == 1:
        s = fresh[0]
        title = f"{screen_name(s['name'])} is getting slower"
        body = f"It takes {took(s['ms'])} to open this week, up from {took(s['before_ms'])} the week before."
    else:
        title = f"{len(fresh)} screens are getting slower"
        body = "; ".join(f"{screen_name(s['name'])} {took(s['before_ms'])} to {took(s['ms'])}" for s in fresh[:3]) + ("." if len(fresh) <= 3 else f" and {len(fresh) - 3} more.")
    return [message(f"slow-screen:{now.date().isoformat()}:{names}", "apps", title, body, "/speed")]


def overview() -> dict[str, Any]:
    week, before, days, start = _split()
    routes, screens = _rows(_together(week, "routes"), _together(before, "routes")), _rows(_together(week, "screens"), _together(before, "screens"))
    errors: dict[str, dict[str, Any]] = {}
    for d in week:
        for key, e in (d.get("errors") or {}).items():
            o = errors.setdefault(key, {**e, "n": 0})
            o["n"] += e["n"]
            o["at"] = max(o["at"], e["at"])
    total = sum(r["count"] for r in routes)
    quick = sum(n for r in _together(week, "routes").values() for b, n in r["in"].items() if int(b) <= 200)
    return {"since": min((k for k in days if k >= start), default=start), "requests": total, "quick_share": round(quick / total, 3) if total else None,
            "average_ms": round(sum(r["average_ms"] * r["count"] for r in routes) / total) if total else None,
            "screens": screens[:12], "routes": [r for r in routes if r["count"] >= 3 or r["average_ms"] > 1000][:15],
            "errors": sorted(errors.values(), key=lambda e: e["at"], reverse=True)[:30]}
