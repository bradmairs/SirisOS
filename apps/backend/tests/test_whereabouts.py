"""12.55: where you are, straight from Home Assistant or through SirisAI, and what stops it in plain words."""

from __future__ import annotations

import asyncio

import httpx
import pytest

from app.hub import sirisai_api
from app.smart import where, whereabouts
from tests.test_apple_contract import AUTH, client  # noqa: F401 - the fixture


def st(eid: str, state: str, **attrs):
    return {"entity_id": eid, "state": state, "attributes": attrs, "last_changed": "2026-12-20T09:00:00+00:00"}


STATES = [st("person.alex", "home", friendly_name="Alex"), st("person.brad", "Snap", friendly_name="Brad"), st("sensor.brads_iphone_activity", "Stationary"),
          st("zone.home", "1", friendly_name="Home"), st("zone.snap", "1", friendly_name="Snap"), st("zone.depot", "0", friendly_name="Depot"), st("light.hall", "on")]


@pytest.fixture
def world(tmp_path, monkeypatch):
    """Home Assistant's answer and SirisAI's, to change in each test."""
    monkeypatch.setenv("SIRISOS_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("SIRISOS_HOME_ASSISTANT_URL", "http://ha.test:8123/")
    monkeypatch.setenv("SIRISOS_HOME_ASSISTANT_TOKEN", "a-token")
    w = {"ha": lambda: httpx.Response(200, json=STATES), "ai": None, "seen": [], "params": []}

    def handle(request: httpx.Request) -> httpx.Response:
        w["seen"].append((str(request.url), request.headers["authorization"]))
        return w["ha"]()

    async def ai(hub, path, params=None, timeout=0):
        if path.endswith("/whereabouts"):
            w["params"].append(params)
            return w["ai"]
        return None

    monkeypatch.setattr(whereabouts, "shared_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(handle)))
    monkeypatch.setattr(sirisai_api, "get", ai)
    whereabouts.reset()
    yield w
    whereabouts.reset()


def read():
    whereabouts.reset()
    return asyncio.run(whereabouts.read(None))


def test_picking_yourself_and_the_gym_makes_home_lead_with_it(client, world):  # noqa: F811
    first = client.get("/api/v1/home/where", headers=AUTH).json()
    assert world["seen"] == [("http://ha.test:8123/api/states", "Bearer a-token")] and "a-token" not in str(first)
    assert first["person"] == "person.alex" and first["place"] == "home" and first["source"] == "home-assistant"
    assert first["people"] == [{"id": "person.alex", "name": "Alex"}, {"id": "person.brad", "name": "Brad"}] and first["zones"] == ["Depot", "Snap"]
    client.put("/api/v1/home/where", headers=AUTH, json={"gym": ["Snap"], "work": ["Depot"], "person": "person.brad"})
    now = client.get("/api/v1/home/where", headers=AUTH).json()
    assert (now["person"], now["zone"], now["place"], now["problem"]) == ("person.brad", "Snap", "gym", None)
    ctx = client.get("/api/v1/home/context", headers=AUTH).json()
    assert ctx["home"] is False  # no presence check in SirisAI: the place answers it
    ctx = ctx["where"]
    assert ctx["place"] == "gym" and ctx["lead"][0] == "here"
    client.put("/api/v1/home/where", headers=AUTH, json={"gym": [], "work": ["Snap"]})  # an older page: keeps the person
    assert where.person() == "person.brad" and client.get("/api/v1/home/where", headers=AUTH).json()["place"] == "work"
    assert client.put("/api/v1/home/where", headers=AUTH, json={"person": "light.hall"}).status_code == 422


def test_driving_and_the_env_lines(world, monkeypatch):
    monkeypatch.setenv("SIRISOS_HOME_ASSISTANT_PERSON", "person.brad")
    world["ha"] = lambda: httpx.Response(200, json=[*STATES, st("sensor.car_mode", "Automotive")])
    assert read()["driving"] is False
    monkeypatch.setenv("SIRISOS_HOME_ASSISTANT_ACTIVITY", "sensor.car_mode")
    assert where.place(read()) == "driving" and read()["person"] == "person.brad"


def test_sirisai_is_used_when_home_assistant_is_not_reached_directly(world, monkeypatch):
    world["ai"] = {"guest_mode": False, "available": True, "person": "person.brad", "zone": "Anytime Fitness", "driving": None, "zones": []}
    world["ha"] = lambda: httpx.Response(401)
    where.choose([], [], "person.brad")
    now = read()
    assert now["source"] == "sirisai" and where.place(now) == "gym" and world["params"][-1] == {"person": "person.brad"}
    monkeypatch.delenv("SIRISOS_HOME_ASSISTANT_TOKEN")
    assert read()["source"] == "sirisai"
    monkeypatch.setenv("SIRISOS_HOME_ASSISTANT_TOKEN", "a-token")
    world["ha"] = lambda: httpx.Response(200, json=STATES)
    world["ai"] = {"guest_mode": True}  # guest mode hides it whichever way it's read
    assert where.place(read()) is None and "Guest mode" in whereabouts.problem(read())


def test_it_says_what_stops_it(world, monkeypatch):
    def why():
        return whereabouts.problem(read())

    world["ha"] = lambda: httpx.Response(401)
    assert "new long-lived access token" in why()
    world["ha"] = lambda: httpx.Response(200, text="<html>not it</html>")
    assert "can't reach Home Assistant" in why()
    world["ha"] = lambda: httpx.Response(200, json=[st("light.hall", "on")])
    assert "no person" in why()
    world["ha"] = lambda: httpx.Response(200, json=[st("person.brad", "unknown")])
    assert "device trackers" in why() and "person.brad" in why()
    monkeypatch.delenv("SIRISOS_HOME_ASSISTANT_URL")
    assert "SirisAI didn't say" in why() and "SIRISOS_HOME_ASSISTANT_URL" in why()
    world["ai"] = {"available": False}
    assert "isn't connected to Home Assistant" in why()


def test_every_setting_in_env_example_reaches_the_server():
    """12.55: the APNs lines were in .env.example but not in docker-compose.yml, so filling them in did nothing."""
    import re
    from pathlib import Path

    root = Path(__file__).resolve().parents[3]
    example = set(re.findall(r"^#? ?([A-Z][A-Z0-9_]+)=", (root / ".env.example").read_text(), re.M))
    assert example - set(re.findall(r"[A-Z][A-Z0-9_]+", (root / "docker-compose.yml").read_text())) == set()
