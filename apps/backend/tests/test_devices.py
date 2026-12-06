"""Paired devices (12.21): the iPhone and Watch apps pair with a code and sign in with their own key."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.devices import service
from app.entrypoint import app
from app.security import service as security
from tests.test_hub import AUTH


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_DEVICES_PATH", str(tmp_path / "devices.json"))
    service.reset()
    security.reset()
    yield TestClient(app)
    service.reset()
    security.reset()


def _pair(client) -> dict:
    code = client.post("/api/v1/devices/pair", headers=AUTH).json()["code"]
    r = client.post("/api/v1/devices/claim", json={"code": code.lower(), "name": "Brad's iPhone", "platform": "ios"})
    assert r.status_code == 200, r.text
    return r.json()


def test_pairing_needs_sign_in(client):
    assert client.post("/api/v1/devices/pair").status_code == 401
    assert client.get("/api/v1/devices").status_code == 401


def test_a_code_pairs_a_device_once(client):
    code = client.post("/api/v1/devices/pair", headers=AUTH).json()["code"]
    assert len(code) == 9 and code[4] == "-"
    first = client.post("/api/v1/devices/claim", json={"code": code.replace("-", " "), "name": "iPhone", "platform": "ios"})
    assert first.status_code == 200
    body = first.json()
    assert body["key"].startswith("sdk_") and body["access_token"]
    assert body["device"]["name"] == "iPhone" and "key_hash" not in body["device"]
    again = client.post("/api/v1/devices/claim", json={"code": code, "name": "Other"})
    assert again.status_code == 401
    listed = client.get("/api/v1/devices", headers=AUTH).json()["devices"]
    assert [d["name"] for d in listed] == ["iPhone"]
    assert body["key"] not in (tmp := str(listed)) and "key_hash" not in tmp


def test_a_new_code_stops_the_old_one(client):
    old = client.post("/api/v1/devices/pair", headers=AUTH).json()["code"]
    client.post("/api/v1/devices/pair", headers=AUTH)
    assert client.post("/api/v1/devices/claim", json={"code": old}).status_code == 401


def test_a_code_runs_out(client, monkeypatch):
    code = client.post("/api/v1/devices/pair", headers=AUTH).json()["code"]
    real = service.time.monotonic
    monkeypatch.setattr(service.time, "monotonic", lambda: real() + service.CODE_SECONDS + 1)
    assert client.post("/api/v1/devices/claim", json={"code": code}).status_code == 401


def test_the_key_opens_a_session_that_works(client):
    paired = _pair(client)
    s = client.post("/api/v1/devices/session", json={"key": paired["key"]})
    assert s.status_code == 200 and s.json()["expires_in"] == 3600
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {s.json()['access_token']}"})
    assert me.status_code == 200
    assert client.get("/api/v1/devices", headers=AUTH).json()["devices"][0]["last_seen"]


def test_unpairing_locks_the_device_out_at_once(client):
    paired = _pair(client)
    token = {"Authorization": f"Bearer {paired['access_token']}"}
    assert client.get("/api/v1/auth/me", headers=token).status_code == 200
    assert client.delete(f"/api/v1/devices/{paired['device']['id']}", headers=AUTH).json() == {"removed": True}
    assert client.get("/api/v1/auth/me", headers=token).status_code == 401
    assert client.post("/api/v1/devices/session", json={"key": paired["key"]}).status_code == 401
    assert client.delete(f"/api/v1/devices/{paired['device']['id']}", headers=AUTH).status_code == 404


def test_wrong_codes_and_keys_are_rate_limited(client):
    for _ in range(security.MAX_FAILURES):
        assert client.post("/api/v1/devices/session", json={"key": "sdk_" + "x" * 30}).status_code == 401
    assert client.post("/api/v1/devices/claim", json={"code": "AAAA-BBBB"}).status_code == 429


def test_a_stopped_code_cannot_pair(client):
    code = client.post("/api/v1/devices/pair", headers=AUTH).json()["code"]
    assert client.delete("/api/v1/devices/pair", headers=AUTH).json() == {"code": None}
    assert client.post("/api/v1/devices/claim", json={"code": code}).status_code == 401
