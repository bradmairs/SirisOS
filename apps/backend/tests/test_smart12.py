"""SirisOS 12.12: nothing fails silently, things that repeat, what changed, smarter dinners, tasks that keep slipping,
something not right at home, getting sick, Home by where you are, and news that's more yours."""

from __future__ import annotations

import asyncio
import json
from datetime import date, datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from app.brief.service import zone
from app.entrypoint import app
from app.hub import service as hub_service
from app.hub.service import reset_hub
from tests.test_hub import AUTH, ENV

TODAY = date(2026, 12, 3)  # a Thursday


@pytest.fixture
def data(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_DATA_DIR", str(tmp_path))
    for env in ("TASKS", "BUDGET", "HISTORY", "REPEATS", "HOMEWATCH", "MEALS", "NEWS_LEARN", "BUDGET_ACTUALS"):
        monkeypatch.delenv(f"SIRISOS_{env}_PATH", raising=False)
    from app.tasks import service as tasks

    monkeypatch.setattr(tasks, "today", lambda: TODAY)
    return tmp_path


@pytest.fixture
def client(data, monkeypatch):
    state = {"watch": [], "where": None, "history": None}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/siris/hub/v1/home/watch":
            return httpx.Response(200, json={"sensors": state["watch"]})
        if path == "/siris/hub/v1/whereabouts":
            return httpx.Response(200, json=state["where"]) if state["where"] else httpx.Response(404)
        if path == "/siris/brain/note/history":
            return httpx.Response(200, json={"title": request.url.params["title"], "changes": [{"commit": "abc1234", "message": "siris: Brad edited Plex"}]})
        if path == "/siris/brain/note/restore":
            return httpx.Response(200, json={"title": json.loads(request.content)["title"], "action": "edited"})
        if path in ("/siris/hub/v1/presence", "/siris/hub/v1/forecast"):
            return httpx.Response(200, json={})
        if path == "/siris/hub/v1/calendar":
            return httpx.Response(200, json={"events": state.get("events", [])})
        return httpx.Response(404)

    monkeypatch.setattr(hub_service, "transport", httpx.MockTransport(handler))
    reset_hub(ENV)
    return TestClient(app), state


def _task(title, **kw):
    from app.tasks import service, store

    return service.add(store.Task(title=title, **kw))


# -- 10. tasks that keep slipping ----------------------------------------------------------------------------------------

def test_a_task_put_off_four_times_is_asked_about_and_triaged(client):
    c, _ = client
    from app.tasks import service

    t = _task("Call the dentist", due="2026-11-20")
    for d in ("2026-11-24", "2026-11-26", "2026-11-28", "2026-12-01"):
        service.snooze(f"sirisos:{t.id}", date.fromisoformat(d))
    old = _task("Sort the garage", due="2026-11-01")   # a month overdue
    _task("Fine", due="2026-12-02")
    items = c.get("/api/v1/tasks/slipping", headers=AUTH).json()["items"]
    assert [(i["title"], i["why"]) for i in items] == [("Call the dentist", "Put off 4 times"), ("Sort the garage", "4 weeks overdue")]
    assert items[0]["step"] == "Find the number for the dentist"
    r = c.post(f"/api/v1/tasks/sirisos:{t.id}/triage", json={"action": "smaller"}, headers=AUTH).json()
    assert r["text"] == "Today: Find the number for the dentist. Call the dentist moved to next week."
    r = c.post(f"/api/v1/tasks/sirisos:{old.id}/triage", json={"action": "drop"}, headers=AUTH).json()
    assert r["text"] == "Let go of Sort the garage"
    assert c.get("/api/v1/tasks/slipping", headers=AUTH).json()["items"] == []   # triaged: not asked again for 30 days
    assert c.post("/api/v1/tasks/siris:x/triage", json={"action": "today"}, headers=AUTH).status_code == 404


def test_slipping_tasks_notify_once_on_a_monday_morning(data):
    from app.smart import stale
    from app.tasks import store

    t = _task("Fix the gate", due="2026-11-01")
    monday = datetime(2026, 12, 7, 8, 5, tzinfo=zone())
    msgs = asyncio.run(stale.push_messages(None, monday))
    assert msgs[0]["title"] == "1 task keeps slipping" and msgs[0]["key"] == "stale-tasks:2026-W50"
    assert asyncio.run(stale.push_messages(None, monday - timedelta(days=1))) == []
    assert store.load().tasks[0].id == t.id


# -- 4. things that repeat ----------------------------------------------------------------------------------------------

def test_a_task_done_at_a_steady_gap_is_offered_as_a_repeating_one(client):
    c, _ = client
    from app.tasks import service, store

    for d in ("2026-08-01", "2026-09-19", "2026-11-06"):   # about every 7 weeks
        t = _task("Haircut", due=d)
        doc = store.load()
        next(x for x in doc.tasks if x.id == t.id).done_at = f"{d}T09:00:00+00:00"
        store.save(doc)
    items = c.get("/api/v1/tasks/repeats", headers=AUTH).json()["items"]
    assert items[0]["title"] == "Haircut" and items[0]["every_days"] == 49 and items[0]["gap"] == "7 weeks" and items[0]["next"] == "2026-12-25"
    made = c.post(f"/api/v1/tasks/repeats/{items[0]['id']}", json={}, headers=AUTH).json()
    assert "repeats every 7 weeks" in made["text"]
    t = next(x for x in store.load().tasks if x.repeat == "every")
    assert (t.every_days, t.due) == (49, "2026-12-25")
    assert c.get("/api/v1/tasks/repeats", headers=AUTH).json()["items"] == []   # made: not offered again
    asyncio.run(service._complete(None, f"sirisos:{t.id}"))  # noqa: SLF001
    assert next(x for x in store.load().tasks if x.id == t.id).due == "2027-02-12"   # 49 days on


def test_a_shop_visited_at_a_steady_gap_is_offered_and_can_be_dismissed(client):
    c, _ = client
    from app.budget import actuals

    doc = actuals.load()
    doc["transactions"] = [{"id": f"t{i}", "date": d, "amount": -45.0, "description": "JUST CUTS NORTHCOTE"}
                           for i, d in enumerate(("2026-08-10", "2026-09-28", "2026-11-15"))]
    actuals.save(doc)
    items = c.get("/api/v1/tasks/repeats", headers=AUTH).json()["items"]
    assert len(items) == 1 and items[0]["source"] == "bank" and "again" in items[0]["title"]
    c.delete(f"/api/v1/tasks/repeats/{items[0]['id']}", headers=AUTH)
    assert c.get("/api/v1/tasks/repeats", headers=AUTH).json()["items"] == []


# -- 7. what changed ---------------------------------------------------------------------------------------------------

def test_a_tasks_history_and_undo(client):
    c, _ = client
    from app.tasks import service, store

    t = _task("Book the vet", due="2026-12-03")
    service.update(f"sirisos:{t.id}", {"title": "Book the vet for Milo"})
    service.snooze(f"sirisos:{t.id}", date(2026, 12, 5))
    items = c.get("/api/v1/history", params={"ref": f"sirisos:{t.id}"}, headers=AUTH).json()["items"]
    assert [(i["field"], i["before"], i["after"], i["why"]) for i in items] == [
        ("due", "2026-12-03", "2026-12-05", "snoozed"), ("title", "Book the vet", "Book the vet for Milo", ""), ("added", None, "Book the vet", "")]
    assert items[0]["undoable"] and not items[2]["undoable"]
    r = c.post(f"/api/v1/history/{items[1]['id']}/undo", headers=AUTH).json()
    assert r["text"] == "Book the vet for Milo: title back to Book the vet"
    assert store.load().tasks[0].title == "Book the vet"
    assert c.post("/api/v1/history/nope/undo", headers=AUTH).status_code == 404


def test_a_budget_lines_history_and_undo(client):
    c, _ = client
    plan = {"income": [{"name": "Pay", "amount": 3000, "every": "fortnightly"}],
            "sections": {"expenses": [{"name": "Rent", "amount": 2000, "every": "monthly"}], "savings": [], "spending": []}}
    saved = c.put("/api/v1/budget", json=plan, headers=AUTH).json()
    rent = saved["sections"]["expenses"][0]
    saved["sections"]["expenses"][0] = {**rent, "amount": 2100}
    c.put("/api/v1/budget", json=saved, headers=AUTH)
    items = c.get("/api/v1/history", params={"kind": "budget"}, headers=AUTH).json()["items"]
    change = next(i for i in items if i["field"] == "amount")
    assert (change["label"], change["before"], change["after"]) == ("Rent", 2000, 2100)
    c.post(f"/api/v1/history/{change['id']}/undo", headers=AUTH)
    assert c.get("/api/v1/budget", headers=AUTH).json()["sections"]["expenses"][0]["amount"] == 2000


def test_a_siris_notes_history_and_putting_a_version_back(client):
    c, _ = client
    h = c.get("/api/v1/brain/note/history", params={"title": "Plex"}, headers=AUTH).json()
    assert h["changes"][0]["commit"] == "abc1234"
    assert c.post("/api/v1/brain/note/restore", json={"title": "Plex", "commit": "abc1234"}, headers=AUTH).json()["action"] == "edited"
    assert c.post("/api/v1/brain/note/restore", json={"title": "Plex", "commit": "nope"}, headers=AUTH).status_code == 422


# -- 12. something not right at home -----------------------------------------------------------------------------------

def _at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 11, day, hour, minute, tzinfo=zone())


