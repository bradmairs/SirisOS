"""The UPS (12.84.0).

    GET    /api/v1/ups    mains or battery, charge, time left, who's listening, and the last power cuts
    PUT    /api/v1/ups    {host}: the machine the UPS is plugged into. It's asked first, and saved only if it answers
    DELETE /api/v1/ups    stop watching it; the power cuts are kept
    GET    /api/v1/ups/shutdown    (NEXT_VERSION) each server SirisAI looks after: does it shut itself down in a power cut, and has it practised?
    POST   /api/v1/ups/shutdown    {key, server, action: setup|practice|remove, user?, password?}: SirisAI does it over SSH, up to 3 minutes

The POST is guarded like the server buttons (serverpower/api.py): a 2FA key, and SirisAI's PIN or the server's sudo password
when it asks. The UPS's password is passed on and never kept, logged or in the activity list here.
"""

from __future__ import annotations

import ipaddress
from typing import Any, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, SecretStr

from app.auth import require_user
from app.cron.api import _is_unlocked
from app.hub import sirisai_api
from app.hub.service import Hub, get_hub
from app.security import api as security_api
from app.terminal import service as terminal
from app.terminal import store
from app.ups import service

router = APIRouter(prefix="/api/v1/ups", tags=["ups"], dependencies=[Depends(require_user)])


@router.get("")
async def get_ups() -> dict[str, Any]:
    return service.view()


class Where(BaseModel):
    host: str = Field(min_length=1, max_length=253)


@router.put("")
async def connect(body: Where) -> dict[str, Any]:
    try:
        await service.connect(body.host)
    except service.UpsError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    return service.view()


@router.delete("")
async def disconnect() -> dict[str, Any]:
    service.disconnect()
    return service.view()


# -- shutting down in a power cut (NEXT_VERSION) ---------------------------------------------------------------------------


def _only_here(host: str) -> bool:
    """An address other machines can't reach the UPS's machine by."""
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host in ("localhost", "host.docker.internal")


@router.get("/shutdown")
async def shutdown(hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    now = service.view()
    out: dict[str, Any] = {"available": False, "two_factor": terminal.two_factor()["set_up"], "servers": []}
    if not now["set_up"]:
        return out
    found = await sirisai_api.get(hub, "/siris/servers/power-cut", timeout=10.0)
    if not isinstance(found, dict) or not isinstance(found.get("servers"), list):
        return out
    listening = now.get("listening")
    rows = []
    for s in found["servers"]:
        owner = s.get("host") == now.get("host")
        # Listening is only sure when the UPS says so by address; a server known by name may be listening all the same.
        rows.append({"name": s.get("name"), "has_ups": owner, "set_up": bool(s.get("set_up")), "listening": None if listening is None else s.get("host") in listening,
                     "practised_at": s.get("practised_at"), "practice": s.get("practice")})
    return {**out, "available": True, "servers": rows}


class Shutdown(BaseModel):
    key: str = Field(max_length=100)
    server: str = Field(min_length=1, max_length=100)
    action: Literal["setup", "practice", "remove"]
    user: str = Field(default="monuser", max_length=64)
    password: SecretStr = Field(default=SecretStr(""), max_length=64)
    pin: str | None = Field(default=None, max_length=32)
    sudo_password: SecretStr | None = Field(default=None, max_length=256)


@router.post("/shutdown")
async def shutdown_act(body: Shutdown, request: Request, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    client = security_api.client_of(request)
    if not _is_unlocked(body.key, client):
        raise HTTPException(status_code=403, detail="locked: enter a 2FA code first.")
    now = service.view()
    if not now["set_up"]:
        raise HTTPException(status_code=409, detail="Connect the UPS first.")
    host, name = str(now.get("host") or ""), service.load().get("name") or "ups"
    if body.action == "setup" and _only_here(host):
        raise HTTPException(status_code=422, detail="SirisOS knows the UPS's machine as itself. Set it up by its network address, so the others can find it.")
    if body.server not in {s["name"] for s in (await shutdown(hub))["servers"]}:
        raise HTTPException(status_code=404, detail="SirisAI doesn't look after that server.")
    send = {"action": body.action, "ups": name, "ups_host": host, "user": body.user, "password": body.password.get_secret_value()}
    try:
        await sirisai_api.post(hub, f"/siris/servers/{quote(body.server, safe='')}/power-cut", timeout=230.0,
                               json=sirisai_api.with_secrets(send, body.pin, body.sudo_password))
    except sirisai_api.SirisAIError as exc:
        text = str(exc).removeprefix("SirisAI: ")
        raise HTTPException(status_code=403 if sirisai_api.asks(text) else exc.status, detail=text) from None
    store.audit(f"power-cut-{body.action}", client=client, host=body.server)
    await service.check()  # who's listening now
    said = {"setup": f"{body.server} will shut itself down before the battery runs out. Practise once to be sure.",
            "practice": f"It works: told the power was out, {body.server} went to shut itself down. Nothing was turned off.",
            "remove": f"{body.server} no longer shuts itself down in a power cut."}[body.action]
    return {**await shutdown(hub), "message": said}
