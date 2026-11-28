"""12.9: the timeline, and SirisAI asking about any day."""

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app import timeline
from app.entrypoint import app
from app.services import json_store
from tests.test_hub import AUTH
from tests.test_trails import START, hae_workout, track


@pytest.fixture(autouse=True)
def data(tmp_path, monkeypatch):
    for env, name in (("SIRISOS_TRAILS_PATH", "trails"), ("SIRISOS_GYM_PATH", "gym.json"), ("SIRISOS_BUDGET_ACTUALS_PATH", "actuals.json"),
                      ("SIRISOS_MEALS_PATH", "meals.json"), ("SIRISOS_TASKS_PATH", "tasks.json"), ("SIRISOS_MIND_PATH", "mind.json"),
                      ("SIRISOS_TRIPS_PATH", "trips.json")):
        monkeypatch.setenv(env, str(tmp_path / name))
    monkeypatch.setenv("SIRISOS_TRAILS_PLACES", "off")


def test_a_day_from_every_section_and_a_search() -> None:
    from app.budget import actuals
    from app.trails import service as trails

    day = START.date()
    trails.from_auto_export({"data": {"workouts": [hae_workout("Outdoor Walk", 75, START, track(start=START))]}})
    actuals.add_manual(day, "BUNNINGS 123 HAWTHORN", 42.5)
    actuals.add_manual(day, "COLES 456", 80)
    json_store.write(json_store.data_path("SIRISOS_MEALS_PATH", "meals.json"), {"plan": {day.isoformat(): {"title": "Spag bol"}}})
    json_store.write(json_store.data_path("SIRISOS_MIND_PATH", "mind.json"),
                     {"journal": [{"id": "j1", "at": f"{day.isoformat()}T21:00:00", "kind": "gratitude", "text": "A quiet evening"}],
                      "habits": [{"name": "Stretch", "done": [day.isoformat()]}]})
    d = timeline.day(day)
    kinds = [e["kind"] for e in d["events"]]
    assert {"walk", "spending", "dinner", "habit", "journal"} <= set(kinds)
    spend = next(e for e in d["events"] if e["kind"] == "spending")
    assert spend["title"] == "Spent $122.50 in 2 purchases" and "BUNNINGS" in spend["detail"].upper()
    assert kinds.index("walk") < kinds.index("journal")                         # in time order (8am walk, 9pm journal)
    s = timeline.search("bunnings", day + timedelta(days=30))
    assert s["count"] == 1 and s["last"]["day"] == day.isoformat()
    c = TestClient(app)
    assert c.get(f"/api/v1/timeline?day={day.isoformat()}", headers=AUTH).json()["day"] == day.isoformat()
    assert c.get("/api/v1/timeline/search?q=spag", headers=AUTH).json()["count"] == 0  # more than a year before today
    # SirisAI: any day, any section, never the journal
    f = c.get(f"/api/v1/facts?topic=day&start={day.isoformat()}&end={day.isoformat()}", headers=AUTH).json()
    assert f["count"] == len(kinds) - 1 and all(e["kind"] != "journal" for e in f["events"]) and "Walks" in f["sections"]
    assert c.get("/api/v1/facts?topic=search", headers=AUTH).status_code == 422


def test_one_section_failing_never_hides_the_rest(monkeypatch) -> None:
    def broken(start: date, end: date):
        raise RuntimeError("boom")

    monkeypatch.setattr(timeline, "PROVIDERS", [("broken", "Broken", False, broken), *timeline.PROVIDERS])
    assert timeline.day(START.date())["day"] == START.date().isoformat()
