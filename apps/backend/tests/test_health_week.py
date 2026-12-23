"""Your week, together (NEXT_VERSION): the sums, what's pointed out and when it stays quiet, and who may read it."""

from __future__ import annotations

from datetime import date, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from app.entrypoint import app
from app.gym import store
from app.health import migrate, week
from app.hub import service as hub_service
from app.hub.service import reset_hub
from app.tasks import service as tasks
from tests.test_hub import AUTH, ENV

TODAY = date(2026, 12, 23)


def ago(n: int) -> str:
    return (TODAY - timedelta(days=n)).isoformat()


def daily(sleep, weight=None) -> list[dict]:
    """70 days, each figure by how many days ago."""
    return [{"date": ago(i), "metrics": {"sleep_hours": sleep(i), **({"weight_kg": weight(i)} if weight else {})}} for i in range(70)]


def mornings(score) -> list[dict]:
    return [{"date": ago(i), "score": score(i), "band": "Steady"} for i in range(60)]


def gym_doc(weight, sets: int = 3, now_sets: int | None = None, measurements=()) -> store.GymDoc:
    """Three workouts a week for 8 weeks: bench and squat, `weight` by days ago."""
    sessions = []
    for i in range(1, 56):
        if i % 7 not in (1, 3, 5):
            continue
        n = now_sets if now_sets and i < 7 else sets
        sessions.append(store.Session(id=f"s{i}", title="Full body", started_at=f"{ago(i)}T07:00:00", ended_at=f"{ago(i)}T08:00:00", entries=[
            store.EntryLog(exercise=ex, sets=[store.SetLog(weight=weight(i) * m, reps=5, done=True)] * n) for ex, m in (("bench-press", 1), ("back-squat", 1.5))]))
    return store.GymDoc(sessions=sessions, measurements=[store.Measurement(**m) for m in measurements])


WAIST = ({"date": ago(30), "waist": 84}, {"date": ago(2), "waist": 82.5})


def build(sleep=lambda i: 7.5, score=lambda i: 75, doc=None, weight=None):
    return week.build(TODAY, daily(sleep, weight), mornings(score), 7.5, doc or gym_doc(lambda i: 80))


def keys(w) -> list[str]:
    return [n["key"] for n in w["notes"]]


def test_a_waist_coming_down_while_the_lifts_go_up_is_pointed_out():
    w = build(doc=gym_doc(lambda i: 84 if i < 28 else 80, measurements=WAIST))
    assert keys(w) == ["waist-lifts"] and w["notes"][0]["good"] is True
    assert "down 1.5 cm" in w["notes"][0]["text"] and "up about 5%" in w["notes"][0]["text"]
    assert w["training"]["lifts"]["exercises"] == 2
    assert w["body"][0] == {"part": "waist", "label": "Waist", "unit": "cm", "date": ago(2), "value": 82.5, "before": 84.0, "since": ago(30),
                            "change": -1.5, "direction": "down"}
    assert "Waist: 82.5 cm" in w["text"] and w["text"].startswith("Your waist is down")


def test_a_steady_week_says_so():
    w = build(doc=gym_doc(lambda i: 80, measurements=({"date": ago(30), "waist": 84}, {"date": ago(2), "waist": 83.5})))
    assert w["notes"] == [] and w["compared"] and w["text"].startswith("Nothing stands out")
    assert (w["recovery"]["value"], w["recovery"]["before"], w["recovery"]["direction"]) == (75, 75, "steady")
    assert (w["training"]["sessions"], w["training"]["value"], w["training"]["before"]) == (3, 18, 18)
    assert w["sleep"]["value"] == 7.5 and len(w["sleep"]["points"]) == 8


def test_less_sleep_and_lower_recovery_are_put_together():
    w = build(sleep=lambda i: 6.5 if i < 7 else 7.5, score=lambda i: 60 if i < 7 else 75)
    assert keys(w) == ["sleep-recovery"] and w["notes"][0]["good"] is False
    assert "1 h 00 min less" in w["notes"][0]["text"] and "down 15 points" in w["notes"][0]["text"]


