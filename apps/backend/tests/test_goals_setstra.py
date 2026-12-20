"""12.39: lift goals set in My SETSTRA are kept in step with the yearly goals, in the year of their day."""

from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.entrypoint import app
from app.goals import service
from app.gym import store as gym
from app.tasks import service as tasks
from tests.test_hub import AUTH

TODAY = date(2027, 2, 1)
SYNC = "/api/v1/goals/setstra"


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_GOALS_PATH", str(tmp_path / "goals.json"))
    monkeypatch.setenv("SIRISOS_GYM_PATH", str(tmp_path / "gym.json"))
    monkeypatch.setattr(tasks, "today", lambda: TODAY)
    return TestClient(app)


def workout(client, sid: str, day: str, sets: list[tuple[float, int]], exercise: str = "bench-press"):
    doc = gym.load()  # straight into the store: the sync route refuses workouts later than the real clock
    doc.sessions.append(gym.Session.model_validate(
        {"id": sid, "title": "Push", "started_at": f"{day}T07:00:00+11:00", "ended_at": f"{day}T08:00:00+11:00",
         "entries": [{"exercise": exercise, "sets": [{"weight": w, "reps": r} for w, r in sets]}]}))
    gym.save(doc)


BENCH = {"exercise": "bench-press", "name": "Bench Press", "target": 110, "by": "2027-06-30"}
SQUAT = {"exercise": "squat", "name": "Squat", "target": 140, "by": "2028-03-01", "reps": 5}


def test_setstra_goals_land_in_the_year_of_their_day(client):
    client.post("/api/v1/goals?year=2027", headers=AUTH, json={"title": "Read 12 books", "kind": "count", "target": 12})
    r = client.put(SYNC, headers=AUTH, json={"goals": [BENCH, SQUAT]}).json()
    assert len(r["added"]) == 2
    y27 = client.get("/api/v1/goals?year=2027", headers=AUTH).json()["goals"]
    bench = next(g for g in y27 if g["exercise"] == "bench-press")
    assert bench["title"] == "Bench Press 110 kg" and bench["kind"] == "lift" and bench["unit"] == "kg"
    assert bench["category"] == "fitness" and bench["from_app"] == "setstra" and bench["by"] == "2027-06-30"
    assert any(g["title"] == "Read 12 books" for g in y27)  # goals set by hand are left alone
    y28 = client.get("/api/v1/goals?year=2028", headers=AUTH).json()["goals"]
    assert [g["title"] for g in y28] == ["Squat 140 kg × 5"]


def test_sending_the_same_goals_again_changes_nothing_and_a_change_is_made_in_place(client):
    first = client.put(SYNC, headers=AUTH, json={"goals": [BENCH]}).json()["added"][0]
    again = client.put(SYNC, headers=AUTH, json={"goals": [BENCH]}).json()
    assert again == {"added": [], "changed": [], "removed": [], "kept": []}
    client.patch(f"/api/v1/goals/{first}?year=2027", headers=AUTH, json={"notes": "Pause reps"})
    moved = client.put(SYNC, headers=AUTH, json={"goals": [{**BENCH, "target": 115, "reps": 1}]}).json()
    assert moved["changed"] == [first]
    g = service.goals(2027)[0]
    assert (g.id, g.target, g.reps, g.title, g.notes) == (first, 115, 1, "Bench Press 115 kg × 1", "Pause reps")


def test_a_goal_taken_off_in_setstra_goes_unless_it_was_reached(client):
    client.put(SYNC, headers=AUTH, json={"goals": [BENCH, {**BENCH, "exercise": "deadlift", "name": "Deadlift", "target": 100}]})
    workout(client, "w1", "2027-01-20", [(100, 3)], exercise="deadlift")  # 100 for 3: about 110 estimated, past 100
    r = client.put(SYNC, headers=AUTH, json={"goals": []}).json()
    assert len(r["removed"]) == 1 and len(r["kept"]) == 1
    assert [g.exercise for g in service.goals(2027)] == ["deadlift"]  # reached: kept for the review


def test_progress_is_measured_the_way_setstra_measures_it(client):
    workout(client, "w1", "2027-01-10", [(100, 5), (105, 2)])
    workout(client, "w2", "2026-12-20", [(120, 5)])  # last year: doesn't count
    assert service.lift_best("bench-press", 2027) == pytest.approx(116.7, abs=0.1)  # estimated 1RM, as before
    assert service.lift_best("bench-press", 2027, reps=5) == 100  # the heaviest set of at least five
    assert service.lift_best("bench-press", 2027, reps=1) == 105  # a true single: the heaviest set
    assert service.lift_best("bench-press", 2027, reps=6) == 0.0