def test_power_at_night_twice_the_usual_after_learning(data):
    from app.smart import homewatch

    doc = homewatch.load()
    power = lambda w: [{"kind": "power", "entity_id": "sensor.house_power", "name": "House power", "state": str(w), "unit": "W"}]  # noqa: E731
    for d in range(1, 9):   # a week of 2am at about 150 W
        doc, new = homewatch.check(power(150 + d), _at(d, 2), doc)
        assert new == []
    alerts = []
    for m in (0, 5, 10):
        doc, new = homewatch.check(power(700), _at(10, 2, m), doc)
        alerts += new
    assert [a["title"] for a in alerts] == ["Power's high tonight"] and "usually about 154 W" in alerts[0]["body"]
    # That's normal: it learns, and the same again doesn't alert.
    homewatch.json_store.write(homewatch._path(), doc)
    assert homewatch.normal(alerts[0]["key"])
    doc = homewatch.load()
    for m in (0, 5, 10):
        doc, new = homewatch.check(power(700), _at(11, 2, m), doc)
        assert new == []


def test_a_freezer_warming_a_door_left_open_a_leak_and_a_sensor_gone_quiet(data):
    from app.smart import homewatch

    doc = homewatch.load()
    freezer = lambda t: {"kind": "cold", "entity_id": "sensor.freezer", "name": "Freezer", "state": str(t)}  # noqa: E731
    for i in range(30):
        doc, _ = homewatch.check([freezer(-18)], _at(1, 0) + timedelta(minutes=5 * i), doc)
    got = []
    for i in range(3):
        doc, new = homewatch.check([freezer(-10)], _at(2, 9, 5 * i), doc)
        got += new
    assert [a["title"] for a in got] == ["Freezer is warming up"]
    door = lambda s, changed=None: {"kind": "door", "entity_id": "binary_sensor.back_door", "name": "Back door", "state": s, "changed": changed}  # noqa: E731
    for d in range(5, 11):   # opened for a few minutes each day
        doc, _ = homewatch.check([door("on", _at(d, 8).isoformat())], _at(d, 8, 3), doc)
        doc, _ = homewatch.check([door("off")], _at(d, 8, 4), doc)
    doc, new = homewatch.check([door("on", _at(12, 8).isoformat())], _at(12, 8, 30), doc)
    assert new and new[0]["title"] == "Back door is still open"
    doc, new = homewatch.check([{"kind": "leak", "entity_id": "binary_sensor.laundry", "name": "Laundry", "state": "on"}], _at(12, 9), doc)
    assert new[0]["urgent"] and new[0]["title"] == "Water at Laundry"
    doc, _ = homewatch.check([{"kind": "power", "entity_id": "sensor.solar", "name": "Solar", "state": "unavailable"}], _at(13, 0), doc)
    doc, new = homewatch.check([{"kind": "power", "entity_id": "sensor.solar", "name": "Solar", "state": "unavailable"}], _at(13, 7), doc)
    assert new[0]["title"] == "Solar has gone quiet"


