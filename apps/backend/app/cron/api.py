"""Cron jobs on the servers (12.58): see them, and add, change or remove them, through SirisAI (4.59), which reads each
server's crontab over SSH.

    GET  /api/v1/cron            every server and its jobs. `cached`: what SirisAI last saw, at once
    POST /api/v1/cron/preview    {schedule, command?, host?}: in words, the next runs, and what would stop it working
    POST /api/v1/cron/unlock     {code}: a fresh 2FA code allows changes for 10 minutes; gives the key /edit needs
    POST /api/v1/cron/edit       {key, action, host, ...}: add, change, delete, enable, disable, watch or unwatch a job
    POST /api/v1/cron/hosts      {key, target, pin?}: a server to read, as user@address (12.83.0)
    POST /api/v1/cron/hosts/remove   {key, target, pin?}: stop reading one. Its jobs stay on it and keep running

A cron job is a command that runs on a server, so changing one is guarded like the terminal: a signed-in session isn't
enough. The key lives in this process's memory and the page's, and only works from where it was unlocked. Each change is
in the terminal's activity list, with what was changed but never the command (it can hold a password).
"""

from __future__ import annotations

import secrets
import threading
import time
from typing import Any, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, SecretStr

from app.auth import require_user
from app.hub import sirisai_api
from app.hub.service import Hub, get_hub
from app.security import api as security_api
from app.terminal import service as terminal
from app.terminal import store
from app.terminal.api import _check_code

router = APIRouter(prefix="/api/v1/cron", tags=["cron"], dependencies=[Depends(require_user)])

UNLOCK_SECONDS = 600
OLD_SIRISAI = "Update SirisAI to 4.59 or later to change cron jobs from here."

_unlocked: dict[str, tuple[str, float]] = {}  # key -> (client, expires)
_lock = threading.Lock()


def _new_key(client: str) -> str:
    key, now = secrets.token_urlsafe(32), time.monotonic()
    with _lock:
        for k in [k for k, v in _unlocked.items() if v[1] < now]:
            _unlocked.pop(k, None)
        _unlocked[key] = (client, now + UNLOCK_SECONDS)
    return key


def _is_unlocked(key: str, client: str) -> bool:
    with _lock:
        found = _unlocked.get(key)
    return bool(found) and found[0] == client and found[1] >= time.monotonic()


def reset() -> None:
    with _lock:
        _unlocked.clear()


def _fail(exc: sirisai_api.SirisAIError) -> HTTPException:
    text = str(exc).removeprefix("SirisAI: ")
    if sirisai_api.asks(text):
        return HTTPException(status_code=403, detail=text)
    if exc.status in (404, 405):
        return HTTPException(status_code=409, detail=OLD_SIRISAI)
    return HTTPException(status_code=exc.status, detail=text)


