"""Restart, shut down or wake a server (NEXT_VERSION), through SirisAI, which does it over SSH and says when it's back.

    GET  /api/v1/server-power    the servers SirisAI can reach, whether each answers, and what can be done to it
    POST /api/v1/server-power    {key, server, action}: reboot, shutdown or wake

Guarded like a cron change: `key` comes from a fresh 2FA code (POST /api/v1/cron/unlock) and lasts 10 minutes. Each one is
in the terminal's activity list. SirisAI reports a failure itself (no sudo for it, say), and that's passed on in its words.
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.auth import require_user
from app.cron.api import _is_unlocked
from app.hub import sirisai_api
from app.hub.service import Hub, get_hub
from app.security import api as security_api
from app.terminal import service as terminal
from app.terminal import store

router = APIRouter(prefix="/api/v1/server-power", tags=["server power"], dependencies=[Depends(require_user)])


@router.get("")
async def servers(hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    out: dict[str, Any] = {"available": False, "set_up": False, "servers": [], "two_factor": terminal.two_factor()["set_up"]}
    try:
        response = await sirisai_api.raw(hub, "GET", "/siris/servers", timeout=10.0)
        if response.status_code == 404:  # SirisAI is there, with no servers to look after yet
            return {**out, "available": True}
        found = response.json() if response.status_code < 400 else None
    except (sirisai_api.SirisAIError, ValueError):
        return out
    if not isinstance(found, list):
        return out
    return {**out, "available": True, "set_up": bool(found), "servers": [
        {"name": s.get("name"), "host": s.get("host"), "up": not s.get("failures"), "last_ok": s.get("last_ok"),
         "actions": ["reboot", "shutdown"] if not s.get("failures") else (["wake"] if s.get("mac") else [])}
        for s in found if s.get("name")]}


class Act(BaseModel):
    key: str = Field(max_length=100)
    server: str = Field(min_length=1, max_length=100, pattern=r"^[^,]+$")  # one at a time: never a list
    action: Literal["reboot", "shutdown", "wake"]


@router.post("")
async def act(body: Act, request: Request, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    client = security_api.client_of(request)
    if not _is_unlocked(body.key, client):
        raise HTTPException(status_code=403, detail="locked: enter a 2FA code first.")
    if body.server not in {s["name"] for s in (await servers(hub))["servers"]}:  # "all" too
        raise HTTPException(status_code=404, detail="SirisAI doesn't look after that server.")
    tool, arguments = ("ssh_wake", {"servers": body.server}) if body.action == "wake" else ("ssh_power", {"action": body.action, "servers": body.server})
    try:
        out = await sirisai_api.post(hub, f"/siris/tools/{tool}/run", json={"arguments": arguments, "confirmed": True}, timeout=60.0)
    except sirisai_api.SirisAIError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc).removeprefix("SirisAI: ")) from None
    result = ((out or {}).get("tool_call") or {}).get("result")
    rows = (result.get("results") if isinstance(result, dict) else None) or []
    if rows and all(r.get("status") == "failed" for r in rows):
        raise HTTPException(status_code=409, detail=rows[0].get("detail") or rows[0].get("error") or "It didn't start.")
    store.audit(f"power-{body.action}", client=client, host=body.server)
    said = {"reboot": f"{body.server} is restarting. You'll be told when it's back.", "shutdown": f"{body.server} is shutting down.",
            "wake": f"Sent {body.server} the wake-up signal. You'll be told if it answers."}
    return {"message": said[body.action]}
