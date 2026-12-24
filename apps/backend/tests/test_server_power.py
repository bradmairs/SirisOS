"""12.83.0: restart, shut down or wake a server, through SirisAI, behind a fresh 2FA code."""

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
        if request.url.path == "/siris/servers/pi/controls":
            return httpx.Response(200, json={"server": "pi", "services": [{"unit": "nginx.service", "name": "nginx", "failed": True, "description": "Web"}], "pending": None})
        if request.url.path.startswith("/siris/tools/"):
            state["sent"].append((request.url.path.split("/")[3], json.loads(request.content)))
            if state.get("refuse"):
                return httpx.Response(state["refuse"][0], json={"detail": state["refuse"][1]})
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
    assert body["set_up"] and {s["name"]: s["actions"] for s in body["servers"]} == {"pi": ["reboot", "shutdown", "updates", "service"], "nas": ["wake"], "old": []}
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


def test_later_updates_a_service_and_cancel(world):
    client, state = world
    key = cron_api._new_key("testclient")
    act = lambda **body: client.post(URL, json={"key": key, "server": "pi", **body})  # noqa: E731
    assert "in 15 minutes" in act(action="reboot", delay_minutes=15).json()["message"]
    assert state["sent"][-1][1]["arguments"] == {"action": "reboot", "servers": "pi", "delay_minutes": 15}
    act(action="cancel")
    assert state["sent"][-1][1]["arguments"] == {"action": "cancel", "servers": "pi"}
    state["result"] = {"server": "pi", "status": "nothing to install"}
    assert "up to date" in act(action="updates").json()["message"] and state["sent"][-1][0] == "ssh_install_updates"
    state["result"] = {"server": "pi", "status": "installing", "updates": 1}
    assert "1 update." in act(action="updates").json()["message"]
    state["result"] = {"server": "pi", "status": "restarted"}
    assert act(action="service", service="nginx.service").json()["message"] == "Restarted nginx on pi."
    assert state["sent"][-1] == ("ssh_restart_service", {"arguments": {"server": "pi", "service": "nginx.service"}, "confirmed": True})
    count = len(state["sent"])
    for bad in ({"action": "service"}, {"action": "service", "service": "x; rm"}, {"action": "reboot", "delay_minutes": 999}):
        assert act(**bad).status_code == 422
    assert len(state["sent"]) == count
    state["result"] = {"server": "pi", "status": "failed", "detail": "Unit not found"}
    r = act(action="service", service="nope.service")
    assert r.status_code == 409 and r.json()["detail"] == "Unit not found"
    state["refuse"] = (404, "Unknown tool: ssh_restart_service")
    assert "too old" in act(action="service", service="nginx.service").json()["detail"]


def test_the_controls_and_a_server_that_has_none(world):
    client, _ = world
    assert client.get(f"{URL}/pi/controls").json()["services"][0]["name"] == "nginx"
    assert client.get(f"{URL}/nas/controls").json() == {"available": False, "services": [], "pending": None}


def test_the_pin_and_password_are_asked_for_passed_on_and_kept_nowhere(world, tmp_path, caplog):
    client, state = world
    caplog.set_level("DEBUG")
    body = {"key": cron_api._new_key("testclient"), "server": "pi", "action": "reboot"}
    for said in ("pin_required: approving this needs your PIN", "sudo_required: pi needs me's password to restart it.\nTo not be asked, add x"):
        state["refuse"] = (403, said)
        r = client.post(URL, json=body)
        assert r.status_code == 403 and r.json()["detail"] == said
    state["refuse"] = None
    r = client.post(URL, json={**body, "pin": "2468", "sudo_password": "hunter-two"})
    assert r.status_code == 200 and "hunter-two" not in r.text
    assert state["sent"][-1][1]["pin"] == "2468" and state["sent"][-1][1]["sudo_password"] == "hunter-two"
    assert "hunter-two" not in caplog.text
    assert all("hunter-two" not in p.read_text(errors="replace") for p in tmp_path.rglob("*") if p.is_file())


def test_chat_cards_and_cron_ask_too(world, monkeypatch):
    client, state = world
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method != "POST":
            return httpx.Response(404)
        body = json.loads(request.content or b"{}")
        seen.append((request.url.path, body))
        if "sudo_password" not in body:
            return httpx.Response(403, json={"detail": "sudo_required: pi needs me's password."})
        return httpx.Response(200, json={"item": {"id": 7, "key": "k", "kind": "alert", "title": "t", "status": "done", "actions": []}, "result": None})

    monkeypatch.setattr(hub_service, "transport", httpx.MockTransport(handler))
    reset_hub(ENV)
    chat = {"conversation_id": "c", "tool_name": "ssh_run", "arguments": {"server": "pi"}}
    cron = {"key": cron_api._new_key("testclient"), "action": "disable", "host": "me@pi", "line": "0 3 * * * root x", "file": "/etc/cron.d/x"}
    for url, body in (("/api/v1/assistant/chat/confirm/stream", chat), ("/api/v1/cron/edit", cron)):
        r = client.post(url, json=body)
        assert r.status_code == 403 and "sudo_required" in r.json()["detail"], url
        assert client.post(url, json={**body, "sudo_password": "pw"}).status_code == 200
        assert seen[-1][1]["sudo_password"] == "pw" and "key" not in seen[-1][1]
    r = client.post("/api/v1/attention/ai:7/act", json={"action": "restart"})
    assert r.status_code == 403 and "sudo_required" in r.json()["detail"]
    client.post("/api/v1/attention/ai:7/act", json={"action": "restart", "pin": "1", "sudo_password": "pw"})
    assert seen[-1][1] == {"action": "restart", "pin": "1", "sudo_password": "pw"}