def test_on_track_is_judged_against_the_goals_own_day(client):
    workout(client, "w1", "2027-01-10", [(60, 1)])
    client.put(SYNC, headers=AUTH, json={"goals": [{**BENCH, "target": 100, "reps": 1, "by": "2027-02-15"},
                                                   {**BENCH, "exercise": "squat", "name": "Squat", "target": 1000, "by": "2027-12-31"}]})
    shown = {g["exercise"]: g for g in client.get("/api/v1/goals?year=2027", headers=AUTH).json()["goals"]}
    # 60 of 100 (60%) on 1 February: behind for a goal due 15 February, though only 9% of the year has gone.
    assert shown["bench-press"]["percent"] == 60 and shown["bench-press"]["state"] == "behind"


def test_bad_goals_are_refused(client):
    assert client.put(SYNC, headers=AUTH, json={"goals": [{**BENCH, "by": "June"}]}).status_code == 422
    assert client.put(SYNC, headers=AUTH, json={"goals": [{**BENCH, "target": 0}]}).status_code == 422
    assert client.put(SYNC, json={"goals": []}).status_code == 401


def test_goals_due_in_a_later_year_are_listed_under_the_year_shown(client):
    """12.39.1: in December a new SETSTRA goal is nearly always next year's, and Your year opens on this year."""
    client.put(SYNC, headers=AUTH, json={"goals": [BENCH, SQUAT]})
    shown = client.get("/api/v1/goals?year=2026", headers=AUTH).json()
    assert shown["goals"] == []
    assert [(g["year"], g["title"], g["by"]) for g in shown["later"]] == [(2027, "Bench Press 110 kg", "2027-06-30"),
                                                                        (2028, "Squat 140 kg × 5", "2028-03-01")]
    assert [g["year"] for g in client.get("/api/v1/goals?year=2027", headers=AUTH).json()["later"]] == [2028]
    assert client.get("/api/v1/goals?year=2028", headers=AUTH).json()["later"] == []


# 12.39.2: lift goals set on the gym page (the Lift goals card) land on Your year too.

def test_gym_page_lift_goals_land_on_your_year(client):
    r = client.put("/api/v1/gym/lift-goals", headers=AUTH, json=[{"exercise": "bench-press", "target": 100, "by": "2027-12-19"}])
    assert r.status_code == 200
    y27 = client.get("/api/v1/goals?year=2027", headers=AUTH).json()["goals"]
    assert [(g["title"], g["from_app"], g["category"], g["by"]) for g in y27] == [("Bench Press 100 kg", "gym", "fitness", "2027-12-19")]
    # changed on the gym page: changed in place; taken off: taken off
    gid = y27[0]["id"]
    client.put("/api/v1/gym/lift-goals", headers=AUTH, json=[{"exercise": "bench-press", "target": 105, "by": "2027-12-19"}])
    assert [(g.id, g.target) for g in service.goals(2027)] == [(gid, 105)]
    client.put("/api/v1/gym/lift-goals", headers=AUTH, json=[])
    assert service.goals(2027) == []


def test_gym_page_goals_saved_before_appear_when_your_year_opens(client):
    doc = gym.load()
    doc.lift_goals = [{"exercise": "bench-press", "target": 100, "by": "2028-01-31"}]
    gym.save(doc)
    later = client.get("/api/v1/goals?year=2027", headers=AUTH).json()["later"]
    assert [(g["year"], g["title"]) for g in later] == [(2028, "Bench Press 100 kg")]


def test_a_goal_setstra_has_too_is_not_doubled(client):
    client.put("/api/v1/gym/lift-goals", headers=AUTH, json=[{"exercise": "bench-press", "target": 100, "by": "2027-12-19"}])
    client.put(SYNC, headers=AUTH, json={"goals": [BENCH]})
    assert [(g.title, g.from_app) for g in service.goals(2027)] == [("Bench Press 110 kg", "setstra")]


# 12.52: yearly goals can be edited and removed, and one another app keeps in step stays that way.

def test_your_own_goal_can_be_renamed_retargeted_and_removed(client):
    gid = client.post("/api/v1/goals?year=2027", headers=AUTH, json={"title": "Read 12 books", "kind": "count", "target": 12, "unit": "books"}).json()["id"]
    r = client.patch(f"/api/v1/goals/{gid}?year=2027", headers=AUTH, json={"title": "Read 20 books", "target": 20, "unit": "novels", "notes": "Fiction counts"})
    assert r.status_code == 200
    assert (r.json()["title"], r.json()["target"], r.json()["unit"], r.json()["notes"]) == ("Read 20 books", 20, "novels", "Fiction counts")
    assert client.delete(f"/api/v1/goals/{gid}?year=2027", headers=AUTH).status_code == 204
    assert service.goals(2027) == []


