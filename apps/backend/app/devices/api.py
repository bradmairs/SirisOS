"""Paired devices (12.21): see service.py.

    POST   /api/v1/devices/pair        signed in: a pairing code {code, expires_in}; any earlier one stops
    DELETE /api/v1/devices/pair        signed in: stop the code
    POST   /api/v1/devices/claim       {code, name, platform, app_version?}: the device's key, shown once (no sign-in)
    POST   /api/v1/devices/session     {key, app_version?}: a one-hour session for the device (no sign-in)

12.22: claim and session also answer `server_version` and `app_min_version`, so the app can say which side
needs updating. See docs/apple-app.md.
    GET    /api/v1/devices             signed in: the paired devices
    DELETE /api/v1/devices/{id}        signed in: unpair one (its session stops at once)

Claim and session share the sign-in rate limit: 8 failures in 15 minutes from one address.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.auth import JWT_ALGORITHM, require_user
from app.devices import service
from app.secrets_config import jwt_secret
from app.security import api as security_api, service as security

router = APIRouter(prefix="/api/v1/devices", tags=["devices"])

SESSION_SECONDS = 3600


class Claim(BaseModel):
    code: str = Field(min_length=4, max_length=20)
    name: str = Field(default="", max_length=60)
    platform: str = Field(default="", max_length=20)
    app_version: str | None = Field(default=None, max_length=20)


class KeyIn(BaseModel):
    key: str = Field(min_length=10, max_length=200)
    app_version: str | None = Field(default=None, max_length=20)


def _versions() -> dict[str, str]:
    from app.main import API_VERSION

    return {"server_version": API_VERSION, "app_min_version": service.APP_MIN_VERSION}


def _limited(request: Request) -> str:
    client = security_api.client_of(request)
    wait = security.blocked_for(client)
    if wait:
        raise HTTPException(status_code=429, detail="Too many attempts. Try again soon.", headers={"Retry-After": str(wait)})
    return client


def _session(username: str, device_id: str) -> tuple[str, int]:
    now = datetime.now(timezone.utc)
    payload = {"sub": username, "iat": now, "exp": now + timedelta(seconds=SESSION_SECONDS), "iss": "sirisos-api", "device": device_id}
    return jwt.encode(payload, jwt_secret(), algorithm=JWT_ALGORITHM), SESSION_SECONDS


@router.post("/pair", dependencies=[Depends(require_user)])
def pair() -> dict[str, Any]:
    return {"code": service.new_code(), "expires_in": service.CODE_SECONDS}


@router.delete("/pair", dependencies=[Depends(require_user)])
def stop_pairing() -> dict[str, Any]:
    service.cancel_code()
    return {"code": None}


@router.post("/claim")
def claim(body: Claim, request: Request) -> dict[str, Any]:
    from app.main import AUTH_USERNAME

    client = _limited(request)
    if not service.take_code(body.code):
        security.failed(client)
        raise HTTPException(status_code=401, detail="That code isn't right or has run out. Make a new one in SirisOS, Security.")
    try:
        device, key = service.add(body.name, body.platform, body.app_version)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    security.succeeded(client)
    token, expires_in = _session(AUTH_USERNAME, device.id)
    return {"device": service.public(device), "key": key, "access_token": token, "token_type": "bearer",
            "expires_in": expires_in, "username": AUTH_USERNAME, **_versions()}


@router.post("/session")
def session(body: KeyIn, request: Request) -> dict[str, Any]:
    from app.main import AUTH_USERNAME

    client = _limited(request)
    device = service.by_key(body.key, body.app_version)
    if device is None:
        security.failed(client)
        raise HTTPException(status_code=401, detail="This device isn't paired with SirisOS any more. Pair it again.")
    token, expires_in = _session(AUTH_USERNAME, device.id)
    return {"access_token": token, "token_type": "bearer", "expires_in": expires_in, "username": AUTH_USERNAME,
            "device": service.public(device), **_versions()}


@router.get("", dependencies=[Depends(require_user)])
def list_devices() -> dict[str, Any]:
    return {"devices": [service.public(d) for d in service.devices()]}


@router.delete("/{device_id}", dependencies=[Depends(require_user)])
def unpair(device_id: str) -> dict[str, Any]:
    if not service.remove(device_id):
        raise HTTPException(status_code=404, detail="No such device.")
    return {"removed": True}