@router.get("")
async def overview(cached: bool = False, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    body = await sirisai_api.get(hub, "/siris/cron_jobs/overview", params={"cached": "true"} if cached else None, timeout=45.0)
    ok = isinstance(body, dict)
    return {"available": ok, "hosts": body.get("hosts") or [] if ok else [], "at": body.get("at") if ok else None,
            "cached": cached, "two_factor": terminal.two_factor()["set_up"]}


class Preview(BaseModel):
    schedule: str = Field(max_length=200)
    command: str = Field("", max_length=4000)
    host: str = Field("", max_length=300)


@router.post("/preview")
async def preview(body: Preview, hub: Hub = Depends(get_hub)) -> Any:
    try:
        return await sirisai_api.post(hub, "/siris/cron_jobs/preview", json=body.model_dump(), timeout=15.0)
    except sirisai_api.SirisAIError as exc:
        raise _fail(exc) from None


class Code(BaseModel):
    code: str = Field(min_length=6, max_length=12)


@router.post("/unlock")
def unlock(body: Code, request: Request) -> dict[str, Any]:
    if not terminal.two_factor()["set_up"]:
        raise HTTPException(status_code=403, detail="Set up 2FA on the Terminal page first.")
    client = security_api.client_of(request)
    try:
        _check_code(body.code, client, "cron")
    except HTTPException as exc:  # a 401 would sign the web app out, and only the code was wrong
        if exc.status_code != 401:
            raise
        raise HTTPException(status_code=422, detail=exc.detail) from None
    store.audit("cron-unlocked", client=client)
    return {"key": _new_key(client), "expires_in": UNLOCK_SECONDS}


class Edit(BaseModel):
    key: str = Field(max_length=100)
    action: Literal["add", "change", "delete", "enable", "disable", "watch", "unwatch", "run"]
    host: str = Field(min_length=1, max_length=300)
    line: str = Field("", max_length=5000)
    schedule: str | None = Field(None, max_length=200)
    command: str | None = Field(None, max_length=4000)
    name: str | None = Field(None, max_length=200)
    watch: bool = False
    # 12.62: a job in a system file (/etc/crontab, /etc/cron.d), or one Hermes Agent runs itself
    file: str | None = Field(None, max_length=300)
    hermes_id: str | None = Field(None, max_length=80)
    hermes_home: str | None = Field(None, max_length=300)
    prompt: str | None = Field(None, max_length=8000)
    sudo_password: SecretStr | None = Field(default=None, max_length=256, description="A server's sudo password, after SirisAI asked for it (sudo_required). Passed on, never kept.")


@router.post("/edit")
async def edit(body: Edit, request: Request, hub: Hub = Depends(get_hub)) -> Any:
    client = security_api.client_of(request)
    if not _is_unlocked(body.key, client):
        raise HTTPException(status_code=403, detail="locked: enter a 2FA code to change cron jobs.")
    try:
        out = await sirisai_api.post(hub, "/siris/cron_jobs/edit", json=sirisai_api.with_secrets(
            body.model_dump(exclude={"key", "sudo_password"}, exclude_none=True), None, body.sudo_password), timeout=45.0)
    except sirisai_api.SirisAIError as exc:
        raise _fail(exc) from None
    store.audit(f"cron-{body.action}", client=client, host=body.host)
    return out


class HostChange(BaseModel):
    key: str = Field(max_length=100)
    target: str = Field(min_length=3, max_length=300, pattern=r"^[A-Za-z0-9_.-]+@[A-Za-z0-9.-]+(:\d{1,5})?$")
    pin: str | None = Field(None, max_length=32)


async def _change_host(body: HostChange, request: Request, hub: Hub, add: bool) -> Any:
    """SirisAI checks it can sign in to a new server before keeping it. It wants its own PIN for this when it has one:
    its refusal is a 403, passed on so the page can ask for the PIN. The PIN is only passed through, never kept."""
    client = security_api.client_of(request)
    if not _is_unlocked(body.key, client):
        raise HTTPException(status_code=403, detail="locked: enter a 2FA code to change the servers.")
    try:
        if add:
            r = await sirisai_api.raw(hub, "POST", "/siris/cron_jobs/hosts", json={"target": body.target, "pin": body.pin}, timeout=45.0)
        else:
            r = await sirisai_api.raw(hub, "DELETE", f"/siris/cron_jobs/hosts/{quote(body.target, safe='@')}", params={"pin": body.pin} if body.pin else None, timeout=45.0)
    except sirisai_api.SirisAIError as exc:
        raise _fail(exc) from None
    if r.status_code >= 400:
        try:
            detail = r.json().get("detail")
        except ValueError:
            detail = None
        if r.status_code == 403:
            raise HTTPException(status_code=403, detail=f"pin: {detail or 'SirisAI needs its PIN.'}")
        raise HTTPException(status_code=r.status_code if r.status_code in (404, 409, 422, 429) else 502, detail=str(detail or "SirisAI couldn't do that."))
    store.audit("cron-server-added" if add else "cron-server-removed", client=client, host=body.target)
    return r.json()


@router.post("/hosts")
async def add_host(body: HostChange, request: Request, hub: Hub = Depends(get_hub)) -> Any:
    return await _change_host(body, request, hub, True)


@router.post("/hosts/remove")
async def remove_host(body: HostChange, request: Request, hub: Hub = Depends(get_hub)) -> Any:
    return await _change_host(body, request, hub, False)
