"""12.51: the SETSTRA page's recovery is My SETSTRA's own: it sends each muscle's last hard work and the hours that
needs (its soreness and runs or rides already in them), and SirisOS moves the percentage on with the clock."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.entrypoint import app
from app.gym import coach
from app.gym import store as gym
from tests.test_hub import AUTH

NOW = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_GYM_PATH", str(tmp_path / "gym.json"))
    return TestClient(app)


def iso(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def report(at: datetime, **muscles: tuple[datetime, float, str]) -> dict:
    return {"at": iso(at), "app_version": "0.76.1",
            "muscles": [{"muscle": m, "last": iso(t), "needs_h": n, "via": v} for m, (t, n, v) in muscles.items()]
            + [{"muscle": "calves"}]}


def test_the_app_s_numbers_move_on_with_the_clock(client):
    sent = report(NOW, quads=(NOW - timedelta(hours=27), 108.0, "main"), triceps=(NOW - timedelta(hours=9), 18.0, "helper"))
    sent["muscles"].append({"muscle": "hamstrings", "last": iso(NOW - timedelta(hours=20)), "needs_h": 40.0, "via": "main",
                            "outside": "Running, 52 min, hard"})
    r = client.put("/api/v1/gym/setstra/recovery", headers=AUTH, json=sent)
    assert r.status_code == 200
    by = {x["muscle"]: x for x in coach.recovery(gym.load(), NOW)}
    assert (by["quads"]["ready"], by["quads"]["hours"]) == (25, 27)     # 27 of the 108 hours a very sore leg day needs
    assert (by["triceps"]["ready"], by["triceps"]["via"]) == (50, "helper")
    assert by["hamstrings"]["outside"] == "Running, 52 min, hard" and by["hamstrings"]["ready"] == 50
    assert by["calves"]["ready"] is None and by["chest"]["hours"] is None
    later = {x["muscle"]: x for x in coach.recovery(gym.load(), NOW + timedelta(hours=27))}
    assert later["quads"]["ready"] == 50 and later["triceps"]["ready"] == 100


def test_it_starts_from_where_the_workout_left_the_muscle(client):
    """My SETSTRA 0.98: five sets with three reps left leave the shoulders at 56%, recovered in 28 hours."""
    sent = report(NOW, shoulders=(NOW, 28.0, "main"), chest=(NOW, 48.0, "main"))
    next(m for m in sent["muscles"] if m["muscle"] == "shoulders")["start"] = 56.0
    assert client.put("/api/v1/gym/setstra/recovery", headers=AUTH, json=sent).status_code == 200
    def ready(hours: float) -> tuple[int, int]:
        by = {x["muscle"]: x["ready"] for x in coach.recovery(gym.load(), NOW + timedelta(hours=hours))}
        return by["shoulders"], by["chest"]
    assert [ready(h) for h in (0, 14, 28, 48)] == [(56, 0), (78, 29), (100, 58), (100, 100)]  # chest: an app that doesn't say
    sent["muscles"][0]["start"] = 101
    assert client.put("/api/v1/gym/setstra/recovery", headers=AUTH, json=sent).status_code == 422


def test_a_workout_logged_here_after_the_report_still_counts(client):
    client.put("/api/v1/gym/setstra/recovery", headers=AUTH, json=report(NOW - timedelta(hours=10), chest=(NOW - timedelta(hours=60), 48.0, "main")))
    doc = gym.load()
    doc.sessions.append(gym.Session.model_validate(
        {"id": "here", "title": "Push", "started_at": iso(NOW - timedelta(hours=2)), "ended_at": iso(NOW - timedelta(hours=1)),
         "entries": [{"exercise": "bench-press", "sets": [{"weight": 80, "reps": 8}, {"weight": 80, "reps": 8}]}]}))
    gym.save(doc)
    chest = next(x for x in coach.recovery(gym.load(), NOW) if x["muscle"] == "chest")
    assert chest["ready"] == 4 and chest["hours"] == 2  # SirisOS's own rule for the newer workout, the slower of the two


def test_a_report_sent_mid_workout_doesn_t_hide_that_workout(client):
    """12.51.2: the app sent a report while the workout was going (so without it). The workout started before the
    report but ended after it, and still counts."""
    client.put("/api/v1/gym/setstra/recovery", headers=AUTH, json=report(NOW - timedelta(minutes=50), chest=(NOW - timedelta(hours=60), 48.0, "main")))
    doc = gym.load()
    doc.sessions.append(gym.Session.model_validate(
        {"id": "now", "title": "Chest", "started_at": iso(NOW - timedelta(hours=1)), "ended_at": iso(NOW - timedelta(minutes=25)),
         "entries": [{"exercise": "bench-press", "sets": [{"weight": 80, "reps": 8}, {"weight": 80, "reps": 8}]}]}))
    gym.save(doc)
    chest = next(x for x in coach.recovery(gym.load(), NOW) if x["muscle"] == "chest")
    assert chest["ready"] == 2 and chest["hours"] == 1  # not 100: the report didn't have this workout


def test_a_workout_the_report_already_has_isn_t_counted_twice(client):
    client.put("/api/v1/gym/setstra/recovery", headers=AUTH, json=report(NOW - timedelta(minutes=10), chest=(NOW - timedelta(hours=1), 96.0, "main")))
    doc = gym.load()
    doc.sessions.append(gym.Session.model_validate(
        {"id": "had", "title": "Chest", "started_at": iso(NOW - timedelta(hours=1)), "ended_at": iso(NOW - timedelta(minutes=25)),
         "entries": [{"exercise": "bench-press", "sets": [{"weight": 80, "reps": 8}, {"weight": 80, "reps": 8}]}]}))
    gym.save(doc)
    chest = next(x for x in coach.recovery(gym.load(), NOW) if x["muscle"] == "chest")
    assert chest["from"] == "setstra" and chest["ready"] == 1  # the app's 96 hours (a very sore chest), not SirisOS's 48


def test_without_a_report_it_is_sirisos_s_own(client):
    doc = gym.load()
    doc.sessions.append(gym.Session.model_validate(
        {"id": "s", "title": "Legs", "started_at": iso(NOW - timedelta(hours=36)), "ended_at": iso(NOW - timedelta(hours=35)),
         "entries": [{"exercise": "back-squat", "sets": [{"weight": 100, "reps": 5}, {"weight": 100, "reps": 5}]}]}))
    gym.save(doc)
    quads = next(x for x in coach.recovery(gym.load(), NOW) if x["muscle"] == "quads")
    assert quads["ready"] == 50


def test_a_report_is_checked(client):
    bad = report(NOW, quads=(NOW, -1.0, "main"))
    assert client.put("/api/v1/gym/setstra/recovery", headers=AUTH, json=bad).status_code == 422