def test_more_training_than_you_recover_from():
    more = gym_doc(lambda i: 80, now_sets=5)
    assert keys(build(score=lambda i: 60 if i < 7 else 75, doc=more)) == ["training-recovery"]
    assert keys(build(doc=more)) == ["handling-it"]


def test_losing_weight_and_strength_together():
    w = build(doc=gym_doc(lambda i: 75 if i < 28 else 80), weight=lambda i: 80 + i * 0.06)
    assert keys(w) == ["losing-strength"]
    assert w["body"][0]["part"] == "weight" and w["body"][0]["change"] == -1.7


def test_weight_is_averaged_so_one_heavy_morning_isnt_a_trend():
    w = build(weight=lambda i: 82 if i == 0 else 80)
    assert w["body"][0]["value"] == 80.3 and w["body"][0]["direction"] == "steady"


def test_too_little_to_compare_makes_no_claims():
    new = week.build(TODAY, daily(lambda i: 7.5)[:5], mornings(lambda i: 70)[:5], 7.5, store.GymDoc())
    assert new["available"] and not new["compared"] and new["notes"] == []
    assert "Nothing stands out" not in new["text"] and new["recovery"]["before"] is None
    assert not week.build(TODAY, [], [], None, store.GymDoc())["available"]


def test_an_old_measurement_and_an_assisted_lift_are_left_out():
    doc = gym_doc(lambda i: 80, measurements=({"date": ago(90), "waist": 90}, {"date": ago(50), "waist": 84}))
    assert build(doc=doc)["body"] == []
    doc.loading = {"bench-press": {"assisted": True}}
    assert build(doc=doc)["training"]["lifts"] is None  # one lift left: too few to speak for all


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_GYM_PATH", str(tmp_path / "gym.json"))
    monkeypatch.setenv("SIRISOS_HEALTH_PATH", str(tmp_path / "h.json"))
    monkeypatch.setattr(migrate, "_last_try", 0.0)
    monkeypatch.setattr(tasks, "today", lambda: TODAY)
    store.save(gym_doc(lambda i: 80))
    state = {"guest": False, "tools": [{"name": "health_summary"}]}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/siris/hub/v1/health/overview":
            return httpx.Response(200, json={"guest_mode": state["guest"], "available": True, "sources": {}, "readiness_history": mornings(lambda i: 75), "sleep": {"need": 7.5}})
        if path == "/siris/hub/v1/health/days":
            return httpx.Response(200, json={"guest_mode": state["guest"], "days": daily(lambda i: 7.5)})
        if path == "/siris/tools":
            return httpx.Response(200, json=state["tools"])
        return httpx.Response(404, json={})

    monkeypatch.setattr(hub_service, "transport", httpx.MockTransport(handler))
    reset_hub(ENV)
    client = TestClient(app)
    client.state = state
    return client


def test_the_route_joins_them_and_offers_sirisai_only_once_it_can_answer(client):
    w = client.get("/api/v1/health/week", headers=AUTH).json()
    assert w["available"] and w["sleep"]["target"] == 7.5 and w["training"]["sessions"] == 3 and w["ask"] is False
    client.state["tools"].append({"name": "health_week"})
    assert client.get("/api/v1/health/week", headers=AUTH).json()["ask"] is True


def test_guest_mode_hides_all_of_it(client):
    client.state["guest"] = True
    assert client.get("/api/v1/health/week", headers=AUTH).json() == {"available": False, "guest_mode": True}


def test_only_signed_in_or_sirisais_key_and_only_to_read(client, monkeypatch):
    assert client.get("/api/v1/health/week").status_code == 401
    monkeypatch.setenv("SIRISOS_SERVICE_KEY", "k" * 32)
    key = {"Authorization": "Bearer " + "k" * 32}
    assert client.get("/api/v1/health/week", headers=key).status_code == 200
    assert client.get("/api/v1/health", headers=key).status_code == 403


def test_each_side_is_its_own_measurement():
    w = build(doc=gym_doc(lambda i: 80, measurements=({"date": ago(30), "left_arm": 35, "right_arm": 36}, {"date": ago(2), "left_arm": 36.2, "right_arm": 36.1})))
    assert [(b["label"], b["change"], b["direction"]) for b in w["body"]] == [("Left arm", 1.2, "up"), ("Right arm", 0.1, "steady")]
