"""The servers' buttons (12.83.0), through SirisAI, which does them over SSH and says when a server is back.

    GET  /api/v1/server-power                    the servers SirisAI can reach, whether each answers, and what can be done to it
    GET  /api/v1/server-power/{server}/controls  NEXT_VERSION: its services, failed first, and a restart or shutdown that's waiting
    POST /api/v1/server-power                    {key, server, action}: reboot, shutdown (now or after delay_minutes), cancel,
                                                 wake, updates (install them) or service (restart `service`)

Guarded like a cron change: `key` comes from a fresh 2FA code (POST /api/v1/cron/unlock) and lasts 10 minutes. Each one is
in the terminal's activity list. SirisAI reports a failure itself, and that's passed on in its words.

NEXT_VERSION: when SirisAI wants its PIN, or the server wants its sudo password, the answer is a 403 starting "pin_required"
or "sudo_required"; the page asks, and sends the same thing again with it. Neither is ever kept, logged or in the activity list.
"""

from __future__ import annotations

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
         "actions": ["reboot", "shutdown", "updates", "service"] if not s.get("failures") else (["wake"] if s.get("mac") else [])}
        for s in found if s.get("name")]}


@router.get("/{server}/controls")
async def controls(server: str, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    """Empty when SirisAI is too old for it, or the server doesn't answer: the other buttons still work."""
    found = await sirisai_api.get(hub, f"/siris/servers/{quote(server, safe='')}/controls", timeout=15.0)
    found = found if isinstance(found, dict) else {}
    return {"available": bool(found), "services": found.get("services") or [], "pending": found.get("pending")}


class Act(BaseModel):
    key: str = Field(max_length=100)
    server: str = Field(min_length=1, max_length=100, pattern=r"^[^,]+$")  # one at a time: never a list
    action: Literal["reboot", "shutdown", "cancel", "wake", "updates", "service"]
    delay_minutes: int = Field(default=0, ge=0, le=240)
    service: str | None = Field(default=None, max_length=200, pattern=r"^[A-Za-z0-9:_.@\\-]+$")
    pin: str | None = Field(default=None, max_length=32)
    sudo_password: SecretStr | None = Field(default=None, max_length=256)


def _tool(body: Act) -> tuple[str, dict[str, Any]]:
    if body.action == "wake":
        return "ssh_wake", {"servers": body.server}
    if body.action == "updates":
        return "ssh_install_updates", {"server": body.server}
    if body.action == "service":
        return "ssh_restart_service", {"server": body.server, "service": body.service}
    later = {"delay_minutes": body.delay_minutes} if body.delay_minutes and body.action != "cancel" else {}
    return "ssh_power", {"action": body.action, "servers": body.server, **later}


def _said(body: Act, result: Any) -> str:
    name, when = body.server, f" in {body.delay_minutes} minutes" if body.delay_minutes else ""
    if body.action == "updates":
        if isinstance(result, dict) and result.get("status") == "nothing to install":
            return f"{name} is up to date: nothing to install."
        count = result.get("updates") if isinstance(result, dict) else None
        return f"{name} is installing {f'{count} update' + ('' if count == 1 else 's') if count else 'its updates'}. You'll be told if it needs a restart."
    return {
        "reboot": f"{name} will restart{when}." if when else f"{name} is restarting. You'll be told when it's back.",
        "shutdown": f"{name} will shut down{when}." if when else f"{name} is shutting down.",
        "cancel": f"Cancelled. {name} stays on.",
        "wake": f"Sent {name} the wake-up signal. You'll be told if it answers.",
        "service": f"Restarted {(body.service or '').removesuffix('.service')} on {name}.",
    }[body.action]


@router.post("")
async def act(body: Act, request: Request, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    client = security_api.client_of(request)
    if not _is_unlocked(body.key, client):
        raise HTTPException(status_code=403, detail="locked: enter a 2FA code first.")
    if body.action == "service" and not body.service:
        raise HTTPException(status_code=422, detail="Which service?")
    if body.server not in {s["name"] for s in (await servers(hub))["servers"]}:  # "all" too
        raise HTTPException(status_code=404, detail="SirisAI doesn't look after that server.")
    tool, arguments = _tool(body)
    try:
        out = await sirisai_api.post(hub, f"/siris/tools/{tool}/run", timeout=90.0,
                                     json=sirisai_api.with_secrets({"arguments": arguments, "confirmed": True}, body.pin, body.sudo_password))
    except sirisai_api.SirisAIError as exc:
        text = str(exc).removeprefix("SirisAI: ")
        if sirisai_api.asks(text):
            raise HTTPException(status_code=403, detail=text) from None
        if exc.status == 404:
            raise HTTPException(status_code=409, detail="This SirisAI is too old for that button. Update it first.") from None
        raise HTTPException(status_code=exc.status, detail=text) from None
    result = ((out or {}).get("tool_call") or {}).get("result")
    # Each server's answer: a list from ssh_wake, "results" from ssh_power, one of its own from the others.
    rows = result if isinstance(result, list) else (result.get("results") or [result]) if isinstance(result, dict) else []
    failed = [r for r in rows if isinstance(r, dict) and (r.get("status") == "failed" or r.get("error"))]
    if rows and len(failed) == len(rows):
        raise HTTPException(status_code=409, detail=failed[0].get("detail") or failed[0].get("error") or "It didn't start.")
    store.audit(f"power-{body.action}", client=client, host=body.server, **({"service": body.service} if body.action == "service" else {}))
    return {"message": _said(body, result)}
