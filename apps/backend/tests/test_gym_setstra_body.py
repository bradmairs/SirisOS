"""12.77.0: My SETSTRA's Body tab is the same in SirisOS: left and right, body goals, and centimetres or inches."""

from __future__ import annotations

from fastapi.testclient import TestClient
import pytest

from app.entrypoint import app
from app.gym import coach, store
from app.health import week
from tests.test_hub import AUTH

SYNC = "/api/v1/gym/setstra/sync"
SIDES = {"left_arm": 37.5, "right_arm": 38, "left_thigh": 58, "right_thigh": 58.5, "left_calf": 38, "right_calf": 38.2}


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_GYM_PATH", str(tmp_path / "gym.json"))
    return TestClient(app)


def sync(client, **body) -> dict:
    return client.post(SYNC, headers=AUTH, json=body).json()


def exported(client) -> dict:
    return client.get("/api/v1/gym/export.json", headers=AUTH).json()


def test_left_and_right_are_kept_and_an_older_app_doesnt_lose_them(client):
    assert sync(client, measurements=[{"id": "a", "date": "2026-12-20", "waist": 84, "weight": 82, **SIDES}])["skipped"] == []
    m = exported(client)["measurements"][0]
    assert {k: m[k] for k in SIDES} == SIDES and m["arm"] is None
    sync(client, measurements=[{"id": "a", "date": "2026-12-20", "waist": 83}])  # an app that doesn't know them
    m = exported(client)["measurements"][0]
    assert {k: m[k] for k in SIDES} == SIDES and (m["waist"], m["weight"]) == (83, 82)
    sync(client, measurements=[{"id": "a", "date": "2026-12-20", "waist": 83, "left_arm": None}])  # cleared in the app
    m = exported(client)["measurements"][0]
    assert m["left_arm"] is None and m["right_arm"] == 38


def test_body_goals_are_kept_changed_and_taken_away(client):
    goal = {"target": 80, "set": "2026-12-01"}
    assert sync(client, body_goals={"waist": goal, "left_arm": {"target": 40, "set": "2026-12-20"}})["measurements"] == 2
    assert exported(client)["body_goals"]["waist"] == goal
    assert list(client.get("/api/v1/gym/body", headers=AUTH).json()["goals"]) == ["waist", "left_arm"]
    assert sync(client, body_goals={"waist": goal})["measurements"] == 0  # the same again changes nothing
    sync(client, body_goals={"waist": None})
    assert list(exported(client)["body_goals"]) == ["left_arm"]
    r = sync(client, body_goals={"nose": goal, "hips": {"target": -1, "set": "x"}, "chest": goal})
    assert r["skipped"] == ["bodygoal nose", "bodygoal hips"] and "chest" in exported(client)["body_goals"]


def test_a_sync_that_doesnt_mention_goals_keeps_them(client):
    sync(client, body_goals={"waist": {"target": 80, "set": "2026-12-01"}})
    sync(client, measurements=[{"id": "a", "date": "2026-12-20", "waist": 84}])
    assert store.load().body_goals["waist"].target == 80


def test_measurements_in_inches_is_kept(client):
    sync(client, app={"unit": "kg", "length": "in"})
    assert exported(client)["app_settings"]["length"] == "in"
    out = client.put("/api/v1/gym/setstra/app", headers=AUTH, json={"length": "cm"}).json()
    assert out["settings"]["length"] == "cm"
    assert client.put("/api/v1/gym/setstra/app", headers=AUTH, json={"length": "feet"}).status_code == 422


MORE = {"shoulders": 124, "forearm": 32, "left_forearm": 31.5, "right_forearm": 32}


def test_shoulders_and_forearms_are_kept_and_an_older_app_doesnt_lose_them(client):
    assert sync(client, measurements=[{"id": "a", "date": "2026-12-20", "waist": 84, **MORE}])["skipped"] == []
    assert {k: exported(client)["measurements"][0][k] for k in MORE} == MORE
    sync(client, measurements=[{"id": "a", "date": "2026-12-20", "waist": 83, **SIDES}])  # an app that doesn't know them
    m = exported(client)["measurements"][0]
    assert {k: m[k] for k in MORE} == MORE and m["waist"] == 83
    sync(client, measurements=[{"id": "a", "date": "2026-12-20", "waist": 83, "shoulders": None}])  # cleared in the app
    m = exported(client)["measurements"][0]
    assert m["shoulders"] is None and m["forearm"] == 32
    assert sync(client, body_goals={"shoulders": {"target": 126, "set": "2026-12-20"}})["skipped"] == []


def test_one_figure_for_both_is_shown_in_left_and_right_and_kept_as_it_was(client):
    sync(client, measurements=[{"id": "a", "date": "2026-12-20", "arm": 36, "left_arm": 37.5, "thigh": 60, "forearm": 32, "calf": 42,
                                "left_calf": 41, "right_calf": 41.5}])
    kept = exported(client)["measurements"][0]
    assert (kept["arm"], kept["right_arm"], kept["thigh"], kept["left_thigh"]) == (36, None, 60, None)  # so the app and SirisOS still agree
    day = store.load().measurements[0].by_side()
    assert (day.arm, day.left_arm, day.right_arm) == (None, 37.5, 36)  # a side measured itself keeps its number
    assert (day.forearm, day.left_forearm, day.right_forearm, day.left_thigh, day.right_thigh) == (None, 32, 32, 60, 60)
    assert (day.calf, day.left_calf, day.right_calf) == (42, 41, 41.5)
    assert week.body_series(store.load(), [])["right_arm"] == [("2026-12-20", 36.0)]
    parts = coach.body_for_sirisai(store.load())["parts"]
    assert "thigh" not in parts and parts["right_thigh"] == [{"date": "2026-12-20", "value": 60}]
