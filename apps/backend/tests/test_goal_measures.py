"""12.48: ways to track a goal that SirisAI makes up: suggested from the goal's words (or by SirisAI's model), saved for
next time, and counted, e.g. meditating at least 5 days a week as a running average over the year."""

from __future__ import annotations

import asyncio
import json
from datetime import date

import httpx
import pytest
from fastapi.testclient import TestClient

from app.entrypoint import app
from app.goals import measures, service
from app.hub import service as hub_service
from app.hub.service import reset_hub
from app.tasks import service as tasks
from tests.test_hub import AUTH, ENV

STATE: dict = {"llm": None, "days": []}


def handler(request: httpx.Request) -> httpx.Response:
    if request.url.path == "/siris/hub/v1/health/days":
        return httpx.Response(200, json={"guest_mode": False, "days": STATE["days"]})
    if request.url.path == "/siris/hub/v1/llm/complete":
        if STATE["llm"] is None:
            return httpx.Response(503)
        return httpx.Response(200, json={"text": STATE["llm"], "role": "fast"})
    return httpx.Response(404)


@pytest.fixture
def setup(monkeypatch, tmp_path):
    for env, name in (("SIRISOS_GOALS_PATH", "goals.json"), ("SIRISOS_TRENDS_PATH", "t.json"), ("SIRISOS_CAREER_PATH", "c.json"),
                      ("SIRISOS_TASKS_PATH", "tasks.json"), ("SIRISOS_WRAPUP_PATH", "w.json"), ("SIRISOS_MIND_PATH", "mind.json"),
                      ("SIRISOS_GYM_PATH", "gym.json")):
        monkeypatch.setenv(env, str(tmp_path / name))
    monkeypatch.setenv("SIRISOS_BUILT_IN_GOALS", "0")
    monkeypatch.setattr(hub_service, "transport", httpx.MockTransport(handler))
    reset_hub(ENV)
    STATE.update(llm=None, days=[])


def words(title: str):
    return measures.from_words(title, [], service.guess_category)


def test_the_meditation_goal_becomes_days_a_week_on_a_running_average():
    s = words("Meditate at least 5 days per week on average for the year.")
    assert s.kind == "measure" and s.target == 5 and s.category == "health"
    assert s.new_measure.entry == "day" and s.new_measure.per == "week" and s.new_measure.direction == "at_least"
    assert s.new_measure.source == "mindful" and s.unit == "days a week"
    assert "running average" in s.why and "Apple Health" in s.why
    assert s.new_measure.label == "Days a week, on average (mindful minutes from Apple Health, or a breathing session)"


def test_other_words_find_the_fixed_ways_and_limits():
    assert (words("Run 1,000 km").kind, words("Run 1000 km").target) == ("running_km", 1000)
    assert (words("Read 12 books").kind, words("Read 12 books").target, words("Read 12 books").unit) == ("count", 12, "books")
    assert words("40 hours of CPD").kind == "cpd_hours"
    gym = words("Gym 4 times a week")
    assert gym.new_measure.source == "gym" and gym.target == 4 and gym.category == "fitness"
    drink = words("No more than 2 drinking days a week")
    assert drink.new_measure.direction == "at_most" and drink.new_measure.label.startswith("Days at most, a week")
    assert words("Get chartered") is None   # unclear: SirisAI is asked


def test_a_saved_measure_is_used_again_not_made_twice(setup):
    first = service.save_measure(words("Meditate 5 days a week").new_measure)
    again = measures.from_words("Meditate at least 6 days a week", service.saved_measures(), service.guess_category)
    assert again.measure == first.id and again.new_measure is None
    assert service.save_measure(words("Breathe 5 days a week").new_measure).id == first.id
    assert len(service.saved_measures()) == 1


def test_sirisai_is_asked_when_the_words_are_unclear_and_its_answer_is_checked(setup):
    c = TestClient(app)
    STATE["llm"] = 'Sure: {"kind": "measure", "measure": {"entry": "amount", "per": "year", "unit": "pages"}, "target": 5000, "category": "development", "why": "Pages read add up."}'
    body = c.post("/api/v1/goals/suggest", json={"title": "Get through a lot of reading"}, headers=AUTH).json()
    assert body["by"] == "sirisai" and body["kind"] == "measure" and body["target"] == 5000 and body["category"] == "development"
    assert body["new_measure"]["unit"] == "pages" and body["new_measure"]["label"] == "Pages in the year"
    STATE["llm"] = '{"kind": "launch_rocket", "target": -4}'   # nonsense: not offered
    assert c.post("/api/v1/goals/suggest", json={"title": "Something vague"}, headers=AUTH).json()["kind"] == "done"
    STATE["llm"] = None   # SirisAI away: done or not, with a category guess
    body = c.post("/api/v1/goals/suggest", json={"title": "Get chartered"}, headers=AUTH).json()
    assert (body["kind"], body["category"]) == ("done", "career")


