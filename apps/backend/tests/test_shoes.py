"""12.88.0: each pair of shoes adds up its runs and walks, and says when it's worn out."""

from __future__ import annotations

import asyncio
from datetime import date, datetime

import httpx
import pytest
from fastapi.testclient import TestClient

from app.brief.service import zone
from app.entrypoint import app
from app.fitness import shoes
from app.hub import service as hub_service
from app.hub.service import get_hub, reset_hub
from app.push import store as push_store
from app.services import json_store
from app.tasks import service as tasks
from tests.test_hub import AUTH, ENV

S = "/api/v1/shoes"


def w(day: str, name: str, km: float | None, at: str = "07:00") -> dict:
    return {"date": day, "name": name, "start": f"{day} {at}:00", "km": km, "minutes": 30}


@pytest.fixture
def world(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_SHOES_PATH", str(tmp_path / "shoes.json"))
    monkeypatch.setattr(tasks, "today", lambda: date(2026, 12, 25))
    monkeypatch.setattr(push_store, "sent", lambda: set())
    state = {"workouts": [w("2026-12-20", "Outdoor Run", 10.0), w("2026-12-18", "Outdoor Walk", 4.0), w("2026-12-17", "Hiking", 12.5),
                          w("2026-12-16", "Traditional Strength Training", None), w("2026-12-01", "Outdoor Run", 5.0)], "asked": []}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/siris/hub/v1/health/workouts":
            state["asked"].append(int(request.url.params["days"]))
            return httpx.Response(200, json={"guest_mode": False, "workouts": state["workouts"]}) if state["workouts"] is not None else httpx.Response(503)
        return httpx.Response(404)

    monkeypatch.setattr(hub_service, "transport", httpx.MockTransport(handler))
    reset_hub(ENV)
    shoes.forget_sync()
    yield TestClient(app, headers=AUTH), state
    shoes.forget_sync()


def pair(body: dict, name: str) -> dict:
    return next(s for s in body["shoes"] if s["name"] == name)


def test_nothing_is_asked_for_until_theres_a_pair(world):
    client, state = world
    assert client.get(S).json()["shoes"] == [] and state["asked"] == []


def test_each_pair_gets_its_own_kind_from_the_day_it_was_new(world):
    client, state = world
    client.post(S, json={"name": "Pegasus", "worn_for": ["run"], "since": "2026-12-10", "start_km": 100})
    got = client.post(S, json={"name": "Boots", "worn_for": ["walk", "hike"], "since": "2026-12-01"}).json()
    assert (pair(got, "Pegasus")["km"], pair(got, "Pegasus")["limit_km"], pair(got, "Pegasus")["last_on"]) == (110.0, 700, "2026-12-20")
    assert (pair(got, "Boots")["km"], pair(got, "Boots")["limit_km"], pair(got, "Boots")["workouts"]) == (16.5, 1000, 2)
    # A run before the pair was new is nobody's, until they say they've had them longer.
    got = client.patch(f"{S}/{pair(got, 'Pegasus')['id']}", json={"since": "2026-11-01"}).json()
    assert pair(got, "Pegasus")["km"] == 115.0


def test_a_new_pair_takes_over_and_the_old_one_keeps_its_distance(world):
    client, state = world
    old = client.post(S, json={"name": "Old", "worn_for": ["run"], "since": "2026-11-01"}).json()["added"]
    got = client.post(S, json={"name": "New", "worn_for": ["run"]}).json()
    assert pair(got, "Old")["worn_for"] == [] and pair(got, "Old")["km"] == 15.0 and pair(got, "New")["km"] == 0
    state["workouts"] = [w("2026-12-25", "Outdoor Run", 6.0), w("2026-12-20", "Outdoor Run", 10.4)]  # one new, one corrected
    shoes.forget_sync()
    got = client.get(S).json()
    assert pair(got, "New")["km"] == 6.0 and pair(got, "Old")["km"] == 15.4  # and what's no longer listed still counts
    key = got["recent"][0]["key"]
    got = client.put(f"{S}/worn", json={"key": key, "shoe": old}).json()
    assert pair(got, "Old")["km"] == 21.4 and pair(got, "New")["km"] == 0
    got = client.put(f"{S}/worn", json={"key": key, "shoe": None}).json()
    shoes.forget_sync()
    assert pair(client.get(S).json(), "New")["km"] == 0  # neither, and it stays neither
    assert client.put(f"{S}/worn", json={"key": "no", "shoe": old}).status_code == 404
    assert client.put(f"{S}/worn", json={"key": key, "shoe": "no"}).status_code == 404


def test_sirisai_away_loses_nothing_and_is_asked_again(world):
    client, state = world
    client.post(S, json={"name": "Pegasus", "worn_for": ["run"], "since": "2026-11-01"})
    state["workouts"] = None
    shoes.forget_sync()
    assert client.get(S).json()["shoes"][0]["km"] == 15.0
    state["workouts"] = []
    client.get(S)
    client.get(S)
    assert state["asked"] == [400, 60, 60]  # tried again after failing, then not for an hour


def test_worn_out_is_said_once_and_not_for_a_retired_pair(world, monkeypatch):
    client, state = world
    shoe = client.post(S, json={"name": "Pegasus", "worn_for": ["run"], "since": "2026-11-01", "start_km": 590, "limit_km": 700}).json()
    assert shoe["shoes"][0]["state"] == "nearly"
    noon = datetime(2026, 12, 25, 12, tzinfo=zone())
    assert asyncio.run(shoes.push_message(get_hub(), noon)) == []
    client.patch(f"{S}/{shoe['added']}", json={"limit_km": 600})
    (m,) = asyncio.run(shoes.push_message(get_hub(), noon))
    assert m["title"] == "Pegasus: time for a new pair" and "605 km" in m["body"] and m["url"] == "/shoes"
    assert asyncio.run(shoes.push_message(get_hub(), noon.replace(hour=3))) == []
    monkeypatch.setattr(push_store, "sent", lambda: {m["key"]})
    assert asyncio.run(shoes.push_message(get_hub(), noon)) == []
    monkeypatch.setattr(push_store, "sent", lambda: set())
    got = client.patch(f"{S}/{shoe['added']}", json={"retired": True}).json()
    assert got["shoes"][0]["retired_on"] == "2026-12-25" and asyncio.run(shoes.push_message(get_hub(), noon)) == []


def test_a_removed_pair_put_back_has_its_distance(world):
    client, _ = world
    client.post(S, json={"name": "Pegasus", "worn_for": ["run"], "since": "2026-11-01"})
    before = shoes.load()
    assert client.delete(f"{S}/{before.shoes[0].id}").json()["shoes"] == []
    json_store.write(shoes._path(), before.model_dump(), merge=False)  # as My changes puts one back
    assert client.get(S).json()["shoes"][0]["km"] == 15.0


def test_bad_input(world):
    client, _ = world
    assert client.post(S, json={"name": "X", "worn_for": ["run"], "since": "2027-01-01"}).status_code == 422
    assert client.post(S, json={"name": "X", "worn_for": ["swim"]}).status_code == 422
    assert client.patch(f"{S}/no", json={"name": "Y"}).status_code == 404 and client.delete(f"{S}/no").status_code == 404


def test_a_pair_removed_and_added_again_gets_its_workouts_back(world):
    client, _ = world
    first = client.post(S, json={"name": "Peg", "worn_for": ["run"], "since": "2026-11-01"}).json()
    assert pair(first, "Peg")["km"] == 15.0
    gone = client.delete(f"{S}/{first['added']}").json()
    assert {w["shoe"] for w in gone["recent"]} == {None}  # not a pair that isn't there
    again = client.post(S, json={"name": "Pegasus", "worn_for": ["run"], "since": "2026-11-01"}).json()
    assert pair(again, "Pegasus")["km"] == 15.0


def test_putting_the_day_right_lets_go_of_earlier_workouts(world):
    client, _ = world
    body = client.post(S, json={"name": "Peg", "worn_for": ["run", "walk"], "since": "2026-11-01"}).json()
    hike = next(w for w in body["recent"] if w["kind"] == "hike")
    client.put(f"{S}/worn", json={"key": hike["key"], "shoe": body["added"]})
    after = client.patch(f"{S}/{body['added']}", json={"since": "2026-12-19"}).json()
    assert pair(after, "Peg")["km"] == 22.5  # the run since, and the hike you chose yourself; not the older run and walk
