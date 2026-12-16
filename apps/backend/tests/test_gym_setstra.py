"""12.37: SETSTRA, Brad's own build, logs the workouts and syncs them here; nothing from SirisGym is lost."""

from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.entrypoint import app
from app.gym import store
from app.tasks import service as tasks
from tests.test_hub import AUTH

TODAY = date(2026, 12, 16)
SYNC = "/api/v1/gym/setstra/sync"


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_GYM_PATH", str(tmp_path / "gym.json"))
    monkeypatch.setattr(tasks, "today", lambda: TODAY)
    return TestClient(app)


def workout(sid: str, day: str, exercise: str = "bench-press", weight: float = 80, note: str = "", feel: int | None = None) -> dict:
    """A finished workout as SETSTRA sends it: SirisGym's shape, with SETSTRA's own extras (ignored here)."""
    return {"id": sid, "title": "Push", "started_at": f"{day}T07:00:00+11:00", "ended_at": f"{day}T08:00:00+11:00",
            "routine_id": None, "day": None, "note": note, "feel": feel,
            "entries": [{"exercise": exercise, "note": "", "next": {"weight": 82.5, "reps": 8, "typed": False},
                         "sets": [{"weight": 20, "reps": 10, "type": "warmup", "done": True},
                                  {"weight": weight, "reps": 8, "type": "normal", "done": True, "rpe": 8, "at": f"{day}T07:10:00+11:00"}]}]}


def test_a_sirisgym_history_is_kept_and_setstra_workouts_join_it(client):
    old = client.post("/api/v1/gym/sessions", headers=AUTH, json=workout("old-1", "2026-11-02")).json()
    assert old["summary"]
    r = client.post(SYNC, headers=AUTH, json={"app_version": "0.66.2", "sessions": [workout("new-1", "2026-12-15", weight=85)]})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["created"] == ["new-1"] and body["total_sessions"] == 2
    ids = [s.id for s in store.load().sessions]
    assert ids == ["old-1", "new-1"]  # in order, the SirisGym one kept
    over = client.get("/api/v1/gym", headers=AUTH).json()
    assert over["total_sessions"] == 2 and over["setstra"]["app_version"] == "0.66.2" and over["setstra"]["last_sync"]
    # The export SETSTRA brings everything in from still has it all.
    export = client.get("/api/v1/gym/export.json", headers=AUTH).json()
    assert {s["id"] for s in export["sessions"]} == {"old-1", "new-1"}


def test_sending_a_workout_again_replaces_it_and_keeps_sirisais_marks(client):
    client.post(SYNC, headers=AUTH, json={"sessions": [workout("w1", "2026-12-15", feel=4)]})
    doc = store.load()
    doc.sessions[0].effort = {"bench-press": {"effort": 7.0, "peak": 150.0}}
    doc.sessions[0].ai_pending = False
    store.save(doc)
    same = client.post(SYNC, headers=AUTH, json={"sessions": [workout("w1", "2026-12-15", feel=4)]}).json()
    assert same["unchanged"] == ["w1"] and not same["created"] and not same["updated"]
    assert store.load().sessions[0].ai_pending is False  # not sent to SirisAI again for nothing
    changed = client.post(SYNC, headers=AUTH, json={"sessions": [workout("w1", "2026-12-15", weight=90)]}).json()
    assert changed["updated"] == ["w1"]
    s = store.load().sessions
    assert len(s) == 1 and s[0].entries[0].sets[1].weight == 90
    assert s[0].effort["bench-press"]["effort"] == 7.0 and s[0].feel == 4  # SirisAI's verdict and how it felt stay


def test_your_exercises_come_with_their_names(client):
    mine = {"id": "my-landmine", "name": "Landmine Press", "primary": "shoulders", "secondary": ["chest", "elbows"], "equipment": "barbell"}
    r = client.post(SYNC, headers=AUTH, json={"exercises": [mine, {"id": "bench-press", "name": "Not mine"}],
                                             "sessions": [workout("w1", "2026-12-15", exercise="my-landmine")]}).json()
    assert r["exercises"] == 1
    ex = {e.id: e for e in store.load().exercises}
    assert ex["my-landmine"].name == "Landmine Press" and ex["my-landmine"].secondary == ["chest"]  # an unknown muscle dropped
    assert "bench-press" not in ex  # a built-in is never made one of yours
    renamed = client.post(SYNC, headers=AUTH, json={"exercises": [{**mine, "name": "Landmine Shoulder Press"}]}).json()
    assert renamed["exercises"] == 1 and store.load().exercises[0].name == "Landmine Shoulder Press"


def test_a_deleted_workout_is_moved_aside_never_lost_and_never_many_at_once(client):
    client.post(SYNC, headers=AUTH, json={"sessions": [workout(f"w{i}", f"2026-12-0{i}") for i in range(1, 8)]})
    r = client.post(SYNC, headers=AUTH, json={"deleted": ["w1", "nope"]}).json()
    assert r["deleted"] == ["w1"]
    doc = store.load()
    assert [s.id for s in doc.removed] == ["w1"] and "w1" not in {s.id for s in doc.sessions}
    many = client.post(SYNC, headers=AUTH, json={"deleted": ["w2", "w3", "w4", "w5", "w6", "w7"]})
    assert many.status_code == 422 and len(store.load().sessions) == 6  # nothing changed


def test_a_workout_in_the_future_is_refused(client):
    r = client.post(SYNC, headers=AUTH, json={"sessions": [workout("w1", "2099-01-01")]})
    assert r.status_code == 422 and not store.load().sessions


def test_the_sync_needs_signing_in(client):
    assert client.post(SYNC, json={"sessions": []}).status_code == 401
