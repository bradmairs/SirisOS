"""12.67.3: years of workouts stay quick. The list of every exercise used to be built again for each exercise of each
workout, 18,000 times to open the year. Counted, not timed, so a slow machine can't fail it."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.entrypoint import app
from app.gym import service, store
from tests.test_hub import AUTH

LIFTS = ["bench-press", "squat", "deadlift", "overhead-press"]


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_GYM_PATH", str(tmp_path / "gym.json"))
    return TestClient(app)


def builds(client, monkeypatch, path: str, workouts: int) -> int:
    """How often a page builds the list of exercises, with this many workouts saved."""
    doc = store.load()
    now = datetime.now(timezone.utc)
    doc.sessions = [store.Session.model_validate(
        {"id": f"s{i}", "title": "Push", "started_at": (at := now - timedelta(days=workouts - i, hours=2)).isoformat(),
         "ended_at": (at + timedelta(hours=1)).isoformat(),
         "entries": [{"exercise": e, "sets": [{"weight": 60 + i / 10, "reps": 8}] * 3} for e in LIFTS]}) for i in range(workouts)]
    store.save(doc)
    assert client.get(path, headers=AUTH).status_code == 200  # anything kept from before is worked out here
    calls = []
    real = service.exercises
    with monkeypatch.context() as m:
        m.setattr(service, "exercises", lambda d: (calls.append(1), real(d))[1])
        assert client.get(path, headers=AUTH).status_code == 200
    return len(calls)


@pytest.mark.parametrize("path", ["/api/v1/gym", "/api/v1/gym/year", "/api/v1/gym/sessions", "/api/v1/gym/heatmap"])
def test_more_workouts_dont_mean_more_work_per_workout(client, monkeypatch, path):
    few, many = builds(client, monkeypatch, path, 20), builds(client, monkeypatch, path, 200)
    assert many <= few + 5, f"{path}: {few} for 20 workouts, {many} for 200"


def test_a_summary_is_the_same_with_the_list_passed_in(client):
    doc = store.load()
    s = store.Session.model_validate({"id": "a", "started_at": "2026-12-01T07:00:00+11:00", "ended_at": "2026-12-01T08:00:00+11:00", "bodyweight": 80,
                                      "entries": [{"exercise": "pull-up", "sets": [{"weight": 10, "reps": 5}]}, {"exercise": "gone", "sets": [{"weight": 20, "reps": 5}]}]})
    assert service.summary(doc, s) == service.summary(doc, s, service.exercises(doc))
    assert service.summary(doc, s)["volume"] == 550


def test_a_set_copied_the_quick_way_is_the_same():
    """12.67.4: `_plain` stands in for `model_dump()`, which only holds while a set has no models inside it."""
    s = store.SetLog(weight=80, reps=5, rpe=8, rir=2, type="failure", at="2026-12-01T07:00:00Z")
    copy = service._plain(s)
    assert copy == s.model_dump()
    copy["weight"] = 1
    assert s.weight == 80


def test_a_good_session_is_scored_against_the_90_days_before_only():
    doc = store.GymDoc()
    doc.sessions = [store.Session.model_validate({"id": i, "started_at": f"{day}T07:00:00+11:00", "ended_at": f"{day}T08:00:00+11:00",
                                                  "entries": [{"exercise": "bench-press", "sets": [{"weight": w, "reps": 1}]}]})
                    for i, day, w in [("old", "2026-01-01", 200), ("a", "2026-09-01", 100), ("same", "2026-09-01", 100), ("b", "2026-11-30", 90),
                                      ("c", "2026-12-01", 90)]]
    from app.gym import good

    got = {k: v["score"] for k, v in good.scores(doc).items()}
    assert got == {"b": 90.0, "c": 100.0}  # b is 90 days after a; c is 91, so it's scored against b alone
