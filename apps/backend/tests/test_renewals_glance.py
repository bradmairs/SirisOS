"""9.4: documents and renewals, the iPhone widget's glance, habits in what helps and the review."""

from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.entrypoint import app
from app.mind import service as mind
from app.renewals import service as renewals
from tests.test_hub import AUTH


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_DATA_DIR", str(tmp_path))
    for env in ("SIRISOS_RENEWALS_PATH", "SIRISOS_GLANCE_PATH", "SIRISOS_MIND_PATH", "SIRISOS_GYM_PATH", "SIRISOS_TASKS_PATH", "SIRISOS_PLANTS_PATH", "SIRISOS_BINS_PATH"):
        monkeypatch.delenv(env, raising=False)
    return TestClient(app, headers=AUTH)


def test_renewals_soonest_first_with_reminders(client):
    t = renewals.today()
    client.post("/api/v1/renewals", json={"name": "Passport", "kind": "passport", "expires": (t + timedelta(days=200)).isoformat()})
    r = client.post("/api/v1/renewals", json={"name": "Car rego", "kind": "rego", "expires": (t + timedelta(days=30)).isoformat()}).json()["renewals"]
    assert [(x["name"], x["days_left"], x["state"]) for x in r] == [("Car rego", 30, "soon"), ("Passport", 200, "fine")]
    morning = datetime.combine(t, datetime.min.time()).replace(hour=9, minute=5)
    [m] = renewals.push_messages(morning)
    assert m["title"].startswith("Car rego expires in 30 days") and m["url"] == "/life"
    assert renewals.push_messages(morning.replace(hour=8)) == []
    rego = r[0]["id"]
    r = client.patch(f"/api/v1/renewals/{rego}", json={"expires": (t + timedelta(days=395)).isoformat()}).json()["renewals"]
    assert r[0]["name"] == "Passport" and renewals.push_messages(morning) == []
    assert client.delete(f"/api/v1/renewals/{rego}").status_code == 200
    assert client.delete(f"/api/v1/renewals/{rego}").status_code == 404
    assert client.post("/api/v1/renewals", json={"name": "X", "expires": "soon"}).status_code == 422


def test_the_glance_opens_only_with_its_key(client, monkeypatch):
    plain = TestClient(app)
    assert plain.get("/api/v1/glance?key=nope").status_code == 401
    assert plain.post("/api/v1/glance/key").status_code == 401  # making a key needs you signed in
    assert client.get("/api/v1/glance/key").json()["set"] is False
    key = client.post("/api/v1/glance/key").json()["key"]
    t = renewals.today()
    renewals.add("Medicare card", "medicare", (t + timedelta(days=12)).isoformat())
    mind.add_habit("Stretch")
    from app.gym import api as gym_api
    import time
    monkeypatch.setitem(gym_api.rest_info, "until", time.time() + 60)
    monkeypatch.setitem(gym_api.rest_info, "next", "Bench, set 2")
    g = plain.get(f"/api/v1/glance?key={key}").json()
    assert g["renewal"] == {"name": "Medicare card", "days_left": 12}
    assert g["habits"] == {"done": 0, "of": 1, "left": ["Stretch"]}
    assert g["rest"]["next"] == "Bench, set 2"
    assert "tasks" in g and "readiness" in g and "event" in g
    assert plain.get("/api/v1/glance?key=glance_wrong").status_code == 401
    client.delete("/api/v1/glance/key")
    assert plain.get(f"/api/v1/glance?key={key}").status_code == 401


