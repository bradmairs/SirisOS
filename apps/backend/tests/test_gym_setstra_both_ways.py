"""12.43: SETSTRA and SirisOS keep everything in step both ways, not only workouts: merges of your exercises, your
exercises, routines, measurements, niggles, cues and loading."""

from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.entrypoint import app
from app.gym import store
from app.tasks import service as tasks
from tests.test_hub import AUTH
from tests.test_gym_setstra import workout

TODAY = date(2026, 12, 16)
SYNC = "/api/v1/gym/setstra/sync"
MINE = {"id": "my-press", "name": "My Press", "primary": "shoulders", "secondary": [], "equipment": "dumbbell", "kind": "weight"}
OTHER = {"id": "my-press-2", "name": "My press", "primary": "shoulders", "secondary": [], "equipment": "dumbbell", "kind": "weight"}


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_GYM_PATH", str(tmp_path / "gym.json"))
    monkeypatch.setattr(tasks, "today", lambda: TODAY)
    return TestClient(app)


def routine(rid: str, exercise: str = "bench-press", active: bool = True, name: str = "Push") -> dict:
    return {"id": rid, "name": name, "note": "", "active": active, "block_weeks": 6,
            "days": [{"name": "A", "weekdays": [0], "exercises": [{"exercise": exercise, "sets": 3, "reps": "6-8", "rest_s": 120, "progression": "double"}]}]}


def test_a_merge_made_in_setstra_is_made_here_once_and_can_be_undone(client):
    client.post(SYNC, headers=AUTH, json={"exercises": [MINE, OTHER], "sessions": [workout("w1", "2026-12-10", exercise="my-press-2"),
                                                                                   workout("w2", "2026-12-11", exercise="my-press")]})
    client.post(SYNC, headers=AUTH, json={"routines": [routine("r1", "my-press-2")]})
    r = client.post(SYNC, headers=AUTH, json={"merges": [{"id": "m-1", "source": "my-press-2", "into": "my-press"}]}).json()
    assert r["merged"] == ["m-1"]
    doc = store.load()
    assert [e.id for e in doc.exercises] == ["my-press"]
    assert {s.id: s.entries[0].exercise for s in doc.sessions} == {"w1": "my-press", "w2": "my-press"}
    assert doc.routines[0].days[0].exercises[0].exercise == "my-press"
    assert [m.id for m in doc.merges] == ["m-1"]  # undoable here, and SETSTRA sees its own id in the export
    again = client.post(SYNC, headers=AUTH, json={"merges": [{"id": "m-1", "source": "my-press-2", "into": "my-press"}]}).json()
    assert again["merged"] == []
    assert client.get("/api/v1/gym/export.json", headers=AUTH).json()["merges"][0]["id"] == "m-1"


def test_a_workout_still_using_an_exercise_merged_here_moves_onto_the_one_kept(client):
    client.post(SYNC, headers=AUTH, json={"exercises": [MINE, OTHER], "sessions": [workout("w1", "2026-12-10", exercise="my-press-2")]})
    assert client.post("/api/v1/gym/merge", headers=AUTH, json={"source": "my-press-2", "into": "my-press"}).status_code == 200
    # SETSTRA changed the workout before it heard of the merge, and sends the old exercise with it.
    w = workout("w1", "2026-12-10", exercise="my-press-2", weight=90)
    w["entries"].append({"exercise": "my-press", "sets": [{"weight": 50, "reps": 5, "done": True}]})
    out = client.post(SYNC, headers=AUTH, json={"exercises": [OTHER], "sessions": [w]}).json()
    assert out["updated"] == ["w1"]
    doc = store.load()
    assert [e.id for e in doc.exercises] == ["my-press"]  # not brought back
    entries = doc.sessions[0].entries
    assert [e.exercise for e in entries] == ["my-press"] and [x.weight for x in entries[0].sets] == [50, 20, 90]


