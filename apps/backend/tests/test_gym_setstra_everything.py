"""12.68: My SETSTRA's lift goals show on SirisOS's SETSTRA page, and everything else it keeps is the same in both."""

from __future__ import annotations

import json
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.entrypoint import app
from app.goals import service as year
from app.gym import store
from app.tasks import service as tasks
from tests.test_gym_setstra import workout
from tests.test_hub import AUTH

TODAY = date(2026, 12, 22)
GOALS = "/api/v1/goals/setstra"
PAGE = "/api/v1/gym/lift-goals"
SYNC = "/api/v1/gym/setstra/sync"
BENCH = {"exercise": "bench-press", "name": "Bench Press", "target": 110, "by": "2027-06-30"}
SQUAT = {"exercise": "back-squat", "name": "Back Squat", "target": 140, "by": "2027-03-01", "reps": 5}


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_GOALS_PATH", str(tmp_path / "goals.json"))
    monkeypatch.setenv("SIRISOS_GYM_PATH", str(tmp_path / "gym.json"))
    monkeypatch.setattr(tasks, "today", lambda: TODAY)
    return TestClient(app)


def page(client) -> dict[str, dict]:
    return {g["exercise"]: g for g in client.get("/api/v1/gym/smart", headers=AUTH).json()["goals"]}


def exported(client) -> dict:
    return client.get("/api/v1/gym/export.json", headers=AUTH).json()


def yearly(y: int = 2027) -> list[tuple]:
    return sorted((g.exercise, g.target, g.from_app) for g in year.goals(y))


# -- lift goals ---------------------------------------------------------------------------------------------------------------

def test_a_goal_set_in_my_setstra_shows_on_the_setstra_page_and_your_year(client):
    client.put(GOALS, headers=AUTH, json={"goals": [BENCH, SQUAT]})
    shown = page(client)
    assert shown["bench-press"]["target"] == 110 and shown["bench-press"]["text"].startswith("Bench Press: 110 kg by 30 Jun")
    assert shown["back-squat"]["reps"] == 5 and "140 kg for 5 reps by 1 Mar" in shown["back-squat"]["text"]
    assert yearly() == [("back-squat", 140, "setstra"), ("bench-press", 110, "setstra")]


def test_goals_sent_before_this_version_show_without_the_app_sending_them_again(client, tmp_path):
    (tmp_path / "goals.json").write_text(json.dumps({"2027": [
        {"id": "g1", "title": "Bench Press 110 kg", "kind": "lift", "target": 110, "unit": "kg", "exercise": "bench-press",
         "by": "2027-06-30", "from_app": "setstra", "category": "fitness"},
        {"id": "g2", "title": "Read 12 books", "kind": "count", "target": 12}]}))
    assert page(client)["bench-press"]["target"] == 110
    assert exported(client)["lift_goals"] == [{"exercise": "bench-press", "target": 110, "by": "2027-06-30"}]
    client.get("/api/v1/goals?year=2027", headers=AUTH)
    assert [g.id for g in year.goals(2027)] == ["g1", "g2"]  # Your year is as it was


def test_opening_your_year_first_loses_no_goal_sent_before_this_version(client, tmp_path):
    (tmp_path / "goals.json").write_text(json.dumps({"2027": [
        {"id": "g1", "title": "Squat 140 kg × 5", "kind": "lift", "target": 140, "unit": "kg", "exercise": "back-squat", "reps": 5,
         "by": "2027-03-01", "from_app": "setstra", "category": "health", "notes": "Pause"}]}))
    client.get("/api/v1/goals?year=2027", headers=AUTH)
    g = year.goals(2027)[0]
    assert (g.id, g.title, g.category, g.notes) == ("g1", "Squat 140 kg × 5", "health", "Pause")
    assert page(client)["back-squat"]["reps"] == 5


def test_a_reached_goal_kept_for_the_review_isnt_brought_back(client):
    client.put(GOALS, headers=AUTH, json={"goals": [{**BENCH, "target": 100, "by": "2026-12-31"}]})
    client.post(SYNC, headers=AUTH, json={"sessions": [workout("w1", "2026-12-10", weight=100, exercise="bench-press")]})
    client.put(GOALS, headers=AUTH, json={"goals": []})
    assert len(year.goals(2026)) == 1 and page(client) == {}
    doc = store.load()
    doc.setstra.pop("goals")  # as if from before 12.68
    store.save(doc)
    assert page(client) == {}