def test_home_watch_reads_sirisai_every_five_minutes_and_shows_alerts(client):
    c, state = client
    from app.smart import homewatch

    state["watch"] = [{"kind": "leak", "entity_id": "binary_sensor.laundry", "name": "Laundry", "state": "on"}]
    msgs = asyncio.run(homewatch.push_messages(hub_service.get_hub(), _at(12, 9)))
    assert msgs[0]["urgency"] == "high" and msgs[0]["topic"] == "home"
    assert asyncio.run(homewatch.push_messages(hub_service.get_hub(), _at(12, 9, 2))) == []   # not again inside five minutes
    o = c.get("/api/v1/home/watch", headers=AUTH).json()
    assert o["alerts"][0]["title"] == "Water at Laundry" and o["watching"] == 1


# -- 13 and 15: getting sick, Home by where you are --------------------------------------------------------------------

def test_where_you_are_becomes_a_place(client, monkeypatch):
    from app.smart import where

    assert where.place({"zone": "Anytime Fitness Northcote"}) == "gym"
    assert where.place({"zone": "GVW Shepparton"}) == "work"
    assert where.place({"zone": "home", "driving": True}) == "driving"
    assert where.place({"zone": "home"}) == "home"
    assert where.place({"zone": "Mum's"}) == "out"
    assert where.place({"zone": None}) is None and where.place({"guest_mode": True, "zone": "home"}) is None
    monkeypatch.setenv("SIRISOS_GYM_ZONES", "Clubhouse")
    assert where.place({"zone": "clubhouse"}) == "gym"
    c, state = client
    state["where"] = {"zone": "Gym", "driving": False, "since": "2026-12-03T07:00:00+00:00"}
    ctx = c.get("/api/v1/home/context", headers=AUTH).json()
    assert ctx["where"]["place"] == "gym" and ctx["where"]["lead"][0] == "here"
    state["where"] = None
    assert c.get("/api/v1/home/context", headers=AUTH).json()["where"] is None   # an older SirisAI: by the time of day


