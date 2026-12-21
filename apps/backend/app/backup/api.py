"""Backups of SirisOS's own data (3.7).

    GET  /api/v1/backups                  status and every backup, newest first
    POST /api/v1/backups                  make one now
    GET  /api/v1/backups/{name}           download it
    POST /api/v1/backups/{name}/restore   {confirm: "restore"}: put it back (a backup of now is taken first)
"""

from __future__ import annotations

import asyncio
from typing import Any
from xml.etree import ElementTree

import httpx

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.auth import require_user
from app.backup import offsite, service

router = APIRouter(prefix="/api/v1/backups", tags=["backups"], dependencies=[Depends(require_user)])


class Restore(BaseModel):
    confirm: str


@router.get("")
def list_backups() -> dict[str, Any]:
    return {**service.status(), "backups": service.backups()}


@router.post("/check")
async def check_backup() -> dict[str, Any]:
    """Check the newest backup would restore (8.9); weekly by itself."""
    return await asyncio.to_thread(service.check)


@router.get("/offsite")
async def offsite_list() -> dict[str, Any]:
    """12.64: what's in the off-site storage, newest first."""
    if not offsite.configured():
        return {**offsite.status(), "files": []}
    try:
        return {**offsite.status(), "files": await asyncio.to_thread(offsite.listing)}
    except (offsite.OffsiteError, httpx.HTTPError, ElementTree.ParseError) as exc:
        raise HTTPException(status_code=502, detail=_said(exc)) from None


@router.post("/offsite/send")
async def offsite_send() -> dict[str, Any]:
    """Send the newest backup now (making one first if there isn't one)."""
    if not offsite.configured():
        raise HTTPException(status_code=409, detail=f"Off-site backups aren't set up: {', '.join(offsite.missing())}.")
    newest = next(iter(service.backups()), None) or await asyncio.to_thread(service.create, "manual")
    try:
        return await asyncio.to_thread(offsite.send, newest["name"])
    except offsite.OffsiteError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from None


@router.post("/offsite/check")
async def offsite_check() -> dict[str, Any]:
    """Bring the newest back, decrypt it and check every file; weekly by itself."""
    if not offsite.configured():
        raise HTTPException(status_code=409, detail="Off-site backups aren't set up.")
    return await asyncio.to_thread(offsite.check)


@router.post("/offsite/{name}/fetch")
async def offsite_fetch(name: str) -> dict[str, Any]:
    """Bring one back into the backups list, where it restores like any other."""
    if not offsite.configured():
        raise HTTPException(status_code=409, detail="Off-site backups aren't set up.")
    try:
        return await asyncio.to_thread(offsite.fetch, name)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="No such backup in the storage.") from None
    except (offsite.OffsiteError, httpx.HTTPError, ElementTree.ParseError) as exc:
        raise HTTPException(status_code=502, detail=_said(exc)) from None


def _said(exc: Exception) -> str:
    return str(exc) if isinstance(exc, offsite.OffsiteError) else f"The storage couldn't be reached ({type(exc).__name__})."


@router.post("")
async def make_backup() -> dict[str, Any]:
    try:
        return await asyncio.to_thread(service.create, "manual")
    except OSError as exc:
        raise HTTPException(status_code=503, detail=f"Couldn't write the backup to {service.backup_dir()}: {exc.strerror or exc}") from exc


@router.get("/{name}")
def download(name: str) -> FileResponse:
    try:
        return FileResponse(service.path_of(name), media_type="application/gzip", filename=name)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="No such backup.") from exc


@router.post("/{name}/restore")
async def restore(name: str, body: Restore) -> dict[str, Any]:
    if body.confirm != "restore":
        raise HTTPException(status_code=400, detail='Type "restore" to confirm.')
    try:
        return await asyncio.to_thread(service.restore, name)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="No such backup.") from exc
    except (ValueError, KeyError, OSError) as exc:
        raise HTTPException(status_code=422, detail=f"That backup can't be restored: {exc}") from exc
