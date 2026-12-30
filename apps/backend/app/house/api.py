"""The house (4.5): where each device sits in the 3D model.

    GET /api/v1/house/placements    {placements: {device id: {room, x?, z?, hidden?}}}
    PUT /api/v1/house/placements    replace them
    PUT /api/v1/house/address       {address}: what the Smart Home page says at the top (NEXT_VERSION)

The address is yours and stays in this server's data: it's never in the code, which is public. Reading the placements
gives it too, once there is one.

Device ids are UniFi MACs (from SirisAI's /siris/hub/v1/network, relayed at
/api/v1/assistant/network) or Home Assistant entity ids. A device with no
placement is put in a room by its name (apps/web/src/house/placement.ts).
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.auth import require_user
from app.services import json_store

router = APIRouter(prefix="/api/v1/house", tags=["house"], dependencies=[Depends(require_user)])


class Placement(BaseModel):
    room: str = Field(min_length=1, max_length=40)
    x: float | None = Field(default=None, ge=-20, le=40)
    z: float | None = Field(default=None, ge=-20, le=40)
    hidden: bool = False


class Placements(BaseModel):
    placements: dict[str, Placement] = Field(default_factory=dict, max_length=500)


class Address(BaseModel):
    address: str = Field(default="", max_length=120)


def _path():
    return json_store.data_path("SIRISOS_HOUSE_PATH", "house.json")


def _saved() -> dict[str, Any]:
    raw = json_store.read(_path(), {})
    return raw if isinstance(raw, dict) else {}


@router.get("/placements")
def get_placements() -> dict[str, Any]:
    raw = _saved()
    return {**Placements.model_validate(raw).model_dump(exclude_none=True), **({"address": raw["address"]} if raw.get("address") else {})}


@router.put("/placements")
def put_placements(body: Placements) -> dict[str, Any]:
    placed = body.model_dump(exclude_none=True)
    json_store.write(_path(), {**_saved(), **placed})
    return placed


@router.put("/address")
def put_address(body: Address) -> dict[str, str]:
    address = " ".join(body.address.split())
    json_store.write(_path(), {**{k: v for k, v in _saved().items() if k != "address"}, **({"address": address} if address else {})})
    return {"address": address}