def test_habits_in_what_helps_and_the_review(client):
    t = mind.today()
    mind.add_habit("Stretch")
    doc = mind.load()
    h = doc["habits"][0]
    h["created"] = (t - timedelta(days=19)).isoformat()
    h["done"] = [(t - timedelta(days=i)).isoformat() for i in range(20) if i % 2 == 0]
    mind.save(doc)
    rows = [{"date": (t - timedelta(days=i)).isoformat(), "valence": 0.5 if i % 2 == 0 else -0.1} for i in range(20)]
    texts = [p["text"] for p in mind.patterns(rows, mind.load()["habits"])]
    assert "Your mood is better on days you ticked “Stretch” than on days you didn't." in texts

    monday = t - timedelta(days=t.weekday())
    days = [{"date": (monday - timedelta(days=7 - i)).isoformat(), "metrics": {"mood_valence": 0.1, "mindful_minutes": 5}} for i in range(7)]
    days += [{"date": (monday + timedelta(days=i)).isoformat(), "metrics": {"mood_valence": 0.5, "mindful_minutes": 10}} for i in range(t.weekday() + 1)]
    w = mind.week(days, monday, t)
    assert w["mood"] == 0.5 and w["mood_before"] == 0.1 and w["word"] == "Pleasant"
    assert w["mindful_minutes"] == 10 * (t.weekday() + 1) and w["mindful_before"] == 35
    assert w["habits"][0]["name"] == "Stretch" and w["habits"][0]["of"] == t.weekday() + 1


def test_the_apps_widgets_read_the_glance_signed_in_with_its_goals(client, monkeypatch):
    """12.49: the iPhone app's own widgets, signed in as the device, with no widget key."""
    assert TestClient(app).get("/api/v1/glance/app").status_code == 401
    from app.goals import service as goals

    async def overview(hub, year=None, today=None):
        g = {"unit": "", "today_logged": None, "per": None}
        return {"goals": [
            {**g, "id": "a", "title": "Read 12 books", "target": 12, "value": 9, "percent": 75, "state": "on_track"},
            {**g, "id": "b", "title": "Meditate 5 days a week", "target": 5, "value": 4.2, "percent": 84, "state": "behind",
             "unit": "days a week", "per": "week", "today_logged": 0},
            {**g, "id": "c", "title": "Get chartered", "target": None, "value": None, "percent": None, "state": "open"},
            {**g, "id": "d", "title": "Run 1,000 km", "target": 1000, "value": 1000, "percent": 100, "state": "done", "done": True},
        ]}
    monkeypatch.setattr(goals, "overview", overview)
    g = client.get("/api/v1/glance/app").json()
    assert [x["id"] for x in g["goals"]] == ["b", "a"]
    assert g["goals"][0] == {"id": "b", "title": "Meditate 5 days a week", "value": 4.2, "target": 5, "unit": "days a week",
                             "percent": 84, "state": "behind", "per": "week", "today_logged": 0}
    assert "tasks" in g and "habits" in g and "event" in g and "readiness" in g and "at" in g


def test_the_apps_widgets_get_a_week_of_health_the_agenda_habits_and_the_gym_week(client, monkeypatch):
    """12.50: the series the app's Sleep, Activity, Agenda, Habits and SirisGym widgets draw."""
    from app.brief.service import zone
    from app.calendar import service as calendar
    from app.hub import sirisai_api
    from datetime import datetime

    today = datetime.now(zone()).date()
    real_get = sirisai_api.get

    async def fake_get(hub, path, params=None, **kw):
        if path == "/siris/hub/v1/health/days":
            return {"days": [{"date": (today - timedelta(days=1)).isoformat(), "metrics": {"steps": 9120, "sleep_hours": 7.4}},
                             {"date": today.isoformat(), "metrics": {"steps": 3200, "exercise_minutes": 12}}]}
        return await real_get(hub, path, params=params, **kw)
    monkeypatch.setattr(sirisai_api, "get", fake_get)

    later = datetime.now(zone()).replace(hour=23, minute=0, second=0, microsecond=0)

    async def events(hub, start, end):
        return {"events": [{"summary": "Late call", "start": later.isoformat(), "end": later.replace(minute=30).isoformat()},
                           {"summary": "All day", "start": today.isoformat()}]}
    monkeypatch.setattr(calendar, "events", events)
    mind.add_habit("Stretch")
    g = client.get("/api/v1/glance/app").json()
    assert len(g["days"]) == 7 and g["days"][-1]["date"] == today.isoformat()
    assert g["days"][-1]["steps"] == 3200 and g["days"][-1]["exercise_minutes"] == 12 and g["days"][-1]["sleep_hours"] is None
    assert g["days"][-2]["sleep_hours"] == 7.4
    if later > datetime.now(zone()):
        assert [e["title"] for e in g["agenda"]] == ["Late call"]
    assert g["habit_list"] == [{"name": "Stretch", "done": False, "streak": 0}]
    assert len(g["gym_week"]["days"]) == 7 and g["gym_week"]["today"] == today.weekday()
    assert g["sleep_goal"] == 8


