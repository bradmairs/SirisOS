"""SirisOS API core: health, sign-in and the CORS policy. Feature routers
(the hub and the engineering module) are registered in app.entrypoint."""

from datetime import datetime, timedelta, timezone
import os
import secrets
from typing import Literal

import jwt
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app import changes, live, quiet, speed
from app.assist.tools import ToolUseMiddleware
from app.auth import JWT_ALGORITHM, CurrentUser
from app.service_key import ServiceKeyMiddleware
from app.secrets_config import jwt_secret
from app.services import json_store
from app.services.responses import SafeJSONResponse, invalid, too_far

quiet.setup()

API_VERSION = "12.110.1"
AUTH_USERNAME = os.getenv("SIRISOS_ADMIN_USERNAME", "brad")

JWT_EXPIRY_HOURS = int(os.getenv("SIRISOS_JWT_EXPIRY_HOURS", "24"))


class HealthResponse(BaseModel):
    status: Literal["ok"]
    service: str
    version: str


class LoginRequest(BaseModel):
    username: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    username: str


class CurrentUserResponse(BaseModel):
    username: str


app = FastAPI(
    title="SirisOS API",
    description="The hub for the Siris apps, plus the SirisOS engineering module (ADR 106).",
    version=API_VERSION,
    default_response_class=SafeJSONResponse,
    # FastAPI can report requests and errors to a monitoring service. Nothing about SirisOS goes anywhere.
    telemetry={"tracing": False, "metrics": False, "logs": False, "operation_spans": False, "auto_configure": False},
)
app.add_exception_handler(RequestValidationError, invalid)
app.add_exception_handler(OverflowError, too_far)

app.add_middleware(ToolUseMiddleware)  # 12.67: which tools get used
app.add_middleware(changes.WhoMiddleware)  # 12.64: inside the service key, which says when it's SirisAI
json_store.watchers += [changes.saved, live.saved]  # 12.65: and the other screens are told
# SirisAI's service key opens a few read/compute routes (ADR 110).
app.add_middleware(ServiceKeyMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)


app.add_middleware(speed.SpeedMiddleware)  # 12.64: outermost, so it times everything


def _create_access_token(username: str) -> tuple[str, int]:
    expires_in = JWT_EXPIRY_HOURS * 3600
    now = datetime.now(timezone.utc)
    payload = {
        "sub": username,
        "iat": now,
        "exp": now + timedelta(seconds=expires_in),
        "iss": "sirisos-api",
    }
    return jwt.encode(payload, jwt_secret(), algorithm=JWT_ALGORITHM), expires_in


@app.get("", include_in_schema=False)
@app.get("/", tags=["system"])
async def root() -> dict[str, str]:
    return {"name": "SirisOS API", "version": API_VERSION, "docs": "/docs"}


@app.get("/health", response_model=HealthResponse, tags=["system"])
async def health() -> HealthResponse:
    return HealthResponse(status="ok", service="sirisos-api", version=API_VERSION)


@app.post("/api/v1/auth/login", response_model=TokenResponse, tags=["authentication"])
async def login(credentials: LoginRequest, request: Request) -> TokenResponse:
    from app.security import api as security_api, service as security

    client = security_api.client_of(request)
    wait = security.blocked_for(client)
    if wait:
        raise HTTPException(status_code=429, detail=f"Too many wrong passwords. Try again in {max(1, wait // 60)} min.",
                            headers={"Retry-After": str(wait)})
    if not security.password_signin():
        raise HTTPException(status_code=403, detail="Password sign-in is off: use your passkey.")
    from app.secrets_config import admin_password

    allowed = admin_password()
    if allowed is None:  # 9.5: no password, or a published default one, never signs in
        security.failed(client)
        raise HTTPException(status_code=403, detail="Password sign-in is off until SIRISOS_ADMIN_PASSWORD is set (scripts/reset-password.sh). Use your passkey.")
    if not secrets.compare_digest(credentials.username.encode(), AUTH_USERNAME.encode()) or not secrets.compare_digest(
        credentials.password.encode(), allowed.encode()
    ):
        security.failed(client)
        raise HTTPException(status_code=401, detail="Incorrect username or password.")
    security.succeeded(client)
    token, expires_in = _create_access_token(AUTH_USERNAME)
    return TokenResponse(access_token=token, expires_in=expires_in, username=AUTH_USERNAME)


@app.get("/api/v1/auth/me", response_model=CurrentUserResponse, tags=["authentication"])
async def current_user(username: CurrentUser) -> CurrentUserResponse:
    return CurrentUserResponse(username=username)