def test_the_workout_ready_card_goes_once_its_finished_in_setstra(client, monkeypatch, tmp_path):
    """Brad, 2026-12-23: "Once a workout has been completed in My SETSTRA, remove that workout ready card"."""
    from tests.test_gym_setstra import SYNC, workout

    monkeypatch.setenv("SIRISOS_GYM_PATH", str(tmp_path / "gym.json"))
    c, state = client
    state["where"] = {"zone": "Gym", "driving": False, "since": None}

    def done() -> bool:
        return c.get("/api/v1/home/context", headers=AUTH).json()["where"]["workout_done"]

    now = datetime.now(zone())
    old = workout("w0", (now.date() - timedelta(days=2)).isoformat())
    assert c.post(SYNC, headers=AUTH, json={"sessions": [old]}).status_code == 200
    assert done() is False  # the last workout doesn't count for today's
    today = {**workout("w1", now.date().isoformat()), "started_at": now.isoformat(), "ended_at": now.isoformat()}
    assert c.post(SYNC, headers=AUTH, json={"sessions": [today]}).status_code == 200
    assert done() is True
    state["where"] = {"zone": "home", "driving": False}
    assert done() is False  # only asked of the gym


def test_a_workout_over_midnight_still_counts_when_its_finished(monkeypatch, tmp_path):
    from app.gym import store
    from app.smart import where

    monkeypatch.setenv("SIRISOS_GYM_PATH", str(tmp_path / "gym.json"))
    doc = store.load()
    doc.sessions = [store.Session(id="late", started_at="2026-12-02T23:10:00+11:00", ended_at="2026-12-03T00:20:00+11:00")]
    store.save(doc)
    at = lambda h, m: datetime(2026, 12, 3, h, m, tzinfo=zone())  # noqa: E731
    assert where.workout_done(at(0, 40)) is True
    assert where.workout_done(at(17, 0)) is False  # that evening's is another workout