def test_a_setstra_goal_removed_here_stays_removed_until_changed_there(client):
    gid = client.put(SYNC, headers=AUTH, json={"goals": [BENCH]}).json()["added"][0]
    assert client.patch(f"/api/v1/goals/{gid}?year=2027", headers=AUTH, json={"target": 120}).status_code == 422
    assert client.patch(f"/api/v1/goals/{gid}?year=2027", headers=AUTH, json={"category": "health"}).status_code == 200
    assert client.delete(f"/api/v1/goals/{gid}?year=2027", headers=AUTH).status_code == 204
    assert client.put(SYNC, headers=AUTH, json={"goals": [BENCH]}).json()["added"] == []
    assert service.goals(2027) == []
    back = client.put(SYNC, headers=AUTH, json={"goals": [{**BENCH, "target": 115}]}).json()["added"]
    assert [g.title for g in service.goals(2027)] == ["Bench Press 115 kg"] and len(back) == 1


def test_a_gym_page_goal_edited_or_removed_here_changes_the_gym_page_too(client):
    client.put("/api/v1/gym/lift-goals", headers=AUTH, json=[{"exercise": "bench-press", "target": 100, "by": "2027-12-19"}])
    gid = service.goals(2027)[0].id
    r = client.patch(f"/api/v1/goals/{gid}?year=2027", headers=AUTH, json={"target": 105})
    assert r.status_code == 200 and r.json()["title"] == "Bench Press 105 kg" and r.json()["id"] == gid
    assert [g["target"] for g in gym.load().lift_goals] == [105]
    assert client.patch(f"/api/v1/goals/{gid}?year=2027", headers=AUTH, json={"title": "Bench lots"}).status_code == 422
    assert client.delete(f"/api/v1/goals/{gid}?year=2027", headers=AUTH).status_code == 204
    assert gym.load().lift_goals == [] and service.goals(2027) == []
    client.get("/api/v1/goals?year=2027", headers=AUTH)  # opening Your year syncs the gym page again: it stays gone
    assert service.goals(2027) == []


# 12.53: nothing counts toward a year's goals before 1 January of that year.

def test_next_years_goals_record_no_progress_before_the_year_starts(client, monkeypatch):
    monkeypatch.setattr(tasks, "today", lambda: date(2027, 12, 20))
    doc = gym.load()
    doc.lift_goals = [{"exercise": "bench-press", "target": 100, "by": "2028-12-19"}]
    gym.save(doc)
    workout(client, "w1", "2027-12-10", [(100, 8)])  # lifted this December: not 2028's progress
    books = client.post("/api/v1/goals?year=2028", headers=AUTH, json={"title": "Read 12 books", "kind": "count", "target": 12, "progress": 3}).json()
    chartered = client.post("/api/v1/goals?year=2028", headers=AUTH, json={"title": "Get chartered", "kind": "done"}).json()
    assert books["progress"] == 0
    assert client.patch(f"/api/v1/goals/{books['id']}?year=2028", headers=AUTH, json={"progress": 1}).status_code == 422
    assert client.patch(f"/api/v1/goals/{chartered['id']}?year=2028", headers=AUTH, json={"done": True}).status_code == 422
    assert client.patch(f"/api/v1/goals/{books['id']}?year=2028", headers=AUTH, json={"target": 15}).status_code == 200  # editing is fine
    assert client.post(f"/api/v1/goals/{books['id']}/log?year=2028", headers=AUTH, json={"day": "2028-01-02", "amount": 1}).status_code == 422
    body = client.get("/api/v1/goals?year=2028", headers=AUTH).json()
    assert body["starts"] == "2028-01-01" and body["through_year"] == 0
    assert {(g["title"], g["state"], g["value"], g["percent"], g["starts"]) for g in body["goals"]} == {
        ("Bench Press 100 kg", "open", None, None, "2028-01-01"), ("Read 12 books", "open", None, None, "2028-01-01"),
        ("Get chartered", "open", None, None, "2028-01-01")}
    # From 1 January it counts: this December's lift still isn't 2028's.
    monkeypatch.setattr(tasks, "today", lambda: date(2028, 1, 2))
    body = client.get("/api/v1/goals?year=2028", headers=AUTH).json()
    bench = next(g for g in body["goals"] if g["kind"] == "lift")
    assert body.get("starts") is None and bench["value"] == 0 and "starts" not in bench


def test_progress_put_on_next_years_goals_early_is_cleared(client, monkeypatch):
    monkeypatch.setattr(tasks, "today", lambda: date(2027, 12, 20))
    service._save(2028, [service.Goal(title="Read 12 books", kind="count", target=12, progress=4),
                         service.Goal(title="Get chartered", kind="done", done=True)])
    client.get("/api/v1/goals?year=2028", headers=AUTH)
    assert [(g.progress, g.done) for g in service.goals(2028)] == [(0, False), (0, False)]