def test_the_apps_widgets_get_tasks_energy_plants_and_bins(client, monkeypatch, tmp_path):
    """The Tasks, Energy, Plants and Bin night widgets: ids to act on, and nothing made up when a part has nothing."""
    from app.brief.service import zone
    from app.health import service as health
    from app.household import bins
    from app.plants import service as plants
    from app.tasks import service as tasks, store

    asked = []

    async def overview(hub, on=None):
        asked.append(1)
        return {"readiness": {"score": 74, "band": "good", "drivers": []}, "strain": None,
                "energy": {"now": 58, "start": 80, "band": "Steady", "summary": "Enough for your planned workout.", "wake": "06:40",
                           "timeline": [{"time": "06:40", "value": 80}, {"time": "12:00", "value": 58}]}}
    monkeypatch.setattr(health, "overview", overview)

    g = client.get("/api/v1/glance/app").json()
    assert g["task_list"] == [] and g["bins"] is None and g["plants"] == {"of": 0, "due": [], "next": None}
    assert g["energy"] == {"now": 58, "start": 80, "band": "Steady", "summary": "Enough for your planned workout.",
                           "timeline": [{"time": "06:40", "value": 80}, {"time": "12:00", "value": 58}]}
    assert g["readiness"] == {"score": 74, "band": "good"} and len(asked) == 1  # both from one ask

    today = tasks.today()
    store.save(store.TasksDocument(tasks=[
        store.Task(id="later", title="Someday", due=None, area="personal"),
        store.Task(id="now", title="Post the parcel", due=today.isoformat(), time="09:00", area="personal"),
        store.Task(id="late", title="Pay rego", due=(today - timedelta(days=2)).isoformat(), area="personal"),
        store.Task(id="done", title="Done one", due=today.isoformat(), done_at="2026-01-01T00:00:00+00:00", area="personal"),
    ]))
    plants.save(plants.Document(plants=[
        plants.Plant(id="fern", name="Fern", place="inside", every_days=3, last_watered=(today - timedelta(days=5)).isoformat()),
        plants.Plant(id="cactus", name="Cactus", place="inside", every_days=20, last_watered=today.isoformat()),
    ]))
    local = datetime.now(zone()).date()
    bins.save([{"kind": "rubbish", "every_weeks": 1, "first": (local + timedelta(days=1)).isoformat()},
               {"kind": "recycling", "every_weeks": 2, "first": (local + timedelta(days=1)).isoformat()}])
    g = client.get("/api/v1/glance/app").json()
    assert g["task_list"] == [
        {"id": "sirisos:late", "title": "Pay rego", "due": (today - timedelta(days=2)).isoformat(), "time": None, "group": "overdue"},
        {"id": "sirisos:now", "title": "Post the parcel", "due": today.isoformat(), "time": "09:00", "group": "today"}]
    assert g["plants"] == {"of": 2, "due": [{"id": "fern", "name": "Fern", "late": 2}], "next": {"name": "Cactus", "days": 20}}
    assert g["bins"] == {"date": (local + timedelta(days=1)).isoformat(), "days": 1, "kinds": ["rubbish", "recycling"],
                         "text": "Rubbish and recycling"}

    # The widget's own feed, and Scriptable's, stay as they were for older apps.
    key = client.post("/api/v1/glance/key").json()["key"]
    assert not {"energy", "task_list", "plants", "bins"} & set(client.get(f"/api/v1/glance?key={key}").json())
    # Ticking and watering from a widget: the ids it was given work.
    assert client.post("/api/v1/tasks/many", json={"ids": ["sirisos:late"], "action": "done"}).status_code == 200
    assert client.post("/api/v1/plants/watered", json={"ids": ["fern"]}).status_code == 200
    g = client.get("/api/v1/glance/app").json()
    assert [t["id"] for t in g["task_list"]] == ["sirisos:now"] and g["plants"]["due"] == []
