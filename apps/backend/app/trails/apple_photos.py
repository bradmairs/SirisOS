"""Walk photos from Apple Photos on the iPhone (12.31).

The iPhone app asks which recent walks want photos, reads Apple Photos (PhotoKit) for pictures taken during each one,
from NEAR_MINUTES before it starts to after it ends, keeps those taken on or within NEAR_ROUTE_M of the route (or with no
location), and uploads each through POST /api/v1/trails/{id}/photos with its Apple id in `apple`. The server keeps the id,
so a photo is never added twice, and one you remove from a walk isn't added back. Nothing leaves the phone but the
photos it picks; Apple Photos itself is never changed.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

from app.trails import immich, service, tools

DAYS = 14
ROUTE_POINTS = 200


def _route(walk_id: str) -> list[list[float]]:
    path = service._route_path(walk_id)
    if not path.exists():
        return []
    points = json.loads(path.read_text(encoding="utf-8")).get("points") or []
    step = max(1, -(-len(points) // ROUTE_POINTS))
    return [[round(p[0], 5), round(p[1], 5)] for p in points[::step]]


def wanted(now: datetime | None = None, days: int = DAYS) -> dict[str, Any]:
    """The walks of the last `days` with room for more photos, newest first, with what the phone needs to pick them."""
    now = now or datetime.now(timezone.utc)
    since = now - timedelta(days=days)
    out = []
    for walk in service.load()["walks"]:
        start = datetime.fromisoformat(walk["start"])
        if start.tzinfo is None:
            start = start.replace(tzinfo=timezone.utc)
        end = datetime.fromisoformat(walk["end"]) if walk.get("end") else start + timedelta(minutes=walk.get("minutes") or 60)
        if end.tzinfo is None:
            end = end.replace(tzinfo=timezone.utc)
        if end < since:
            continue
        photos = walk.get("photos") or []
        room = min(immich.PER_WALK, tools.MAX_PHOTOS) - len(photos)
        if room <= 0:
            continue
        out.append({"id": walk["id"], "name": walk.get("name"), "start": start.isoformat(), "end": end.isoformat(), "room": room,
                    "have": sorted({p["apple"] for p in photos if p.get("apple")} | set(walk.get("apple_removed") or [])),
                    "route": _route(walk["id"])})
    out.sort(key=lambda w: w["start"], reverse=True)
    return {"walks": out, "near_minutes": immich.NEAR_MINUTES, "near_route_m": immich.NEAR_ROUTE_M}
