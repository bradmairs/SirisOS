"""12.79.0: the 2027 electric toothbrush goal: at least 80% of nights, counted from Apple Health."""

from __future__ import annotations

import asyncio
from datetime import date

import pytest

from app.assist import goals_steer
from app.goals import measures, service
from app.hub import service as hub_service
from app.tasks import service as tasks
from tests.test_goal_measures import STATE, setup  # noqa: F401 - the fixture

TITLE = "Use my electric toothbrush at least 80% of nights"


@pytest.fixture
def brush(setup, monkeypatch):  # noqa: F811
    monkeypatch.setenv("SIRISOS_BUILT_IN_GOALS", "1")
    monkeypatch.setattr(tasks, "today", lambda: date(2026, 12, 23))


def nights(*days: str) -> None:
    STATE["days"] = [{"date": d, "metrics": {"brushed_night": 1}} for d in days]


def goal(today: date, year: int = 2027):
    found = asyncio.run(service.overview(hub_service.get_hub(), year, today))["goals"]
    return next((g for g in found if g["title"] == TITLE), None)


def test_its_added_to_2027_once_and_waits_for_january(brush):
    g = goal(date(2026, 12, 23))
    assert (g["target"], g["unit"], g["category"], g["state"], g["value"]) == (80, "%", "health", "open", None)
    assert g["starts"] == "2027-01-01"
    service.delete(2027, g["id"])
    assert goal(date(2026, 12, 23)) is None


def test_its_added_where_the_first_2027_goals_already_are(brush):
    """Brad's server added the sleep goals long before this one."""
    doc = service._load()
    doc[service.MARKS] = {"seed:2027": "2026-12-18T09:00:00"}
    service.json_store.write(service._path(), doc)
    assert goal(date(2026, 12, 23)) is not None
    assert [g.title for g in service.goals(2027)] == [TITLE, "Average mood of Slightly Pleasant"]


def test_it_counts_the_share_of_nights(brush):
    goal(date(2026, 12, 23))
    nights("2026-12-31", *(f"2027-01-{d:02d}" for d in (1, 2, 3, 4, 6, 7, 8, 9)))   # 8 of 10; December's isn't counted
    g = goal(date(2027, 1, 11))
    assert (g["total"], g["days_gone"], g["value"], g["percent"], g["state"], g["each"]) == (8, 10, 80.0, 100, "on_track", "night")
    nights("2027-01-01", "2027-01-02", "2027-01-03")
    g = goal(date(2027, 1, 6))
    assert (g["value"], g["state"]) == (60.0, "behind")
    step = goals_steer.step(g, goals_steer.project({**g, "year": 2027}, date(2027, 1, 6)))
    assert "7 of the next 7 nights gets it closer to 80%" in step["text"]


def test_tonight_counts_only_once_its_brushed(brush):
    goal(date(2026, 12, 23))
    nights()
    g = goal(date(2027, 1, 1))
    assert g["value"] is None and g["state"] == "unknown"   # the first night hasn't come
    nights("2027-01-01")
    assert goal(date(2027, 1, 1))["value"] == 100.0
    assert goal(date(2027, 1, 2))["value"] == 100.0
    assert goal(date(2027, 1, 3))["value"] == 50.0


def test_a_night_ticked_by_hand_counts_and_never_twice(brush, monkeypatch):
    g = goal(date(2026, 12, 23))
    monkeypatch.setattr(tasks, "today", lambda: date(2027, 1, 3))
    service.log_entry(2027, g["id"], "2027-01-01", 1)
    service.log_entry(2027, g["id"], "2027-01-02", 1)
    nights("2027-01-01")
    assert goal(date(2027, 1, 3))["total"] == 2


def test_the_year_ends_done_at_80(brush):
    spec = service.saved_measures()[0] if service.saved_measures() else measures.finish(measures.MeasureSpec(per="share", source="brushing"))
    assert measures.state(spec, 80.0, 80, 2027, date(2028, 1, 2), 1.0) == (100, "done")
    assert measures.state(spec, 79.0, 80, 2027, date(2028, 1, 2), 1.0) == (99, "behind")


def test_nights_needed_to_get_back():
    spec = measures.MeasureSpec(per="share")
    assert measures.this_week_need(spec, 11, 14, 80) == 6   # 17 of 21 is 81%
    assert measures.this_week_need(spec, 10, 10, 80) == 4


@pytest.mark.parametrize(("title", "source", "target"), [
    (TITLE, "brushing", 80), ("Brush my teeth 90 percent of the nights", "brushing", 90), ("Stretch on 60% of days", "manual", 60)])
def test_words_become_a_share(title, source, target):
    s = measures.from_words(title, [], service.guess_category)
    assert (s.new_measure.per, s.new_measure.source, s.target, s.unit) == ("share", source, target, "%")


def test_other_percentages_are_left_alone():
    assert measures.from_words("Feel 80% well rested on average", [], service.guess_category) is None


def test_a_share_is_only_of_days():
    with pytest.raises(ValueError):
        measures.MeasureSpec(entry="amount", per="share")
