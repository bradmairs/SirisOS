"""12.61: the effort My SETSTRA works out (heart rate, weight and how it felt, against each exercise's own history) is
the one SirisOS keeps and shows, and the one SirisAI is told; SirisAI's own verdict never writes over it."""

from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.entrypoint import app
from app.gym import coach, setstra, store, watch
from app.tasks import service as tasks
from tests.test_gym_setstra import workout
from tests.test_hub import AUTH

SYNC = "/api/v1/gym/setstra/sync"
MINE = {"bench-press": {"effort": 7.8, "peak_hr": 158, "avg_hr": 130, "recovery_bpm": 30, "settle_s": 90, "effort_basis": "personal",
                        "usual_top": 150, "method": "setstra-2", "heart": 8.5, "weight": 7}}


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_GYM_PATH", str(tmp_path / "gym.json"))
    monkeypatch.setattr(tasks, "today", lambda: date(2026, 12, 16))
    return TestClient(app)


def scored(sid: str, effort: dict | None = None) -> dict:
    return {**workout(sid, "2026-12-15"), "effort": effort or MINE}


def test_setstras_effort_is_kept_and_sirisais_never_writes_over_it(client):
    assert client.post(SYNC, headers=AUTH, json={"sessions": [scored("w1")]}).status_code == 200
    s = store.load().sessions[0]
    assert s.effort["bench-press"]["effort"] == 7.8 and setstra.scored_by_setstra(s.effort)
    sirisai = {"linked": True, "exercises": [{"id": "bench-press", "effort": 5.6, "method": 2, "peak_hr": 150}]}
    assert watch.keep(s, sirisai) is False and s.effort["bench-press"]["effort"] == 7.8
    assert watch.pending(store.load(), "2026-12-16") == []  # SirisAI isn't asked for a verdict on it


def test_a_workout_scored_again_on_the_phone_updates_only_its_effort(client):
    client.post(SYNC, headers=AUTH, json={"sessions": [scored("w1")]})
    doc = store.load()
    doc.sessions[0].ai_pending = False
    store.save(doc)
    again = client.post(SYNC, headers=AUTH, json={"sessions": [scored("w1", {"bench-press": {**MINE["bench-press"], "effort": 8.1}})]}).json()
    assert again["efforts"] == ["w1"] and not again["updated"] and not again["unchanged"]
    s = store.load().sessions[0]
    assert s.effort["bench-press"]["effort"] == 8.1 and s.ai_pending is True  # SirisAI hears the new score
    same = client.post(SYNC, headers=AUTH, json={"sessions": [scored("w1", {"bench-press": {**MINE["bench-press"], "effort": 8.1}})]}).json()
    assert same["unchanged"] == ["w1"] and not same["efforts"]


def test_a_workout_sent_without_an_effort_keeps_the_one_it_had(client):
    client.post(SYNC, headers=AUTH, json={"sessions": [scored("w1")]})
    client.post(SYNC, headers=AUTH, json={"sessions": [{**workout("w1", "2026-12-15"), "note": "changed"}]})
    assert store.load().sessions[0].effort["bench-press"]["effort"] == 7.8


def test_sirisais_verdict_still_fills_workouts_setstra_didnt_score(client):
    client.post(SYNC, headers=AUTH, json={"sessions": [workout("w1", "2026-12-15")]})
    s = store.load().sessions[0]
    assert watch.keep(s, {"linked": True, "exercises": [{"id": "bench-press", "effort": 6.0, "method": 2}]}) is True
    assert not setstra.scored_by_setstra(s.effort)


def test_sirisai_is_sent_setstras_effort_and_the_page_shows_it(client):
    client.post(SYNC, headers=AUTH, json={"sessions": [scored("w1")]})
    doc = store.load()
    sent = coach.timeline(doc, doc.sessions[0])
    assert sent["effort"] == {"bench-press": {"effort": 7.8, "basis": "personal", "usual_top": 150}}
    from app.gym.api import _with_setstra_effort

    body = {"linked": True, "exercises": [{"id": "bench-press", "effort": 5.6, "effort_basis": "personal", "usual_top": 163, "peak_hr": 150}]}
    shown = _with_setstra_effort(doc.sessions[0], body)["exercises"][0]
    assert (shown["effort"], shown["effort_basis"], shown["usual_top"], shown["peak_hr"]) == (7.8, "setstra", 150, 150)
    plain = coach.timeline(doc, store.Session.model_validate(workout("w2", "2026-12-15")))
    assert "effort" not in plain
