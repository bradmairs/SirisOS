"""SirisGym 12.15: reps left, records at every rep count, plateau breaker, weak spots, lift goals, gym and running, a missed
workout, next-day soreness, SirisGym in Ask your life, and the brief learning from what you open."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app.entrypoint import app
from app.gym import library, service, smarter, store, tidy
from app.tasks import service as tasks
from tests.test_hub import AUTH

TODAY = date(2026, 12, 4)  # a Friday


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_GYM_PATH", str(tmp_path / "gym.json"))
    monkeypatch.setenv("SIRISOS_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(tasks, "today", lambda: TODAY)
    return TestClient(app)


def sess(sid: str, day: date, sets: list[tuple[float, int]], exercise: str = "bench-press", rir: int | None = None, **extra) -> store.Session:
    rows = [store.SetLog(weight=w, reps=r) for w, r in sets]
    if rir is not None:
        rows[-1].rir = rir
    return store.Session(id=sid, title="Workout", started_at=f"{day.isoformat()}T07:00:00+11:00", ended_at=f"{day.isoformat()}T08:00:00+11:00",
                         entries=[store.EntryLog(exercise=exercise, sets=rows)], **extra)


def routine(days: list[tuple[str, list[str], list[int]]]) -> store.Routine:
    return store.Routine(name="Mine", active=True, days=[store.RoutineDay(name=n, exercises=[store.PlanExercise(exercise=e, sets=3, reps="6-8") for e in exs],
                                                                          weekdays=wd) for n, exs, wd in days])


# -- 1. reps left -------------------------------------------------------------------------------------------------------

def test_reps_left_steer_the_next_weight_and_are_asked_for_now_and_then():
    doc = store.GymDoc()
    pe = store.PlanExercise(exercise="bench-press", sets=3, reps="6-8")
    doc.sessions = [sess("a", TODAY - timedelta(days=3), [(80, 8), (80, 8), (80, 8)], rir=3)]
    assert service.suggest(doc, pe)["why"] == "Every set at 80 reached 8 with 3 left in the tank: add 5."
    doc.sessions = [sess("a", TODAY - timedelta(days=3), [(80, 7), (80, 7), (80, 6)], rir=2)]
    out = service.suggest(doc, pe)
    assert out["weight"] == 82.5 and out["why"].startswith("2 left in the tank at 80: add 2.5")
    doc.sessions = [sess("a", TODAY - timedelta(days=3), [(80, 7), (80, 6), (80, 5)], rir=0)]
    assert "nothing left in the tank, so own it" in service.suggest(doc, pe)["why"]
    # Asked again only after RATE_EVERY_DAYS, and for at most three exercises a workout.
    assert smarter.ask_rir(doc, ["bench-press", "back-squat", "deadlift", "barbell-row", "overhead-press"], TODAY) == {"back-squat", "deadlift", "barbell-row"}
    doc.sessions = [sess("a", TODAY - timedelta(days=20), [(80, 8)], rir=2)]
    assert "bench-press" in smarter.ask_rir(doc, ["bench-press"], TODAY)


# -- 7. records at every rep count --------------------------------------------------------------------------------------

def test_records_at_8_and_12_reps_too():
    doc = store.GymDoc(sessions=[sess("a", TODAY - timedelta(days=9), [(100, 3), (85, 8), (70, 12)])])
    assert smarter.rep_records(doc, "bench-press") == {"1": 100.0, "3": 100.0, "5": 85.0, "8": 85.0, "10": 70.0, "12": 70.0}


# -- 2. plateau breaker ------------------------------------------------------------------------------------------------

def test_a_stalled_lift_gets_one_change_and_hears_how_it_went(client):
    doc = store.GymDoc(routines=[routine([("Push", ["bench-press"], [])])])
    for i, w in enumerate([80, 82.5, 85, 85, 85, 82.5]):
        doc.sessions.append(sess(f"s{i}", TODAY - timedelta(days=40 - i * 5), [(w, 6), (w, 6), (w, 6)]))
    store.save(doc)
    offer = client.get("/api/v1/gym/smart", headers=AUTH).json()["plateaus"]["offers"][0]
    assert offer["exercise"] == "bench-press" and offer["change"]["kind"] == "reps" and "5s: 4 to 6 reps a set" in offer["text"]
    client.post("/api/v1/gym/plateaus/bench-press", json={}, headers=AUTH)
    plan = client.get(f"/api/v1/gym/plan?routine={doc.routines[0].id}", headers=AUTH).json()["exercises"][0]
    assert plan["reps"] == "4-6" and plan["breaker"].startswith("Plateau breaker until 2026-12-25")
    doc = store.load()
    doc.sessions.append(sess("after", TODAY + timedelta(days=10), [(80, 10), (80, 10)]))
    store.save(doc)
    later = smarter.plateaus(doc, TODAY + timedelta(days=22))
    assert later["finished"][0]["outcome"] == "worked" and "it worked" in later["finished"][0]["text"]
    # What worked goes first next time.
    assert smarter._changes(doc, "bench-press", "6-8")[0]["kind"] == "reps"  # noqa: SLF001


def _flat_bench() -> store.GymDoc:
    doc = store.GymDoc(routines=[routine([("Push", ["bench-press"], [])])])
    for i in range(6):
        doc.sessions.append(sess(f"s{i}", TODAY - timedelta(days=40 - i * 5), [(80, 6)] * 3))
    return doc


def test_a_change_that_didnt_work_isnt_offered_again_next():
    doc = _flat_bench()
    first = smarter.start_breaker(doc, "bench-press", TODAY)
    for i in range(3):
        doc.sessions.append(sess(f"on{i}", TODAY + timedelta(days=3 + i * 6), [(75, 6)] * 3))
    later = smarter.plateaus(doc, TODAY + timedelta(days=22))
    assert later["finished"][0]["outcome"] == "didn't"
    assert first["change"]["kind"] == "reps" and later["offers"][0]["change"]["kind"] == "set"


def test_a_variation_is_judged_once_youre_back_on_the_lift():
    doc = _flat_bench()
    until = TODAY + timedelta(days=21)
    doc.plateaus = [{"exercise": "bench-press", "change": {"kind": "variation", "exercise": "incline-bench-press", "text": "Incline in its place"},
                     "start": TODAY.isoformat(), "until": until.isoformat(), "base": 96, "status": "trying"}]
    over = smarter.plateaus(doc, until + timedelta(days=1))
    assert over["finished"][0]["outcome"] is None and "show whether it helped" in over["finished"][0]["text"]
    assert over["offers"] == [], "nothing else is offered until it's known"
    assert store.GymDoc.model_validate(doc.model_dump()).plateaus[0]["outcome"] is None
    for i in range(2):
        doc.sessions.append(sess(f"back{i}", until + timedelta(days=2 + i * 3), [(75, 6)] * 3))
    assert smarter.plateaus(doc, until + timedelta(days=7))["finished"][0]["outcome"] is None
    better = doc.model_copy(deep=True)
    better.sessions.append(sess("best", until + timedelta(days=8), [(90, 6)] * 3))
    assert smarter.plateaus(better, until + timedelta(days=9))["finished"][0]["outcome"] == "worked"
    doc.sessions.append(sess("back2", until + timedelta(days=8), [(75, 6)] * 3))
    assert smarter.plateaus(doc, until + timedelta(days=9))["finished"][0]["outcome"] == "didn't"


def test_a_lighter_week_isnt_a_plateau():
    doc = store.GymDoc(routines=[routine([("Push", ["bench-press"], [])])])
    for i, w in enumerate([80, 82.5, 85, 87.5, 90, 92.5]):
        doc.sessions.append(sess(f"s{i}", TODAY - timedelta(days=45 - i * 5), [(w, 6)] * 3))
    for i in range(3):
        doc.sessions.append(sess(f"light{i}", TODAY - timedelta(days=9 - i * 3), [(70, 6)] * 2, deload=True))
    assert smarter.plateaus(doc, TODAY)["offers"] == []


def test_one_kept_as_failed_with_no_workout_is_put_right():
    doc = _flat_bench()
    doc.plateaus = [{"exercise": "bench-press", "change": {"kind": "set", "text": "one more working set"}, "start": "2026-11-26", "until": "2026-12-01",
                     "base": 96, "status": "done", "outcome": "didn't", "result": None}]
    assert "nothing to go by" in smarter.plateaus(doc, TODAY)["finished"][0]["text"]
    assert doc.plateaus[0]["outcome"] is None


def test_no_more_than_three_breakers_are_offered_or_tried_at_once():
    lifts = ["bench-press", "barbell-row", "back-squat", "deadlift", "overhead-press"]
    doc = store.GymDoc(routines=[routine([("All", lifts, [])])])
    for i in range(6):
        for ex in lifts:
            doc.sessions.append(sess(f"{ex}{i}", TODAY - timedelta(days=40 - i * 5), [(80, 6)] * 3, ex))
    assert len(smarter.plateaus(doc, TODAY)["offers"]) == 3
    for ex in lifts[:3]:
        smarter.start_breaker(doc, ex, TODAY)
    assert smarter.plateaus(doc, TODAY)["offers"] == []
    with pytest.raises(KeyError):
        smarter.start_breaker(doc, "deadlift", TODAY)


def test_a_long_list_of_breakers_is_cut_to_three_and_none_come_back(client):
    """12.72.3: 20 started the same day all showed, and would all have reported a result on the day they ended."""
    lifts = sorted(library.BUILTIN)[:20]
    change = {"kind": "reps", "reps": "4-6", "text": "5s"}
    one = {"change": change, "start": TODAY.isoformat(), "base": 100, "until": (TODAY + timedelta(days=21)).isoformat(), "status": "trying"}
    doc = store.GymDoc(routines=[routine([("All", lifts[:6], [])])], plateaus=[{**one, "exercise": ex} for ex in lifts])
    doc.plateaus.append({**one, "exercise": "my-gone"})
    store.save(doc)
    assert [p["exercise"] for p in client.get("/api/v1/gym/smart", headers=AUTH).json()["plateaus"]["trying"]] == lifts[:3]
    plan = client.get(f"/api/v1/gym/plan?routine={doc.routines[0].id}", headers=AUTH).json()["exercises"]
    assert sum(1 for e in plan if e.get("breaker")) == 3
    kept = store.load()
    assert len(kept.plateaus) == 21 and sum(p["status"] == "declined" for p in kept.plateaus) == 17
    later = smarter.plateaus(kept, TODAY + timedelta(days=22))
    assert len(later["finished"]) == 3 and later["trying"] == []


def test_a_breaker_after_others_ended_has_room():
    lifts = sorted(library.BUILTIN)[:4]
    one = {"change": {"kind": "set", "text": "one more working set"}, "base": 100, "status": "trying"}
    doc = store.GymDoc(plateaus=[{**one, "exercise": ex, "start": "2026-11-01", "until": "2026-11-22"} for ex in lifts[:3]])
    doc.plateaus.append({**one, "exercise": lifts[3], "start": TODAY.isoformat(), "until": (TODAY + timedelta(days=21)).isoformat()})
    assert smarter.plateaus(doc, TODAY)["trying"] == [doc.plateaus[3]]


def test_a_merge_takes_the_plateau_breaker_with_it():
    mine = store.CustomExercise(id="my-fly", name="Machine Fly", primary="chest", equipment="machine", kind="weight")
    doc = store.GymDoc(exercises=[mine])
    doc.plateaus = [{"exercise": "my-fly", "change": {"kind": "reps", "reps": "4-6", "text": "5s"}, "start": "2026-12-05", "base": 90,
                     "until": "2026-12-26", "status": "trying"}]
    tidy.merge(doc, "my-fly", "pec-deck")
    assert [p["exercise"] for p in doc.plateaus] == ["pec-deck"]


# -- 3. weak spots ----------------------------------------------------------------------------------------------------------

def test_weak_spots_name_the_gap_and_what_closes_it():
    doc = store.GymDoc(routines=[routine([("Push", ["bench-press"], [])])])
    for i in range(12):
        doc.sessions.append(sess(f"p{i}", TODAY - timedelta(days=i * 4), [(80, 8)] * 4, "bench-press"))
        doc.sessions.append(sess(f"o{i}", TODAY - timedelta(days=i * 4), [(40, 8)] * 3, "overhead-press"))
    for i in range(4):
        doc.sessions.append(sess(f"r{i}", TODAY - timedelta(days=i * 10), [(50, 8)] * 3, "barbell-row"))
    spots = {w["id"]: w for w in smarter.weak_spots(doc, TODAY)}
    assert "push-pull" in spots and "84 sets of chest, shoulders and triceps to 12" in spots["push-pull"]["text"] and spots["push-pull"]["fix"]
    assert "row" in spots   # a 58 kg row against a 101 kg bench


# -- 4. lift goals ----------------------------------------------------------------------------------------------------------

def test_a_lift_goal_with_its_pace(client):
    doc = store.GymDoc()
    for i, w in enumerate([90, 92.5, 95, 97.5]):
        doc.sessions.append(sess(f"s{i}", TODAY - timedelta(weeks=6 - i * 2), [(w, 1)]))
    store.save(doc)
    goals = client.put("/api/v1/gym/lift-goals", json=[{"exercise": "bench-press", "target": 110, "by": "2027-03-01"}], headers=AUTH).json()["goals"]
    g = goals[0]
    assert g["now"] == 97.5 and g["state"] == "on pace" and g["projected"] >= 110 and "On pace for" in g["text"]
    assert client.put("/api/v1/gym/lift-goals", json=[{"exercise": "nope", "target": 1, "by": "2027-01-01"}], headers=AUTH).status_code == 422
    assert "Goal 110 by 1 Mar: on pace." in smarter.goal_note(store.load(), "bench-press", TODAY)


# -- 5. gym and running ---------------------------------------------------------------------------------------------------

def test_a_leg_day_the_day_before_a_long_run(client, monkeypatch):
    from app.training import service as training

    doc = store.GymDoc(routines=[routine([("Legs", ["back-squat"], [5]), ("Push", ["bench-press"], [0])])])   # legs Saturday
    store.save(doc)
    monkeypatch.setattr(training, "race", lambda: object())
    monkeypatch.setattr(training, "build", lambda r, d, today: {"weeks": [{"sessions": [
        {"date": "2026-12-06", "kind": "long", "km": 18, "title": "Long run: 18 km"}, {"date": "2026-12-02", "kind": "easy", "km": 6, "title": "Easy"}]}]})
    run = client.get("/api/v1/gym/smart", headers=AUTH).json()["running"]
    c = run["clashes"][0]
    assert c["date"] == "2026-12-05" and "the day before your long run: 18 km" in c["text"] and c["move_to"] == "2026-12-04"
    client.post("/api/v1/gym/running/move", json={"date": c["date"], "to": c["move_to"], "day_index": c["day_index"]}, headers=AUTH)
    d = store.load()
    assert service.schedule(d, d.routines[0].id, date(2026, 12, 4))["today"] == 0 and service.schedule(d, d.routines[0].id, date(2026, 12, 5))["today"] is None


# -- 6. a missed workout -------------------------------------------------------------------------------------------------------

def test_a_missed_workout_done_today_moved_or_skipped(client):
    doc = store.GymDoc(routines=[routine([("Push", ["bench-press"], [3]), ("Pull", ["barbell-row"], [5]), ("Legs", ["back-squat"], [6])])])
    store.save(doc)   # Push was Thursday 3 Dec; today is Friday
    m = client.get("/api/v1/gym/smart", headers=AUTH).json()["missed"]
    assert m["name"] == "Push" and m["date"] == "2026-12-03" and "3 sets of chest" in m["impact"]
    assert client.post("/api/v1/gym/missed", json={"action": "shift"}, headers=AUTH).json()["text"].startswith("Moved back a day")
    d = store.load()
    rid = d.routines[0].id
    days = [service.schedule(d, rid, date(2026, 12, n))["today"] for n in (4, 5, 6, 7)]
    assert days == [0, None, 1, 2]   # Thursday's Push on Friday, Saturday's Pull on Sunday, Sunday's Legs on Monday
    assert client.get("/api/v1/gym/smart", headers=AUTH).json()["missed"] is None   # decided


# -- 8. soreness ----------------------------------------------------------------------------------------------------------------

def test_soreness_the_next_morning_gives_sore_muscles_longer(client):
    doc = store.GymDoc(sessions=[sess("y", TODAY - timedelta(days=1), [(80, 8), (80, 8)], "bench-press")])
    store.save(doc)
    due = client.get("/api/v1/gym/smart", headers=AUTH).json()["soreness"]
    assert due["muscles"] == ["chest"]
    client.post("/api/v1/gym/soreness", json={"levels": {"chest": "very"}}, headers=AUTH)
    assert client.get("/api/v1/gym/smart", headers=AUTH).json()["soreness"] is None
    d = store.load()
    d.soreness += [{"date": "2026-11-20", "session": "x", "muscle": "chest", "level": 2}, {"date": "2026-11-27", "session": "z", "muscle": "chest", "level": 2}]
    assert smarter.prone(d)["chest"] == 2.0 and smarter.recovery_factor(d, "chest") == 1.5 and smarter.recovery_factor(d, "back") == 1.0


# -- 9. SirisGym in Ask your life -------------------------------------------------------------------------------------------------

def test_ask_your_life_about_lifts(client):
    import asyncio

    from app.smart import askyourlife

    doc = store.GymDoc(sessions=[sess("m", date(2026, 3, 12), [(90, 5), (90, 5)]), sess("n", date(2026, 11, 20), [(100, 5)]),
                                 sess("q", date(2026, 11, 20), [(120, 5)], "back-squat")])
    store.save(doc)
    out = asyncio.run(askyourlife.answer(None, "What did I bench last March?", TODAY))
    assert out["answer"].startswith("Bench Press in March 2026: best set 90 kg × 5 on 12 Mar")
    out = asyncio.run(askyourlife.answer(None, "Sets for each muscle by month", TODAY))
    assert out["chart"]["points"][0]["label"] == "Chest"
    assert askyourlife.parse("Do I lift more after a good night's sleep?")["condition"] == {"series": "sleep_hours", "side": "high"}


# -- the brief learns from what you open -------------------------------------------------------------------------------------------

def test_the_brief_learns_names_from_what_you_open(client):
    from app.brief import news

    for title in ("Marvel Rivals season 5 is out now - IGN", "Marvel Rivals adds Blade - Polygon"):
        client.post("/api/v1/brief/news/opened", json={"title": title, "topic": "Gaming, Marvel, DC and celebrities", "source": "IGN"}, headers=AUTH)
    learned = client.get("/api/v1/brief/news/learned", headers=AUTH).json()
    assert learned["interests"] == ["marvel rivals"] and learned["opened"] == 2
    assert news.interests(news.learned(), "Gaming, Marvel, DC and celebrities", 2) == ["marvel rivals"]
    a = news.Story(title="Marvel Rivals tops the charts", url="https://x/1", source="S", published=None, topic="Gaming, Marvel, DC and celebrities")
    b = news.Story(title="Another game tops the charts", url="https://x/2", source="S", published=None, topic="Gaming, Marvel, DC and celebrities")
    ranked = news.rank([b, a], news.topics_from_note(None), set(), learn=news.learned())
    assert ranked[0].url == "https://x/1" and "marvel rivals" in ranked[0].matches
    assert client.post("/api/v1/brief/news/forget", json={"term": "Marvel Rivals"}, headers=AUTH).json()["interests"] == []


# -- effort: workouts scored the old way are asked about again, once ---------------------------------------------------------------

def test_workouts_scored_before_are_rescored_once():
    from app.gym import watch

    s = sess("a", TODAY - timedelta(days=20), [(80, 8)])
    s.entries[0].sets[0].at = "2026-11-14T07:05:00+11:00"
    s.effort = {"bench-press": {"effort": 4.7}}
    doc = store.GymDoc(sessions=[s])
    assert watch.pending(doc, TODAY.isoformat()) == [s]
    assert watch.keep(s, {"linked": True, "exercises": [{"id": "bench-press", "effort": 9.1, "method": 2, "usual_top": 131}]})
    assert watch.pending(doc, TODAY.isoformat()) == [] and s.effort["bench-press"]["effort"] == 9.1


def test_the_watchs_effort_basis_is_kept_and_the_workouts_still_load(tmp_path, monkeypatch) -> None:
    """12.15.1: effort_basis is a word ("expected"); saving it made every later load of gym.json fail."""
    from app.gym import store, watch

    monkeypatch.setenv("SIRISOS_GYM_PATH", str(tmp_path / "gym.json"))
    doc = store.load()
    s = store.Session(id="s1", title="Push", started_at="2026-12-04T07:00:00+11:00",
                      entries=[store.EntryLog(exercise="arnold-press", sets=[store.SetLog(weight=20, reps=10, done=True)])])
    doc.sessions.append(s)
    assert watch.keep(s, {"linked": True, "exercises": [{"id": "arnold-press", "effort": 7.2, "effort_basis": "expected", "method": 2}]})
    store.save(doc)
    again = store.load()
    assert again.sessions[0].effort["arnold-press"]["effort_basis"] == "expected" and again.sessions[0].effort["arnold-press"]["effort"] == 7.2
