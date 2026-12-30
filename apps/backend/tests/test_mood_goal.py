"""The 2027 mood goal, from Apple Health's State of Mind, and the year's running average of How rested you feel."""

from __future__ import annotations

import asyncio
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.assist import goals_steer
from app.entrypoint import app
from app.glance import api as glance
from app.goals import measures, service
from app.hub import service as hub_service
from app.tasks import service as tasks
from tests.test_goal_measures import STATE, setup  # noqa: F401 - the fixture
from tests.test_hub import AUTH

TITLE = "Average mood of Slightly Pleasant"


@pytest.fixture
def seeded(setup, monkeypatch):  # noqa: F811
    monkeypatch.setenv("SIRISOS_BUILT_IN_GOALS", "1")
    monkeypatch.setattr(tasks, "today", lambda: date(2027, 1, 10))


def days(key: str, **by_day: float) -> None:
    STATE["days"] = [{"date": d.replace("d", "").replace("_", "-"), "metrics": {key: v}} for d, v in by_day.items()]


def goal(title: str = TITLE, today: date = date(2027, 1, 10)):
    found = asyncio.run(service.overview(hub_service.get_hub(), 2027, today))["goals"]
    return next((g for g in found if g["title"] == title), None)


def test_its_there_for_2027_and_waits_for_january(seeded):
    g = goal(today=date(2026, 12, 30))
    assert (g["kind"], g["target_word"], g["value"], g["state"], g["starts"]) == ("mood_avg", "Slightly pleasant", None, "open", "2027-01-01")
    service.delete(2027, g["id"])
    assert goal() is None  # deleted, it stays deleted


def test_it_averages_the_days_with_a_mood_from_1_january(seeded):
    # December's isn't counted, nor are the days nothing was logged.
    days("mood_valence", d2026_12_31=-1.0, d2027_01_02=0.4, d2027_01_05=-0.1, d2027_01_09=0.3)
    g = goal()
    assert (g["value"], g["value_word"], g["percent"], g["state"], g["days_logged"]) == (0.2, "Slightly pleasant", 100, "on_track", 3)
    assert goal(today=date(2028, 1, 2))["state"] == "done"


def test_just_short_is_behind_and_says_neutral(seeded):
    days("mood_valence", d2027_01_02=0.14, d2027_01_03=0.144)
    g = goal()
    assert (g["value"], g["value_word"], g["percent"], g["state"]) == (0.142, "Neutral", 99, "behind")
    days("mood_valence", d2027_01_02=-1.0)
    assert goal()["percent"] == 0
    days("mood_valence", d2027_01_02=0.143)
    assert (goal()["value_word"], goal()["state"]) == ("Slightly pleasant", "on_track")


def test_nothing_logged_is_no_data_not_neutral(seeded):
    STATE["days"] = [{"date": "2027-01-02", "metrics": {"steps": 5000}}]
    g = goal()
    assert (g["value"], g["percent"], g["state"], g["days_logged"]) == (None, None, "unknown", 0)


def test_the_card_and_the_goal_show_the_same_rested_average(seeded):
    days("rested", d2026_12_31=1, d2027_01_02=4, d2027_01_03=3, d2027_01_04=5)
    g = goal("Feel 70% well rested on average")
    with TestClient(app) as client:
        card = client.get("/api/v1/health/rested/year", headers=AUTH).json()
    assert card == {"year": 2027, "available": True, "average_pct": 80.0, "mornings": 3, "goal_pct": 70}
    assert (g["value"], g["days_logged"], g["state"]) == (card["average_pct"], card["mornings"], "on_track")


def test_the_saved_rested_goal_moves_from_80_to_70_once(seeded):
    def saved():
        return next((g.title, g.target) for g in service.goals(2027) if g.kind == "rested_avg")

    old = service.Goal(title="Feel 80% well rested on average", kind="rested_avg", target=80, notes="mine")
    service.add(2027, old)
    doc = service._load()
    doc[service.MARKS] = {"seed:2027": "2026-12-18T09:00:00"}
    service.json_store.write(service._path(), doc)
    with TestClient(app) as client:
        assert client.get("/api/v1/health/rested/year", headers=AUTH).json()["goal_pct"] == 70
        assert saved() == ("Feel 70% well rested on average", 70)
        assert next(g for g in service.goals(2027) if g.kind == "rested_avg").notes == "mine"
        service.update(2027, old.id, {"target": 80})  # his own change afterwards stays, and the card follows it
        assert client.get("/api/v1/health/rested/year", headers=AUTH).json()["goal_pct"] == 80


def test_a_rested_goal_he_set_himself_is_left_alone(seeded):
    service.add(2027, service.Goal(title="Feel 75% rested", kind="rested_avg", target=75))
    service.seed_built_in(2027)
    assert next(g for g in service.goals(2027) if g.kind == "rested_avg").target == 75


def test_in_december_the_card_shows_next_years_goal(seeded):
    assert asyncio.run(service.rested_year(hub_service.get_hub(), date(2026, 12, 31)))["goal_pct"] == 70


def test_an_average_is_never_projected_past_its_target(seeded):
    days("rested", d2027_01_02=3, d2027_01_03=3)
    ov = asyncio.run(goals_steer.overview(hub_service.get_hub(), date(2027, 1, 10)))
    rested = next(g for g in ov["behind"] if g["kind"] == "rested_avg")
    assert (rested["value"], rested["projected"], rested["step"]) == (60.0, None, None)


def test_the_phone_widget_gets_a_mood_goal_as_a_percentage(seeded, monkeypatch):
    days("mood_valence", d2027_01_02=0.0)
    row = next(g for g in asyncio.run(glance._goals(hub_service.get_hub())) if g["title"] == TITLE)
    assert (row["value"], row["target"], row["unit"], row["percent"]) == (87, 100, "%", 87)


@pytest.mark.parametrize("words, target", [("Average mood of Slightly Pleasant", 0.143), ("State of mind: pleasant on average", 0.43), ("A very pleasant mood", 0.715)])
def test_a_mood_goal_is_known_from_its_words(words, target):
    found = measures.from_words(words, [], service.guess_category)
    assert (found.kind, found.target, found.category) == ("mood_avg", target, "health")