def test_exercises_changed_in_setstra_are_changed_here_and_ones_taken_away_go_when_unused(client):
    client.post(SYNC, headers=AUTH, json={"exercises": [MINE, OTHER], "sessions": [workout("w1", "2026-12-10", exercise="my-press")]})
    fixed = {**MINE, "name": "Seated DB Press", "equipment": "dumbbell", "primary": "shoulders", "secondary": ["triceps"]}
    out = client.post(SYNC, headers=AUTH, json={"exercises": [fixed], "exercises_deleted": ["my-press-2", "my-press"]}).json()
    assert out["exercises"] == 1 and out["exercises_removed"] == ["my-press-2"]
    doc = store.load()
    assert [(e.id, e.name, e.secondary) for e in doc.exercises] == [("my-press", "Seated DB Press", ["triceps"])]  # used: kept
    assert doc.setstra["exercises_removed"][0]["id"] == "my-press-2"  # kept aside, as workouts are


def test_routines_both_ways_one_on_at_a_time_and_deletes_kept_aside(client):
    out = client.post(SYNC, headers=AUTH, json={"routines": [routine("r1"), routine("r2", active=False, name="Pull")]}).json()
    assert out["routines"] == 2
    out = client.post(SYNC, headers=AUTH, json={"routines": [routine("r2", active=True, name="Pull day")]}).json()
    doc = store.load()
    assert [(r.id, r.name, r.active) for r in doc.routines] == [("r1", "Push", False), ("r2", "Pull day", True)]
    bad = routine("r3")
    bad["days"][0]["exercises"][0]["exercise"] = "no-such-thing"
    out = client.post(SYNC, headers=AUTH, json={"routines": [bad], "routines_deleted": ["r1"]}).json()
    assert out["routines_deleted"] == ["r1"] and out["skipped"] and "r3" in out["skipped"][0]
    doc = store.load()
    assert [r.id for r in doc.routines] == ["r2"] and doc.setstra["routines_removed"][0]["id"] == "r1"
    many = client.post(SYNC, headers=AUTH, json={"routines": [routine(f"x{i}", active=False) for i in range(5)]}).json()
    assert many["routines"] == 5
    held = client.post(SYNC, headers=AUTH, json={"routines_deleted": [f"x{i}" for i in range(5)]}).json()
    assert held["routines_deleted"] == [] and len(store.load().routines) == 6


def test_measurements_niggles_cues_and_loading(client):
    out = client.post(SYNC, headers=AUTH, json={
        "measurements": [{"id": "b1", "date": "2026-12-01", "waist": 84.5}, {"id": "b2", "date": "2026-12-10", "waist": 84}, {"id": "bad", "date": "soon"}],
        "niggles": [{"id": "n1", "area": "knee", "note": "", "started": "2026-12-01", "healed": False}],
        "cues": {"bench-press": "Shoulders back"}, "loading": {"pull-up": {"assisted": True, "per_side": None}}}).json()
    assert out["measurements"] == 2 and out["niggles"] == 1 and out["cues"] == 2 and out["skipped"] == ["measurement bad"]
    out = client.post(SYNC, headers=AUTH, json={"measurements": [{"id": "b1", "date": "2026-12-01", "waist": 83}], "measurements_deleted": ["b2"],
                                                "niggles": [{"id": "n1", "area": "knee", "note": "", "started": "2026-12-01", "healed": True}],
                                                "cues": {"bench-press": ""}}).json()
    doc = store.load()
    assert [(m.id, m.waist) for m in doc.measurements] == [("b1", 83)]
    assert doc.niggles[0].healed == "2026-12-16" and "bench-press" not in doc.cues and doc.loading == {"pull-up": {"assisted": True}}
    # Sent again unchanged: counted as nothing, the healed day kept.
    again = client.post(SYNC, headers=AUTH, json={"niggles": [{"id": "n1", "area": "knee", "note": "", "started": "2026-12-01", "healed": True}]}).json()
    assert again["niggles"] == 0
    client.post(SYNC, headers=AUTH, json={"niggles_deleted": ["n1"]})
    assert store.load().niggles == []


def test_a_routine_can_use_an_exercise_new_in_the_same_sync(client):
    out = client.post(SYNC, headers=AUTH, json={"exercises": [MINE], "routines": [routine("r1", "my-press")]}).json()
    assert out["routines"] == 1 and not out["skipped"]
    assert store.load().routines[0].days[0].exercises[0].exercise == "my-press"
