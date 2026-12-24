"""The UPS (NEXT_VERSION).

    GET    /api/v1/ups    mains or battery, charge, time left, who's listening, and the last power cuts
    PUT    /api/v1/ups    {host}: the machine the UPS is plugged into. It's asked first, and saved only if it answers
    DELETE /api/v1/ups    stop watching it; the power cuts are kept
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth import require_user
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
