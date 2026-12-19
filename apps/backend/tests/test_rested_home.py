"""12.51: Home's morning "how rested?" goes on a quick read of today's daily record, not the whole Health overview."""

from __future__ import annotations

import httpx
import pytest
from fastapi.testclient import TestClient

from app.entrypoint import app
from app.hub import service as hub_service
from app.hub.service import reset_hub
from app.tasks import service as tasks
from tests.test_hub import AUTH, ENV

STATE: dict = {"days": [], "asked": []}


def handler(request: httpx.Request) -> httpx.Response:
    STATE["asked"].append(request.url.path)
    if request.url.path == "/siris/hub/v1/health/days":
        return httpx.Response(200, json={"guest_mode": False, "days": STATE["days"]})
    return httpx.Response(404)


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(hub_service, "transport", httpx.MockTransport(handler))
    reset_hub(ENV)
    STATE.update(days=[], asked=[])
    with TestClient(app) as c:
        yield c


def test_not_rated_yet_then_rated(client):
    today = tasks.today().isoformat()
    STATE["days"] = [{"date": today, "metrics": {"steps": 1200}}]
    r = client.get("/api/v1/health/rested", headers=AUTH).json()
    assert r == {"date": today, "available": True, "today": None}
    assert "/siris/hub/v1/health/overview" not in STATE["asked"]  # never the overview
    STATE["days"] = [{"date": today, "metrics": {"rested": 4.0}}]
    assert client.get("/api/v1/health/rested", headers=AUTH).json()["today"] == 4.0


def test_without_sirisai_it_says_so(client, monkeypatch):
    monkeypatch.setattr(hub_service, "transport", httpx.MockTransport(lambda r: httpx.Response(503)))
    reset_hub(ENV)
    assert client.get("/api/v1/health/rested", headers=AUTH).json()["available"] is False
