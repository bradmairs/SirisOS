"""Your own lists (a packing list), which SirisAI keeps: read, ticked and changed through its hub."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app import service_key
from app.entrypoint import app
from app.hub import sirisai_api
from tests.test_hub import AUTH

LISTS = json.loads((Path(__file__).parent / "contracts" / "sirisai-hub-v1" / "lists.json").read_text())


@pytest.fixture
def client():
    return TestClient(app, headers=AUTH)


@pytest.fixture
def asked(monkeypatch):
    seen: list[tuple] = []

    async def raw(hub, method, path, timeout=60.0, **kwargs):
        seen.append((method, path, kwargs.get("json")))
        if path.endswith("/gone/again"):
            return httpx.Response(404, json={"detail": "That list isn't there any more."})
        if path.endswith("/broken/again"):
            return httpx.Response(500, text="Internal Server Error")
        return httpx.Response(200, json=LISTS)

    monkeypatch.setattr(sirisai_api, "raw", raw)
    return seen


def test_each_change_goes_to_sirisai_and_answers_with_the_lists(client, asked):
    base = "/api/v1/tasks/lists/own"
    for method, path, body, want in [
        ("POST", "", {"name": "Packing for Bali"}, ("POST", "", {"name": "Packing for Bali", "items": []})),
        ("POST", "/l1a2b3c/items", {"item": " Hat "}, ("POST", "/l1a2b3c/items", {"item": "Hat"})),
        ("POST", "/l1a2b3c/done", {"item": "Passport", "done": False}, ("POST", "/l1a2b3c/items/done", {"item": "Passport", "done": False})),
        ("POST", "/l1a2b3c/remove", {"item": "Passport"}, ("POST", "/l1a2b3c/items/remove", {"item": "Passport"})),
        ("POST", "/l1a2b3c/again", None, ("POST", "/l1a2b3c/again", None)),
        ("DELETE", "/l1a2b3c", None, ("DELETE", "/l1a2b3c", None)),
        ("POST", "/restore", None, ("POST", "/restore", None)),
    ]:
        answer = client.request(method, base + path, json=body)
        assert answer.status_code == 200 and answer.json()["own"][0]["name"] == "Packing list", path
        assert asked[-1] == (want[0], "/siris/hub/v1/lists/own" + want[1], want[2])


def test_what_sirisai_refuses_is_said(client, asked):
    answer = client.post("/api/v1/tasks/lists/own/gone/again")
    assert answer.status_code == 404 and answer.json()["detail"] == "That list isn't there any more."
    broken = client.post("/api/v1/tasks/lists/own/broken/again")
    assert broken.status_code == 502 and broken.json()["detail"] == "SirisAI couldn't do that."
    sent = len(asked)
    assert client.delete("/api/v1/tasks/lists/own/..%2Fbrief").status_code in (404, 405)
    assert client.post("/api/v1/tasks/lists/own/L.1/again").status_code == 404 and len(asked) == sent


def test_the_service_key_does_not_open_them():
    rows = next(v for v in vars(service_key).values() if isinstance(v, (list, tuple)) and v and isinstance(v[0], tuple) and hasattr(v[0][1], "match") and any(m == "DELETE" for m, _ in v))
    for method, path in (("POST", "/api/v1/tasks/lists/own"), ("DELETE", "/api/v1/tasks/lists/own/l1"), ("POST", "/api/v1/tasks/lists/own/l1/done")):
        assert not any(m == method and rx.match(path) for m, rx in rows), path