def test_a_goal_changed_or_added_on_the_page_stands_until_the_app_has_it(client):
    client.put(GOALS, headers=AUTH, json={"goals": [BENCH, SQUAT]})
    client.put(PAGE, headers=AUTH, json=[{"exercise": "bench-press", "target": 115, "by": "2027-06-30"},
                                         {"exercise": "deadlift", "target": 180, "by": "2027-09-01"}])  # squat taken off
    assert yearly() == [("bench-press", 115, "setstra"), ("deadlift", 180, "gym")]
    # The app, which hasn't fetched yet, changes something else and sends its whole list.
    row = {"exercise": "barbell-row", "name": "Barbell Row", "target": 90, "by": "2027-05-01"}
    client.put(GOALS, headers=AUTH, json={"goals": [BENCH, SQUAT, row]})
    assert {ex: g["target"] for ex, g in page(client).items()} == {"bench-press": 115, "deadlift": 180, "barbell-row": 90}
    # Then it fetches, and sends what it now has: the page's goal becomes the app's, the same one on Your year.
    was = next(g.id for g in year.goals(2027) if g.exercise == "deadlift")
    now = [{**g, "name": g["exercise"]} for g in exported(client)["lift_goals"]]
    client.put(GOALS, headers=AUTH, json={"goals": now})
    deadlift = next(g for g in year.goals(2027) if g.exercise == "deadlift")
    assert (deadlift.id, deadlift.from_app, deadlift.notes) == (was, "setstra", "From SETSTRA.")
    assert len(year.goals(2027)) == 3


def test_a_goal_removed_from_your_year_stays_a_lift_goal_and_off_your_year(client):
    client.put(GOALS, headers=AUTH, json={"goals": [BENCH]})
    gid = year.goals(2027)[0].id
    assert client.delete(f"/api/v1/goals/{gid}?year=2027", headers=AUTH).status_code == 204
    client.get("/api/v1/goals?year=2027", headers=AUTH)
    assert year.goals(2027) == [] and "bench-press" in page(client)


def test_a_page_from_before_keeps_a_goals_reps(client):
    client.put(GOALS, headers=AUTH, json={"goals": [SQUAT]})
    client.put(PAGE, headers=AUTH, json=[{"exercise": "back-squat", "target": 140, "by": "2027-03-01"},
                                         {"exercise": "bench-press", "target": 100, "by": "2027-03-01"}])
    assert page(client)["back-squat"]["reps"] == 5
    client.put(PAGE, headers=AUTH, json=[{"exercise": "back-squat", "target": 140, "by": "2027-03-01", "reps": None}])
    assert page(client)["back-squat"].get("reps") is None


def test_a_reps_goal_is_measured_by_the_sets_lifted_for_those_reps(client):
    client.put(GOALS, headers=AUTH, json={"goals": [SQUAT]})
    client.post(SYNC, headers=AUTH, json={"sessions": [workout("w1", "2026-12-10", weight=120, exercise="back-squat")]})
    reps = store.load().sessions[0].entries[0].sets[0].reps
    assert page(client)["back-squat"]["now"] == (120 if reps >= 5 else None)


# -- everything else ------------------------------------------------------------------------------------------------------------

def test_gyms_settings_notes_and_decisions_are_kept(client):
    r = client.post(SYNC, headers=AUTH, json={
        "gyms": [{"id": "work", "name": "Work gym", "bar": 15, "plates": [20, 10, 5], "dumbbells": [10, 12.5], "swaps": {"back-squat": "leg-press"},
                  "equipment": ["barbell", "machine"]}],
        "training": {"rest_s": 150, "increment": 1.25, "warmups": False, "weekly_goal": 4, "current_gym": "work", "deload_until": "2026-12-28",
                     "today": ["x"]},
        "exercise_notes": {"leg-press": "Starts at 50 kg"},
        "plateaus": [{"exercise": "bench-press", "change": {"kind": "reps", "reps": "4-6", "text": "5s"}, "start": "2026-12-20", "until": "2027-01-10",
                      "base": 100, "status": "trying"}],
        "soreness": [{"date": "2026-12-20", "session": "w1", "muscle": "chest", "level": 2}],
        "missed": {"2026-12-19": "skip"}, "day_moves": {"2026-12-23": 1, "2026-12-24": -1},
        "not_duplicates": [["a", "b"]], "fixes_kept": ["my-press"]}).json()
    assert r["skipped"] == []
    out = exported(client)
    assert out["setstra_sync"] == 5  # shoulders and forearms; 12.71: a typed weight, the app's settings and photos too; 12.77.0: the Body tab
    s = out["settings"]
    gym = next(g for g in s["gyms"] if g["id"] == "work")
    assert gym["equipment"] == ["barbell", "machine"] and gym["swaps"] == {"back-squat": "leg-press"}
    assert (s["rest_s"], s["increment"], s["warmups"], s["weekly_goal"], s["current_gym"], s["bar"]) == (150, 1.25, False, 4, "work", 15)
    assert s["deload_until"] == "2026-12-28" and s["fixes_kept"] == ["my-press"]
    assert out["exercise_notes"] == {"leg-press": "Starts at 50 kg"} and out["not_duplicates"] == [["a", "b"]]
    assert out["plateaus"][0]["status"] == "trying" and out["soreness"][0]["level"] == 2
    assert out["missed"] == {"2026-12-19": "skip"} and out["day_moves"] == {"2026-12-23": 1, "2026-12-24": -1}
    assert client.get("/api/v1/gym/smart", headers=AUTH).json()["plateaus"]["trying"][0]["name"]
    assert client.get("/api/v1/gym/exercises/leg-press", headers=AUTH).json()["note"] == "Starts at 50 kg"
    # The same again changes nothing, an item is changed in place, and a null or "" takes one away.
    again = client.post(SYNC, headers=AUTH, json={
        "plateaus": [{"exercise": "bench-press", "change": {"kind": "reps", "reps": "4-6", "text": "5s"}, "start": "2026-12-20", "until": "2027-01-10",
                      "base": 100, "status": "done", "outcome": "worked", "result": 104}],
        "soreness": [{"date": "2026-12-20", "session": "w1", "muscle": "chest", "level": 2}],
        "training": {"weekly_goal": None, "deload_until": None}, "exercise_notes": {"leg-press": ""}, "missed": {"2026-12-19": None},
        "day_moves": {"2026-12-23": None}}).json()
    assert again["training"] == 6
    out = exported(client)
    assert [p["outcome"] for p in out["plateaus"]] == ["worked"] and len(out["soreness"]) == 1
    assert out["settings"]["weekly_goal"] is None and out["exercise_notes"] == {} and out["missed"] == {} and out["day_moves"] == {"2026-12-24": -1}


