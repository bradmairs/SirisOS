"""NEXT_VERSION: each server shutting itself down in a power cut, set up and practised through SirisAI."""

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.cron import api as cron_api
from app.entrypoint import app
from app.hub import service as hub_service
from app.hub.service import reset_hub
from app.terminal import store
from app.ups import service
from tests.test_hub import AUTH, ENV

URL = "/api/v1/ups/shutdown"


@pytest.fixture
def world(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_TERMINAL_STATE_PATH", str(tmp_path / "terminal.json"))
    monkeypatch.setenv("SIRISOS_UPS_PATH", str(tmp_path / "ups.json"))
    state = {"sent": [], "answer": httpx.Response(200, json={"servers": []}), "servers": [
        {"name": "nas", "host": "192.0.2.9", "set_up": False}, {"name": "pi", "host": "192.0.2.1", "set_up": True, "practised_at": "2026-12-25T01:00:00+00:00", "practice": "worked"},
        {"name": "gpu", "host": "192.0.2.2", "set_up": False}]}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/siris/servers/power-cut":
            return httpx.Response(200, json={"servers": state["servers"]}) if state["servers"] else httpx.Response(404)
        if request.url.path.endswith("/power-cut"):
            state["sent"].append((request.url.path, json.loads(request.content)))
            return state["answer"]
        return httpx.Response(404)

    async def look(host, name=None):
        return {"name": "ups", "values": {"ups.status": "OL"}, "clients": ["127.0.0.1", "192.0.2.1"]}

    monkeypatch.setattr(service, "look", look)
    monkeypatch.setattr(hub_service, "transport", httpx.MockTransport(handler))
    reset_hub(ENV)
    cron_api.reset()
    service.reset()
    client = TestClient(app, headers=AUTH)
    assert client.put("/api/v1/ups", json={"host": "192.0.2.9"}).status_code == 200
    yield client, state
    service.reset()
    cron_api.reset()


def body(action="setup", **more):
    return {"key": cron_api._new_key("testclient"), "server": "gpu", "action": action, "password": "s3cret", **more}


def test_which_ones_would_shut_down(world):
    client, state = world
    rows = {s["name"]: s for s in client.get(URL).json()["servers"]}
    assert rows["nas"]["has_ups"] and rows["pi"]["listening"] and rows["pi"]["practice"] == "worked"
    assert not rows["gpu"]["listening"] and not rows["gpu"]["set_up"]
    state["servers"] = None  # an older SirisAI
    assert client.get(URL).json()["available"] is False


def test_it_needs_a_code_and_a_server_sirisai_knows(world):
    client, state = world
    assert client.post(URL, json={**body(), "key": "no"}).status_code == 403
    assert client.post(URL, json=body(server="router")).status_code == 404
    assert state["sent"] == []


def test_setting_one_up_passes_the_password_on_and_keeps_it_nowhere(world, tmp_path):
    client, state = world
    r = client.post(URL, json=body(sudo_password="hunter2", pin="2468"))
    assert r.status_code == 200 and "gpu will shut itself down" in r.json()["message"]
    path, sent = state["sent"][0]
    assert path == "/siris/servers/gpu/power-cut"
    assert sent == {"action": "setup", "ups": "ups", "ups_host": "192.0.2.9", "user": "monuser", "password": "s3cret", "pin": "2468", "sudo_password": "hunter2"}
    kept = "".join(p.read_text(errors="ignore") for p in tmp_path.rglob("*") if p.is_file()) + r.text
    assert "s3cret" not in kept and "hunter2" not in kept and "power-cut-setup" in kept
    assert "Nothing was turned off" in client.post(URL, json=body("practice")).json()["message"]


@pytest.mark.parametrize("answer, status", [(httpx.Response(403, json={"detail": "sudo_required: gpu needs brad's password"}), 403),
                                            (httpx.Response(409, json={"detail": "This machine can't reach the UPS."}), 409)])
def test_sirisais_words_come_through(world, answer, status):
    client, state = world
    state["answer"] = answer
    r = client.post(URL, json=body())
    assert r.status_code == status and r.json()["detail"] == json.loads(answer.content)["detail"]


def test_the_others_must_be_able_to_find_it(world):
    client, state = world
    doc = service.load()
    service.save({**doc, "host": "127.0.0.1"})
    r = client.post(URL, json=body())
    assert r.status_code == 422 and "network address" in r.json()["detail"] and state["sent"] == []