def test_the_zones_you_pick_are_the_gym_and_work(client, monkeypatch, tmp_path):
    """12.31: Brad's Home Assistant zones didn't match the name rules, so he picks them (SirisAI 4.45 lists them)."""
    from app.smart import where

    monkeypatch.setenv("SIRISOS_WHERE_ZONES_PATH", str(tmp_path / "where-zones.json"))
    assert where.place({"zone": "Snap Shepp"}) == "out"
    c, state = client
    state["where"] = {"zone": "Snap Shepp", "driving": False, "zones": ["Snap Shepp", "Head Office", "Mum's"]}
    got = c.get("/api/v1/home/where", headers=AUTH).json()
    assert got["zones"] == ["Head Office", "Mum's", "Snap Shepp"] and got["place"] == "out" and got["gym"] == []
    saved = c.put("/api/v1/home/where", headers=AUTH, json={"gym": ["Snap Shepp"], "work": ["Head Office", "Snap Shepp"]}).json()
    assert saved == {"gym": ["Snap Shepp"], "work": ["Head Office"]}   # a zone is one or the other
    assert where.place({"zone": "snap shepp"}) == "gym" and where.place({"zone": "Head Office"}) == "work"
    assert c.get("/api/v1/home/context", headers=AUTH).json()["where"]["place"] == "gym"
    assert c.put("/api/v1/home/where", json={"gym": []}).status_code == 401


def test_getting_sick_plans_the_day_like_a_low_readiness_one():
    from app.assist import dayplan

    tasks = [{"id": "a", "title": "Write report", "area": "work"}, {"id": "b", "title": "Draft design notes", "area": "work"}]
    low = dayplan.plan(tasks, [], 8 * 60, work=(480, 990), end=1200, readiness=35)
    assert len([b for b in low["blocks"] if b["kind"] == "deep"]) == 1 and "Low readiness" in low["left"][0]["why"]


# -- 8. smarter dinners ------------------------------------------------------------------------------------------------

def test_dinners_avoid_repeats_go_quick_on_busy_nights_and_share_ingredients():
    from app.meals import suggest

    dishes = [
        {"title": "Lasagne", "times": 9, "time": "1 hour 30 minutes", "ingredients": ["mince", "pasta sheets"]},
        {"title": "Chicken stir-fry", "times": 4, "ingredients": ["chicken", "broccoli"]},
        {"title": "Tacos", "times": 6, "ingredients": ["mince", "tortillas"]},
        {"title": "Roast lamb", "times": 3, "time": "2 hours", "ingredients": ["lamb"]},
    ]
    recent = {"tacos": "2026-11-28"}   # had last week
    picks = suggest.pick(dishes, ["2026-12-03", "2026-12-04"], {"2026-12-04"}, recent, [], set(), TODAY)
    assert picks[0]["title"] == "Lasagne"
    assert picks[1]["title"] == "Chicken stir-fry" and picks[1]["quick"] and "busy evening" in picks[1]["why"]   # tacos are too soon
    tz = zone()
    busy = suggest.busy_nights([{"start": "2026-12-05T18:00:00+11:00", "end": "2026-12-05T19:30:00+11:00"},
                                {"start": "2026-12-06T09:00:00+11:00", "end": "2026-12-06T10:00:00+11:00"}], TODAY, 7, tz)
    assert busy == {"2026-12-05"}
    assert suggest._minutes("PT45M") == 45 and suggest._minutes("1 hour 15 minutes") == 75 and suggest.quick({"title": "Beef tacos"})


# -- 1. nothing fails silently ------------------------------------------------------------------------------------------

def test_a_failing_reminder_shows_on_the_jobs_page_with_its_error(data, monkeypatch):
    from app import jobs
    from app.push import notifier

    monkeypatch.setattr(notifier, "enabled", lambda: True)

    with notifier._source("fuel"):  # noqa: SLF001
        raise RuntimeError("Fair Fuel turned down the key")
    fuel = next(j for j in jobs.jobs() if j["id"] == "reminder-fuel")
    assert fuel["state"] == "failing" and "turned down the key" in fuel["last_error"]["error"] and fuel["label"] == "Reminder: Fuel on the way"
    with notifier._source("fuel"):  # noqa: SLF001
        pass
    assert next(j for j in jobs.jobs() if j["id"] == "reminder-fuel")["state"] == "ok"