def test_breakers_past_three_from_the_phone_go_back_turned_down(client):
    lifts = ["bench-press", "back-squat", "deadlift", "leg-press", "overhead-press"]
    client.post(SYNC, headers=AUTH, json={"plateaus": [
        {"exercise": ex, "change": {"kind": "reps", "reps": "4-6", "text": "5s"}, "start": "2026-12-20", "until": "2027-01-10", "base": 100,
         "status": "trying"} for ex in lifts]})
    assert sorted(p["status"] for p in exported(client)["plateaus"]) == ["declined"] * 2 + ["trying"] * 3


def test_one_that_cant_be_read_is_named_and_the_rest_go_in(client):
    r = client.post(SYNC, headers=AUTH, json={
        "gyms": [{"id": "bad", "name": "Bad", "bar": 900}, {"id": "ok", "name": "OK"}], "training": {"rest_s": 5000, "warmups": False, "deload_until": "soon"},
        "plateaus": [{"exercise": "bench-press", "start": "x"}], "missed": {"x": "skip"}, "day_moves": {"2026-02-30": 1}}).json()
    assert r["skipped"] == ["gym bad", "training rest_s", "training deload_until", "plateau bench-press|x", "missed x", "move 2026-02-30"]
    doc = store.load()
    assert {g.id for g in doc.settings.gyms} == {"home", "ok"} and doc.settings.warmups is False and doc.settings.rest_s == 90


def test_the_last_gym_is_never_deleted(client):
    client.post(SYNC, headers=AUTH, json={"gyms": [{"id": "work", "name": "Work"}]})
    client.post(SYNC, headers=AUTH, json={"gyms_deleted": ["home"]})
    assert [g.id for g in store.load().settings.gyms] == ["work"]
    client.post(SYNC, headers=AUTH, json={"gyms_deleted": ["work"]})
    assert [g.id for g in store.load().settings.gyms] == ["work"]


def test_how_hard_a_workout_was_is_kept_and_an_older_app_doesnt_lose_it(client):
    client.post(SYNC, headers=AUTH, json={"sessions": [{**workout("w1", "2026-12-10"), "rating": 6}]})
    assert client.get("/api/v1/gym", headers=AUTH).json()["recent"][0]["rating"] == 6
    client.post(SYNC, headers=AUTH, json={"sessions": [{**workout("w1", "2026-12-10"), "title": "Push again"}]})
    s = store.load().sessions[0]
    assert (s.title, s.rating) == ("Push again", 6)


def test_correcting_a_workout_here_keeps_how_hard_it_was(client):
    client.post(SYNC, headers=AUTH, json={"sessions": [{**workout("w1", "2026-12-10"), "rating": 6}]})
    client.post("/api/v1/gym/sessions", headers=AUTH, json={**workout("w1", "2026-12-10"), "title": "Corrected"})
    s = store.load().sessions[0]
    assert (s.title, s.rating) == ("Corrected", 6)
