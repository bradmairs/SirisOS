"""NEXT_VERSION: restart, shut down or wake a server, through SirisAI, behind a fresh 2FA code."""

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.cron import api as cron_api
from app.entrypoint import app
from app.hub import service as hub_service
from app.hub.service import reset_hub
from tests.test_hub import AUTH, ENV

URL = "/api/v1/server-power"


@pytest.fixture
def world(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_TERMINAL_STATE_PATH", str(tmp_path / "terminal.json"))
    state = {"servers": [{"name": "pi", "host": "192.0.2.1", "mac": "aa:bb:cc:dd:ee:ff"}, {"name": "nas", "host": "192.0.2.2", "mac": "aa:bb:cc:dd:ee:00", "failures": 3},
                         {"name": "old", "host": "192.0.2.3", "failures": 1}], "sent": [], "result": {"results": [{"server": "pi", "status": "started"}]}}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/siris/servers":
            return httpx.Response(200, json=state["servers"]) if state["servers"] else httpx.Response(404, json={"detail": "No servers configured"})
        if request.url.path.startswith("/siris/tools/"):
            state["sent"].append((request.url.path.split("/")[3], json.loads(request.content)))
            return httpx.Response(200, json={"tool_call": {"name": "x", "arguments": {}, "result": state["result"]}})
        return httpx.Response(404)

    monkeypatch.setattr(hub_service, "transport", httpx.MockTransport(handler))
    reset_hub(ENV)
    cron_api.reset()
    yield TestClient(app, headers=AUTH), state
    cron_api.reset()


def test_each_server_offers_what_can_be_done_to_it(world):
    client, state = world
    body = client.get(URL).json()
    assert body["set_up"] and {s["name"]: s["actions"] for s in body["servers"]} == {"pi": ["reboot", "shutdown"], "nas": ["wake"], "old": []}
    state["servers"] = []
    body = client.get(URL).json()
    assert body["available"] and not body["set_up"]


def test_nothing_happens_without_a_code_and_only_to_one_known_server(world):
    client, state = world
    assert client.post(URL, json={"key": "no", "server": "pi", "action": "reboot"}).status_code == 403
    key = cron_api._new_key("testclient")
    for server, code in (("all", 404), ("pi,nas", 422), ("router", 404)):
        assert client.post(URL, json={"key": key, "server": server, "action": "shutdown"}).status_code == code
    assert not state["sent"]
    r = client.post(URL, json={"key": key, "server": "pi", "action": "reboot"})
    assert r.status_code == 200 and "restarting" in r.json()["message"]
    assert state["sent"] == [("ssh_power", {"arguments": {"action": "reboot", "servers": "pi"}, "confirmed": True})]
    client.post(URL, json={"key": key, "server": "nas", "action": "wake"})
    assert state["sent"][-1][0] == "ssh_wake"


def test_a_server_that_refuses_says_why(world):
    client, state = world
    state["result"] = {"results": [{"server": "pi", "status": "failed", "detail": "brad needs passwordless sudo for this"}]}
    r = client.post(URL, json={"key": cron_api._new_key("testclient"), "server": "pi", "action": "reboot"})
    assert r.status_code == 409 and "sudo" in r.json()["detail"]
