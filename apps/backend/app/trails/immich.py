"""Walk photos from Immich (12.10), when it's running again.

Set SIRISOS_IMMICH_URL (e.g. http://immich.local:2283) and SIRISOS_IMMICH_API_KEY (Immich → Account settings → API keys,
with asset.read and asset.view). Then every ten minutes, a few walks at a time, SirisTrails asks Immich for the photos
taken during each walk (from NEAR_MINUTES before to after), keeps the ones taken on or near the route (or with no
location), and adds them to the walk like ones you add yourself: Immich's preview JPEG, placed on the route by GPS or time.

A walk is looked at again for RECHECK_DAYS after it ends (phones upload late), then left. Nothing is sent to Immich but
the walk's times. Photos you remove from a walk aren't added back.
"""

from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

logger = logging.getLogger(__name__)

NEAR_MINUTES = 20
RECHECK_DAYS = 3
PER_RUN = 8
PER_WALK = 20
NEAR_ROUTE_M = 2000


def configured() -> bool:
    return bool(os.getenv("SIRISOS_IMMICH_URL", "").strip() and os.getenv("SIRISOS_IMMICH_API_KEY", "").strip())


def _client() -> httpx.Client:
    return httpx.Client(base_url=os.environ["SIRISOS_IMMICH_URL"].strip().rstrip("/"), timeout=30,
                        headers={"x-api-key": os.environ["SIRISOS_IMMICH_API_KEY"].strip(), "Accept": "application/json"})


def search(client: httpx.Client, after: datetime, before: datetime) -> list[dict[str, Any]]:
    """Immich's metadata search: images taken between the two times, with their EXIF."""
    out: list[dict[str, Any]] = []
    page: Any = 1
    while page and len(out) < 200:
        r = client.post("/api/search/metadata", json={"takenAfter": after.isoformat(), "takenBefore": before.isoformat(), "type": "IMAGE",
                                                      "withExif": True, "size": 100, "page": page})
        r.raise_for_status()
        body = (r.json() or {}).get("assets") or {}
        out += body.get("items") or []
        page = body.get("nextPage")
    return out


def _taken(asset: dict[str, Any]) -> str | None:
    exif = asset.get("exifInfo") or {}
    return exif.get("dateTimeOriginal") or asset.get("localDateTime") or asset.get("fileCreatedAt")


def wanted(asset: dict[str, Any], points: list[list[float]]) -> bool:
    """On or near the route, or with no location at all (placed by time)."""
    from app.trails import service

    exif = asset.get("exifInfo") or {}
    lat, lon = exif.get("latitude"), exif.get("longitude")
    if lat is None or lon is None:
        return True
    step = max(1, len(points) // 300)
    return any(service.haversine((lat, lon), (p[0], p[1])) <= NEAR_ROUTE_M for p in points[::step])


def sync_walk(client: httpx.Client, walk: dict[str, Any]) -> int:
    import json

    from app.trails import service, tools

    start = datetime.fromisoformat(walk["start"])
    end = datetime.fromisoformat(walk["end"]) if walk.get("end") else start + timedelta(minutes=walk.get("minutes") or 60)
    points = json.loads(service._route_path(walk["id"]).read_text(encoding="utf-8"))["points"]
    have = {p.get("immich") for p in walk.get("photos") or [] if p.get("immich")} | set(walk.get("immich_removed") or [])
    added = 0
    for asset in search(client, start - timedelta(minutes=NEAR_MINUTES), end + timedelta(minutes=NEAR_MINUTES)):
        if added + len(walk.get("photos") or []) >= min(PER_WALK, tools.MAX_PHOTOS) or asset.get("id") in have or asset.get("isTrashed"):
            continue
        if not wanted(asset, points):
            continue
        r = client.get(f"/api/assets/{asset['id']}/thumbnail", params={"size": "preview"})
        if r.status_code != 200 or not r.content.startswith(b"\xff\xd8"):
            continue
        exif = asset.get("exifInfo") or {}
        try:
            photo = tools.add_photo(walk["id"], r.content, r.content, _taken(asset), exif.get("latitude"), exif.get("longitude"),
                                    exif.get("exifImageWidth"), exif.get("exifImageHeight"))
        except ValueError as exc:
            logger.info("Immich photo %s not added: %s", asset.get("id"), exc)
            continue
        _tag(walk["id"], photo["id"], asset["id"])
        added += 1
    return added


def _tag(walk_id: str, photo_id: str, asset_id: str) -> None:
    from app.trails import service

    with service._lock:
        doc = service.load()
        for w in doc["walks"]:
            if w["id"] == walk_id:
                for p in w.get("photos") or []:
                    if p["id"] == photo_id:
                        p["immich"] = asset_id
                        p["source"] = "immich"
        service._save(doc)


def sync(now: datetime | None = None) -> int:
    """A few walks a run: ones never looked at, and ones that ended in the last RECHECK_DAYS (looked at again daily)."""
    from app.trails import service

    if not configured():
        return 0
    now = now or datetime.now(timezone.utc)

    def due(w: dict[str, Any]) -> bool:
        end = datetime.fromisoformat(w.get("end") or w["start"])
        if end > now - timedelta(hours=1):
            return False  # still uploading
        checked = w.get("immich_checked")
        if not checked:
            return True
        checked_at = datetime.fromisoformat(checked)
        return checked_at < end + timedelta(days=RECHECK_DAYS) and checked_at < now - timedelta(days=1)

    todo = sorted((w for w in service.load()["walks"] if due(w)), key=lambda w: w["start"], reverse=True)[:PER_RUN]
    added = 0
    with _client() as client:
        for walk in todo:
            added += sync_walk(client, walk)  # an error stops the run (the Jobs page shows it); the walk is tried again next time
            service.set_fields(walk["id"], immich_checked=now.isoformat(timespec="seconds"))
    return added
