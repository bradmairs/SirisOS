"""Shared bearer-JWT check for SirisOS API routes.

Tokens are issued by POST /api/v1/auth/login (app.main). Settings are read on
every call so tests and redeploys never see a stale secret.
"""

from __future__ import annotations

import os
from typing import Annotated

import jwt
from fastapi import Depends, Header, HTTPException
from app.secrets_config import jwt_secret

JWT_ALGORITHM = "HS256"


def require_user(authorization: Annotated[str | None, Header()] = None) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=401,
            detail="Authentication required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        payload = jwt.decode(
            authorization.removeprefix("Bearer ").strip(),
            jwt_secret(),
            algorithms=[JWT_ALGORITHM],
            issuer="sirisos-api",
        )
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired session.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    device = payload.get("device")
    if device is not None:  # 12.21: a paired app's session ends the moment the device is unpaired
        from app.devices import service as devices

        if not any(d.id == device for d in devices.devices()):
            raise HTTPException(status_code=401, detail="This device isn't paired with SirisOS any more.",
                                headers={"WWW-Authenticate": "Bearer"})
    username = payload.get("sub")
    if not isinstance(username, str) or username != os.getenv("SIRISOS_ADMIN_USERNAME", "brad"):
        raise HTTPException(status_code=401, detail="Invalid session user.")
    return username


CurrentUser = Annotated[str, Depends(require_user)]


def device_of(authorization: str | None) -> str | None:
    """12.25: the paired device a session belongs to (None for a person's own sign-in). Call after require_user."""
    try:
        payload = jwt.decode((authorization or "").removeprefix("Bearer ").strip(), jwt_secret(), algorithms=[JWT_ALGORITHM],
                             issuer="sirisos-api")
    except jwt.PyJWTError:
        return None
    device = payload.get("device")
    return str(device) if device else None
