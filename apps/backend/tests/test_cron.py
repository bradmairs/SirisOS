"""12.58: the servers' cron jobs, through SirisAI, with every change behind a fresh 2FA code."""

from __future__ import annotations

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.cron import api as cron_api
from app.entrypoint import app
from app.hub import service as hub_service
from app.hub.service import reset_hub
from app.security import service as security
from app.terminal import service, store, totp
from tests.test_hub import AUTH, ENV

JOB = {"host": "brad@nas", "line": "0 3 * * * /bin/a --token hunter2"}


@pytest.fixture
def world(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_TERMINAL_STATE_PATH", str(tmp_path / "terminal.json"))
    monkeypatch.setenv("SIRISOS_TERMINAL_HOSTS", "home=brad@nas")
    state = {"step": 60_000_000, "sent": [], "old": False, "refuse": None}
    monkeypatch.setattr(totp, "current_step", lambda now=None: state["step"])

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/siris/cron_jobs/overview":
            return httpx.Response(200, json={"hosts": [{"host": "brad@nas", "reachable": True, "jobs": []}], "at": "x" if request.url.params.get("cached") else None})
        if state["old"]:
            return httpx.Response(404, json={"detail": "Not Found"})
        if path == "/siris/cron_jobs/preview":
            return httpx.Response(200, json={"valid": True, "asked": json.loads(request.content)})
        if path == "/siris/cron_jobs/edit":
            if state["refuse"]:
                return httpx.Response(422, json={"detail": state["refuse"]})
            state["sent"].append(json.loads(request.content))
            return httpx.Response(200, json={"line": "new"})
        if path.startswith("/siris/cron_jobs/hosts"):
            pin = json.loads(request.content)["pin"] if request.method == "POST" else request.url.params.get("pin")
            if pin != "4321":
                return httpx.Response(403, json={"detail": "This needs your approval PIN."})
            state["sent"].append((request.method, path, json.loads(request.content) if request.content else None))
            return httpx.Response(200, json={"hosts": ["brad@nas"]})
        return httpx.Response(404)

    monkeypatch.setattr(hub_service, "transport", httpx.MockTransport(handler))
    reset_hub(ENV)
    for m in (service, security, cron_api):
        m.reset()
    yield TestClient(app, headers=AUTH), state
    for m in (service, security, cron_api):
        m.reset()
    reset_hub()


def _two_factor(client, state) -> str:
    secret = client.post("/api/v1/terminal/2fa/setup", json={"password": "change-me"}).json()["secret"]
    assert client.post("/api/v1/terminal/2fa/confirm", json={"code": totp.code_at(secret, state["step"])}).status_code == 200
    state["step"] += 1
    return secret


def test_the_list_and_preview_come_from_sirisai(world):
    client, _ = world
    got = client.get("/api/v1/cron").json()
    assert got["available"] and got["hosts"][0]["host"] == "brad@nas" and got["two_factor"] is False
    assert client.get("/api/v1/cron?cached=true").json()["at"] == "x"
    asked = client.post("/api/v1/cron/preview", json={"schedule": "@daily", "command": "x", "host": "brad@nas"}).json()["asked"]
    assert asked == {"schedule": "@daily", "command": "x", "host": "brad@nas"}
    assert TestClient(app).get("/api/v1/cron").status_code == 401
    assert TestClient(app).post("/api/v1/cron/edit", json={"key": "x", "action": "delete", **JOB}).status_code == 401


def test_a_change_needs_a_fresh_code_which_lasts_ten_minutes(world, monkeypatch):
    client, state = world
    edit = {"action": "delete", **JOB}
    assert client.post("/api/v1/cron/unlock", json={"code": "123456"}).status_code == 403  # no 2FA yet
    secret = _two_factor(client, state)
    assert client.post("/api/v1/cron/edit", json={"key": "guess", **edit}).status_code == 403 and state["sent"] == []
    assert client.post("/api/v1/cron/unlock", json={"code": "000000"}).status_code == 422  # not a 401: that signs the web app out
    code = totp.code_at(secret, state["step"])
    key = client.post("/api/v1/cron/unlock", json={"code": code}).json()["key"]
    assert client.post("/api/v1/cron/unlock", json={"code": code}).status_code == 422  # each code works once
    assert client.post("/api/v1/cron/edit", json={"key": key, **edit}).json() == {"line": "new"}
    assert state["sent"] == [{"action": "delete", "watch": False, **JOB}]  # the key stays here
    # only from where it was unlocked, and only for ten minutes
    assert client.post("/api/v1/cron/edit", json={"key": key, **edit}, headers={"x-forwarded-for": "another-device"}).status_code == 403
    now = cron_api.time.monotonic()
    monkeypatch.setattr(cron_api.time, "monotonic", lambda: now + cron_api.UNLOCK_SECONDS + 5)
    r = client.post("/api/v1/cron/edit", json={"key": key, **edit})
    assert r.status_code == 403 and r.json()["detail"].startswith("locked") and len(state["sent"]) == 1


def test_changes_are_logged_without_the_command(world):
    client, state = world
    secret = _two_factor(client, state)
    key = client.post("/api/v1/cron/unlock", json={"code": totp.code_at(secret, state["step"])}).json()["key"]
    client.post("/api/v1/cron/edit", json={"key": key, "action": "disable", **JOB})
    assert [e["event"] for e in store.recent_audit(2)] == ["cron-disable", "cron-unlocked"]
    assert "hunter2" not in store.audit_path().read_text()


def test_problems_say_what_to_do(world):
    client, state = world
    secret = _two_factor(client, state)
    key = client.post("/api/v1/cron/unlock", json={"code": totp.code_at(secret, state["step"])}).json()["key"]
    state["refuse"] = "That job is already there."
    r = client.post("/api/v1/cron/edit", json={"key": key, "action": "add", "host": "brad@nas", "schedule": "@daily", "command": "x"})
    assert (r.status_code, r.json()["detail"]) == (422, "That job is already there.")
    state["old"] = True
    r = client.post("/api/v1/cron/preview", json={"schedule": "@daily"})
    assert r.status_code == 409 and "Update SirisAI" in r.json()["detail"]
    reset_hub({})
    assert client.get("/api/v1/cron").json()["available"] is False


def test_a_server_is_added_and_removed_with_a_code_and_sirisais_pin(world, tmp_path):
    """NEXT_VERSION: from SirisOS, instead of going to SirisAI for it."""
    client, state = world
    body = {"key": "wrong", "target": "brad@pi-1.test"}
    assert client.post("/api/v1/cron/hosts", json=body).status_code == 403 and not state["sent"]
    body["key"] = cron_api._new_key("testclient")
    r = client.post("/api/v1/cron/hosts", json=body)
    assert r.status_code == 403 and r.json()["detail"].startswith("pin: ")
    assert client.post("/api/v1/cron/hosts", json={**body, "pin": "4321"}).status_code == 200
    assert state["sent"][-1] == ("POST", "/siris/cron_jobs/hosts", {"target": "brad@pi-1.test", "pin": "4321"})
    assert client.post("/api/v1/cron/hosts/remove", json={**body, "pin": "4321"}).status_code == 200
    assert state["sent"][-1][:2] == ("DELETE", "/siris/cron_jobs/hosts/brad@pi-1.test")
    assert "4321" not in "".join(p.read_text() for p in tmp_path.rglob("*") if p.is_file())
    for bad in ("nas", "brad@nas; reboot", "brad@a/../b"):
        assert client.post("/api/v1/cron/hosts", json={**body, "target": bad}).status_code == 422