def test_the_notification_log_says_what_happened_and_why(client, monkeypatch):
    c, _ = client
    from app.push import smart

    now = datetime(2026, 12, 3, 10, 0, tzinfo=timezone.utc)
    doc = smart.load()
    smart._titles(doc, [{"key": "fuel:2026-12-02", "title": "Fuel on the way: BP Wallan"}])  # noqa: SLF001
    smart._log(doc, "fuel:2026-12-02", "pushed", now - timedelta(hours=2))  # noqa: SLF001
    smart._log(doc, "fuel:2026-12-02", "opened", now - timedelta(hours=1))  # noqa: SLF001
    smart._log(doc, "bins:2026-12-02", "seen", now)  # noqa: SLF001
    smart.save(doc)
    items = smart.log_view(now)
    assert [(i["label"], i["outcome"]) for i in items] == [("Bin night", "Not sent: you'd seen it in the app"), ("Fuel on the way", "Opened")]
    assert items[1]["title"] == "Fuel on the way: BP Wallan" and [s["what"] for s in items[1]["steps"]] == ["pushed", "opened"]
    monkeypatch.setattr("app.push.api._now", lambda: now)
    assert len(c.get("/api/v1/push/log", headers=AUTH).json()["items"]) == 2


# -- news --------------------------------------------------------------------------------------------------------------

PREFS = """# Daily Briefing Preferences

## Topics, in order
1. AI and emerging technology
2. Self-hosting and [[Home Lab|home lab]]
3. Gaming, Marvel, DC and celebrities ([[Video Games]], [[TV and Movies]])
"""


def test_news_topics_take_specifics_from_siris_and_mix_the_fun_ones(data):
    from app.brief import news

    topics = news.topics_from_note(PREFS)
    assert [t.name for t in topics] == ["AI and emerging technology", "Self-hosting and home lab", "Gaming, Marvel, DC and celebrities"]
    assert topics[1].links == ["Home Lab"] and [label for label, _ in topics[2].parts] == ["Games", "Marvel", "DC", "Celebrities"]
    assert news.specifics(["Runs [[Plex]] and [[Home Assistant]] on [[Unraid]]; [[Plex]] again. [[Brad Mairs]] [[2026-11-03]]"]) == \
        ["Plex", "Home Assistant", "Unraid"]
    assert news.with_specifics("homelab", ["Plex"]) == '(homelab) OR "Plex"'
    stories = []
    for part, n in (("Games", 3), ("Marvel", 3), ("DC", 1), ("Celebrities", 2)):
        for i in range(n):
            s = news.Story(title=f"{part} story {i}", url=f"https://x/{part}{i}", source="S", published=None, topic=topics[2].name)
            s.part = part
            stories.append(s)
    groups = news.pick(news.rank(stories, topics, set()), topics)
    titles = [s["title"] for s in groups[0]["stories"]]
    assert len(titles) == 4 and {t.split()[0] for t in titles} == {"Games", "Marvel", "DC", "Celebrities"}   # one of each


def test_news_learns_from_what_you_open(client):
    c, _ = client
    from app.brief import news

    topics = news.topics_from_note(PREFS)
    a = news.Story(title="Proxmox 9 lands", url="https://x/1", source="The Register", published=None, topic=topics[1].name)
    b = news.Story(title="Docker update", url="https://x/2", source="Blog", published=None, topic=topics[1].name)
    vocab = {"proxmox", "docker"}
    first = news.rank([a, b], topics, vocab)
    assert first[0].score == first[1].score   # nothing opened yet: a tie
    for _ in range(3):
        assert c.post("/api/v1/brief/news/opened", json={"title": "x", "topic": topics[1].name, "source": "The Register", "matches": ["proxmox"]},
                      headers=AUTH).status_code == 200
    again = news.rank([a, b], topics, vocab, learn=news.learned())
    assert again[0].title == "Proxmox 9 lands"


def test_sirisgym_suggests_rest_only_when_getting_sick_is_likely():
    from app.gym import api as gym_api

    assert gym_api._sick({"level": "likely", "today": ["resting heart rate up", "HRV down"]}) == ["resting heart rate up", "HRV down"]  # noqa: SLF001
    assert gym_api._sick({"level": "early", "today": ["HRV down"]}) is None  # noqa: SLF001
    assert gym_api._sick(None) is None  # noqa: SLF001