def test_a_running_weekly_average_makes_up_a_short_week():
    spec = measures.finish(measures.MeasureSpec(entry="day", per="week", source="manual"))
    week1 = {f"2027-01-0{d}": 1 for d in (1, 2, 3, 4)}            # 4 days in the first week
    week2 = {f"2027-01-{d:02d}": 1 for d in (8, 9, 10, 11, 12, 13)}   # 6 in the second
    p = measures.progress(spec, {**week1, **week2}, 2027, date(2027, 1, 14))  # the 14th, not ticked yet
    assert (p["total"], p["days"], p["value"]) == (10, 13, 5.4)
    assert measures.state(spec, p["value"], 5, 2027, date(2027, 1, 14), 0.04) == (100, "on_track")
    short = measures.progress(spec, week1, 2027, date(2027, 1, 8))  # a whole week gone, the 8th not ticked yet
    assert short["value"] == 4.0 and measures.state(spec, short["value"], 5, 2027, date(2027, 1, 8), 0.02) == (80, "behind")
    assert measures.this_week_need(spec, 4, 7, 5) == 6   # six days this week brings it back to 5 a week
    done = measures.state(spec, 5.2, 5, 2027, date(2028, 1, 2), 1.0)
    assert done == (100, "done")


def test_the_meditation_goal_counts_apple_healths_mindful_days_and_ticks(setup, monkeypatch):
    monkeypatch.setattr(tasks, "today", lambda: date(2026, 12, 20))  # set in December, for next year
    c = TestClient(app)
    STATE["days"] = [{"date": "2026-12-31", "metrics": {"mindful_minutes": 10}},  # last year
                     *({"date": f"2027-01-0{d}", "metrics": {"mindful_minutes": 12}} for d in (1, 2, 3, 5))]
    s = c.post("/api/v1/goals/suggest", json={"title": "Meditate at least 5 days per week on average"}, headers=AUTH).json()
    added = c.post("/api/v1/goals?year=2027", json={"title": "Meditate at least 5 days per week on average", "kind": "measure",
                                                    "target": s["target"], "new_measure": s["new_measure"], "category": s["category"]},
                   headers=AUTH)
    assert added.status_code == 200, added.text
    goal = added.json()
    assert goal["measure"] == "day-week-mindful" and goal["unit"] == "days a week"
    # Ticked by hand on the 6th (a walk with no watch), on top of Apple Health's days (12.53: once the year's begun).
    monkeypatch.setattr(tasks, "today", lambda: date(2027, 1, 7))
    assert c.post(f"/api/v1/goals/{goal['id']}/log?year=2027", json={"day": "2027-01-06", "amount": 1}, headers=AUTH).status_code == 200
    assert c.post(f"/api/v1/goals/{goal['id']}/log?year=2026", json={"day": "2027-01-06", "amount": 1}, headers=AUTH).status_code == 422
    body = asyncio.run(service.overview(hub_service.get_hub(), 2027, date(2027, 1, 7)))
    g = body["goals"][0]
    assert (g["total"], g["days_gone"], g["value"], g["state"]) == (5, 6, 5.8, "on_track")
    assert g["source"].startswith("Days a week, on average") and g["entry"] == "day" and g["per"] == "week"
    assert [x["id"] for x in body["measures"]] == ["day-week-mindful"]   # in "How it's tracked" from now on
    # Unticking takes it off again.
    c.post(f"/api/v1/goals/{goal['id']}/log?year=2027", json={"day": "2027-01-06", "amount": 0}, headers=AUTH)
    assert service.goals(2027)[0].log == {}


def test_a_measure_goal_needs_a_way_to_track_it(setup):
    c = TestClient(app)
    r = c.post("/api/v1/goals?year=2027", json={"title": "Meditate", "kind": "measure", "target": 5}, headers=AUTH)
    assert r.status_code == 422 and "tracked" in r.text


def test_a_goal_added_in_december_for_next_year_counts_from_1_january(setup, monkeypatch):
    from app.tasks import service as tasks

    monkeypatch.setattr(tasks, "today", lambda: date(2026, 12, 19))
    m = service.save_measure(words("Meditate 5 days a week").new_measure)
    g = service.add(2027, service.Goal(title="Meditate", kind="measure", measure=m.id, target=5))
    assert g.created == "2026-12-19"
    p = measures.progress(m, {"2027-01-01": 1}, 2027, date(2027, 1, 1), measures.start_of(g.created), [])
    assert (p["days"], p["value"]) == (1, 7.0)


def test_carrying_a_goal_keeps_its_measure_not_its_days(setup):
    m = service.save_measure(words("Meditate 5 days a week").new_measure)
    g = service.add(2027, service.Goal(title="Meditate", kind="measure", measure=m.id, target=5, log={"2027-03-01": 1}))
    [moved] = service.carry(2027, [g.id])
    assert moved.measure == m.id and moved.log == {} and moved.kind == "measure"


def test_the_steer_step_for_a_weekly_average(setup):
    from app.assist import goals_steer

    g = {"kind": "measure", "per": "week", "entry": "day", "state": "behind", "total": 4, "days_gone": 7, "target": 5, "title": "Meditate"}
    step = goals_steer.step(g, goals_steer.project(g, date(2027, 1, 7)))
    assert step["text"].startswith("6 days of \"Meditate\" this week") and step["today"] == "Meditate"
    assert goals_steer.project(g, date(2027, 1, 7))["projected"] is None   # an average isn't a total to project


def test_json_from_the_model_is_checked():
    ok = measures.from_model(json.dumps({"kind": "count", "target": 12, "unit": "books", "category": "development"}), "Read more", [], service.guess_category)
    assert (ok.kind, ok.unit, ok.by) == ("count", "books", "sirisai")
    assert measures.from_model("no json here", "x", [], service.guess_category) is None
    assert measures.from_model('{"kind": "running_km"}', "x", [], service.guess_category) is None   # no target
    assert measures.from_model('{"kind": "measure", "measure": {"entry": "hour"}, "target": 3}', "x", [], service.guess_category) is None
