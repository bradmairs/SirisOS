"""12.22: the contract with the SirisOS iPhone and Apple Watch apps (bradmairs/SirisOS---Apple).

The apps are built and shipped separately (TestFlight), so a phone can run an older app than the server. These
tests walk through what the app does, sending exactly what it sends and checking every field it reads. If one
fails, a change here would break the app: keep the old shape, or add the new one alongside, raise
APP_MIN_VERSION only once the app no longer needs it, and note it in docs/apple-app.md. Don't just edit the test.
The app's side is Packages/SirisKit in SirisOS-Apple (GymModels.swift, APIClient.swift).
"""

from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.devices import service as devices
from app.entrypoint import app
from app.security import service as security
from app.tasks import service as tasks
from tests.test_hub import AUTH

# Each route the app calls. Removing or renaming one breaks phones that haven't updated.
APP_ROUTES = [
    ("POST", "/api/v1/devices/claim"),
    ("POST", "/api/v1/devices/session"),
    ("GET", "/api/v1/gym"),
    ("GET", "/api/v1/gym/plan"),
    ("POST", "/api/v1/health/import/app"),
    ("PUT", "/api/v1/push/app"),
    ("DELETE", "/api/v1/push/app"),
    ("GET", "/api/v1/push/app/collect"),
    ("POST", "/api/v1/push/act"),
    ("POST", "/api/v1/push/active"),
    ("POST", "/api/v1/gym/sessions"),
    ("GET", "/api/v1/gym/active"),
    ("PUT", "/api/v1/gym/active"),
    ("DELETE", "/api/v1/gym/active"),
    ("PUT", "/api/v1/gym/active/vitals"),
    ("GET", "/api/v1/updates"),
    ("POST", "/api/v1/mind/unlock/device"),
    ("GET", "/api/v1/trails/apple-photos"),
    ("POST", "/api/v1/trails/{walk_id}/photos"),
    ("GET", "/api/v1/tax/car"),  # app 0.13.0: "Log a work trip" and "Car receipt" from the Home Screen
    ("POST", "/api/v1/tax/car/trips"),
    ("POST", "/api/v1/tax/car/expenses/read"),
    ("GET", "/api/v1/work/tracker"),  # 12.38: the Now tracker's Live Activity, quick action and Siri
    ("POST", "/api/v1/work/tracker/start"),
    ("POST", "/api/v1/work/tracker/pause"),
    ("POST", "/api/v1/work/tracker/resume"),
    ("POST", "/api/v1/work/tracker/stop"),
    ("POST", "/api/v1/work/tracker/keep"),
    ("GET", "/api/v1/tasks"),  # app 0.21: its own Tasks screen
    ("POST", "/api/v1/tasks"),
    ("POST", "/api/v1/tasks/many"),
    ("PATCH", "/api/v1/tasks/{task_id}"),
    ("POST", "/api/v1/changes/{change_id}/undo"),
    ("GET", "/api/v1/car"),  # app 0.21: a fill-up from the widget or Siri
    ("POST", "/api/v1/car/fills"),
    ("GET", "/api/v1/glance/app"),  # 12.49: the Home Screen and Lock Screen widgets
    ("POST", "/api/v1/plants/watered"),  # app 0.25: the Plants widget's Watered
    ("POST", "/api/v1/health/rested"),  # app 0.25: the How rested widget
    ("GET", "/api/v1/health"),  # app 0.26: its own Health screen
    ("GET", "/api/v1/changes"),  # app 0.26: shake to undo
    ("POST", "/api/v1/tasks/reminders/sync"),  # app 0.28: Apple Reminders is the task list
    ("POST", "/api/v1/tasks/reminders/lost"),
    ("GET", "/api/v1/photo-receipts/phone"),  # app 0.29: receipts from Apple Photos (test_photo_receipts.py walks through it)
    ("POST", "/api/v1/photo-receipts"),
    ("POST", "/api/v1/photo-receipts/gone"),
    ("POST", "/api/v1/photo-receipts/{item_id}/leave"),
    ("GET", "/api/v1/watch"),  # app 0.31: the Watch's screens and face, through the iPhone (test_watch.py walks through it)
    ("POST", "/api/v1/watch/log"),
    ("POST", "/api/v1/watch/ask"),
    ("GET", "/api/v1/watch/ask/{ask_id}"),
    ("POST", "/api/v1/watch/ask/{ask_id}/answer"),
]


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_DEVICES_PATH", str(tmp_path / "devices.json"))
    monkeypatch.setenv("SIRISOS_GYM_PATH", str(tmp_path / "gym.json"))
    monkeypatch.setattr(tasks, "today", lambda: date(2026, 12, 1))
    devices.reset()
    security.reset()
    yield TestClient(app)
    devices.reset()
    security.reset()


def test_every_route_the_app_calls_is_still_here():
    have = {(method.upper(), path) for path, methods in app.openapi()["paths"].items() for method in methods}
    missing = [route for route in APP_ROUTES if route not in have]
    assert not missing, f"The iPhone app calls these: {missing}"


def _keys(obj: dict, *names: str) -> None:
    missing = [n for n in names if n not in obj]
    assert not missing, f"the app reads {missing} from {sorted(obj)}"


def test_the_app_pairs_signs_in_plans_and_saves_a_workout(client):
    code = client.post("/api/v1/devices/pair", headers=AUTH).json()["code"]

    # APIClient.pair: {code, name, platform, app_version} -> ClaimResponse
    claim = client.post("/api/v1/devices/claim", json={"code": code, "name": "iPhone", "platform": "ios", "app_version": "0.1.0"}).json()
    _keys(claim, "device", "key", "access_token", "expires_in", "server_version", "app_min_version")
    _keys(claim["device"], "id", "name")

    # APIClient.session: {key, app_version} -> SessionToken
    s = client.post("/api/v1/devices/session", json={"key": claim["key"], "app_version": "0.1.0"}).json()
    _keys(s, "access_token", "expires_in", "server_version", "app_min_version")
    bearer = {"Authorization": f"Bearer {s['access_token']}"}

    # GymOverview, after a routine is chosen on the web
    routine = client.post("/api/v1/gym/routines", headers=AUTH, json={"template": "tpl-ppl"}).json()
    overview = client.get("/api/v1/gym", headers=bearer).json()
    _keys(overview, "settings", "active", "routines", "recent", "streak_weeks")
    _keys(overview["settings"], "unit", "increment", "rest_s")
    _keys(overview["active"], "routine", "next_day")
    _keys(overview["routines"][0], "id", "name", "days", "active")
    _keys(overview["routines"][0]["days"][0], "name")

    # GymPlan and PlanExercise
    plan = client.get(f"/api/v1/gym/plan?routine={routine['id']}&day={overview['active']['next_day']}", headers=bearer).json()
    _keys(plan, "routine", "day", "title", "gym", "exercises", "mode_note")
    ex = plan["exercises"][0]
    _keys(ex, "exercise", "name", "sets", "reps", "rest_s", "kind", "group", "suggest")
    assert isinstance(ex["sets"], int) and isinstance(ex["reps"], str) and isinstance(ex["rest_s"], int)
    _keys(ex["suggest"], "weight", "reps", "why")

    # Workout.session, as the Watch builds it: times in UTC with "Z", each set's time, skipped exercises left out
    workout = {"id": "4b1c9a7e-0000-4000-8000-000000000001", "title": plan["title"], "started_at": "2026-11-30T07:00:00Z",
               "ended_at": "2026-11-30T08:00:00Z", "routine_id": plan["routine"], "day": plan["day"], "gym": plan["gym"],
               "entries": [{"exercise": ex["exercise"], "group": ex["group"],
                            "sets": [{"reps": 8, "weight": 60.0, "seconds": None, "done": True, "type": "normal", "at": "2026-11-30T07:05:00Z"}]}]}
    # The workout in progress (12.26): one copy for the phone, the PC and the Watch
    none = client.get("/api/v1/gym/active", headers=bearer).json()
    _keys(none, "session", "plan", "rest", "rev", "ended", "vitals")
    assert none["session"] is None
    live = {**workout, "ended_at": None}
    put = client.put("/api/v1/gym/active", headers=bearer, json={"session": live, "plan": plan, "by": "watch", "base": none["rev"]})
    assert put.status_code == 200, put.text
    rev = put.json()["rev"]
    assert put.json()["session"]["id"] == workout["id"] and put.json()["by"] == "watch" and put.json()["plan"]["routine"] == plan["routine"]
    stale = client.put("/api/v1/gym/active", headers=bearer, json={"session": live, "by": "web", "base": rev - 1})
    assert stale.status_code == 409 and stale.json()["detail"]["rev"] == rev  # someone changed it first: here's theirs
    again = client.put("/api/v1/gym/active", headers=bearer, json={"session": live, "by": "web", "base": rev}).json()
    assert again["rev"] == rev + 1 and again["plan"]["routine"] == plan["routine"]  # the plan stays unless it's sent
    assert client.put("/api/v1/gym/active/vitals", headers=bearer, json={"session": workout["id"], "hr": 132, "kcal": 88.5}).status_code == 200
    assert client.get("/api/v1/gym/active", headers=bearer).json()["vitals"]["hr"] == 132
    gone = client.delete(f"/api/v1/gym/active?id={workout['id']}&how=finished&by=web", headers=bearer).json()
    assert gone["session"] is None and gone["ended"]["id"] == workout["id"] and gone["ended"]["how"] == "finished"
    back = client.put("/api/v1/gym/active", headers=bearer, json={"session": live, "by": "watch"})
    assert back.status_code == 409  # a screen that missed the finish can't bring it back

    saved = client.post("/api/v1/gym/sessions", headers=bearer, json=workout)
    assert saved.status_code == 200, saved.text
    _keys(saved.json(), "ai_pending")
    # Sent again from the outbox: replaced, never doubled
    client.post("/api/v1/gym/sessions", headers=bearer, json=workout)
    recent = client.get("/api/v1/gym", headers=bearer).json()["recent"]
    assert [r["id"] for r in recent].count(workout["id"]) == 1
    _keys(recent[0], "id", "title", "started_at")


def test_the_server_lists_each_devices_app_version_and_flags_an_old_one(client, monkeypatch):
    code = client.post("/api/v1/devices/pair", headers=AUTH).json()["code"]
    claim = client.post("/api/v1/devices/claim", json={"code": code, "name": "iPhone", "app_version": "0.1.0"}).json()
    assert claim["device"]["app_version"] == "0.1.0" and claim["device"]["app_outdated"] is False
    monkeypatch.setattr(devices, "APP_MIN_VERSION", "0.3.0")
    client.post("/api/v1/devices/session", json={"key": claim["key"], "app_version": "0.2.9"})
    listed = client.get("/api/v1/devices", headers=AUTH).json()["devices"][0]
    assert listed["app_version"] == "0.2.9" and listed["app_outdated"] is True
    assert devices.version_tuple("0.10.0") > devices.version_tuple("0.9.9")


def test_the_app_collects_its_notifications(client, tmp_path, monkeypatch):
    """12.25: no Web Push in a web view and no APNs without the paid program, so the app collects a queue."""
    import asyncio

    from app.push import notifier

    monkeypatch.setenv("SIRISOS_DATA_DIR", str(tmp_path))
    code = client.post("/api/v1/devices/pair", headers=AUTH).json()["code"]
    claim = client.post("/api/v1/devices/claim", json={"code": code, "name": "iPhone", "platform": "ios", "app_version": "0.4.0"}).json()
    bearer = {"Authorization": f"Bearer {claim['access_token']}"}

    # NotificationSettings: {topics, label} -> {registered, topics, seq}
    assert client.put("/api/v1/push/app", headers=AUTH, json={}).status_code == 403  # a person's sign-in has no queue
    on = client.put("/api/v1/push/app", headers=bearer, json={"topics": ["inbox", "brief"], "label": "iPhone"}).json()
    _keys(on, "registered", "topics", "seq")
    assert on["registered"] and on["topics"] == ["inbox", "brief"]

    msgs = [notifier.message("inbox:1", "inbox", "Approve the backup", "SirisAI asks", "/inbox", "high", "inbox:1",
                             [{"id": "done", "title": "Done"}]),
            notifier.message("career:x", "career", "Not for this phone")]
    assert asyncio.run(notifier.deliver(msgs)) == 1

    # AppNotification: {seq, title, body, url, key, tag, urgency, actions?, token?}
    got = client.get("/api/v1/push/app/collect?after=0", headers=bearer).json()
    _keys(got, "registered", "items", "seq")
    [item] = got["items"]
    _keys(item, "seq", "title", "body", "url", "key", "tag", "urgency", "actions", "token")
    assert item["title"] == "Approve the backup" and item["actions"][0]["action"] == "done"
    assert client.get(f"/api/v1/push/app/collect?after={got['seq']}", headers=bearer).json()["items"] == []
    # The button works from the app with the token, as from the /act page.
    assert client.post("/api/v1/push/act", json={"token": item["token"], "action": "done"}).status_code in (200, 404, 502)  # 404: no such inbox item here

    # App 0.27.0 (12.89.0): it says its buttons take text, and gets the sets of buttons to register, by name.
    more = client.put("/api/v1/push/app", headers=bearer, json={"topics": ["inbox"], "label": "iPhone", "replies": True}).json()
    for c in more["categories"]:
        _keys(c, "id", "actions")
        _keys(c["actions"][0], "action", "title")
    [typed] = [a for c in more["categories"] for a in c["actions"] if a["action"] == "km"][:1]
    _keys(typed["input"], "placeholder", "button")
    assert asyncio.run(notifier.deliver([notifier.message("odometer:start:x", "inbox", "Odometer", "", "/", target="odometer:start:2026-12-23",
                                                          actions=[{"id": "km", "title": "Type", "input": typed["input"]}])])) == 1
    item = client.get("/api/v1/push/app/collect?after=0", headers=bearer).json()["items"][-1]
    _keys(item, "category", "topic", "timely")
    said = client.post("/api/v1/push/act", headers=bearer, json={"token": item["token"], "action": "km", "text": "84210"}).json()
    _keys(said, "done", "message", "url")
    assert client.post("/api/v1/push/act/opened", headers=bearer, json={"key": item["key"]}).status_code == 200

    assert client.delete("/api/v1/push/app", headers=bearer).json() == {"ok": True}
    assert client.get("/api/v1/push/app", headers=bearer).json()["registered"] is False


def test_the_app_unlocks_clarity_after_its_own_face_id(client):
    """12.29: a web view can't use the passkey, so the app checks Face ID and asks for the unlock token itself."""
    code = client.post("/api/v1/devices/pair", headers=AUTH).json()["code"]
    claim = client.post("/api/v1/devices/claim", json={"code": code, "name": "iPhone", "platform": "ios", "app_version": "0.7.0"}).json()
    bearer = {"Authorization": f"Bearer {claim['access_token']}"}
    assert client.post("/api/v1/mind/unlock/device", headers=AUTH).status_code == 403  # a person's sign-in needs the passkey
    # MindUnlock: {token, seconds}
    got = client.post("/api/v1/mind/unlock/device", headers=bearer).json()
    _keys(got, "token", "seconds")
    assert got["seconds"] == 300
    # The token opens Clarity like the passkey's does (open anyway when no passkey is set up).
    assert client.get("/api/v1/mind/clarity", headers={**bearer, "X-Mind-Unlock": got["token"]}).status_code == 200


def test_notifications_go_straight_to_the_phone_through_apple(client, tmp_path, monkeypatch):
    """12.32: with an APNs key, each one is sent at once, and the app skips it when it collects."""
    import asyncio

    import httpx
    import jwt
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    from app.push import apns, notifier

    monkeypatch.setenv("SIRISOS_DATA_DIR", str(tmp_path))
    code = client.post("/api/v1/devices/pair", headers=AUTH).json()["code"]
    claim = client.post("/api/v1/devices/claim", json={"code": code, "name": "iPhone", "platform": "ios", "app_version": "0.12.0"}).json()
    bearer = {"Authorization": f"Bearer {claim['access_token']}"}
    token = "ab" * 32
    on = client.put("/api/v1/push/app", headers=bearer, json={"topics": ["inbox"], "label": "iPhone", "apns": token, "apns_env": "production"}).json()
    assert on["registered"] and on["instant"] is False  # no key on the server yet
    assert client.put("/api/v1/push/app", headers=bearer, json={"apns": "not hex"}).status_code == 422

    key = ec.generate_private_key(ec.SECP256R1())
    (tmp_path / "apns-key.p8").write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    monkeypatch.setenv("SIRISOS_APNS_KEY_ID", "KEY1234567")
    monkeypatch.setenv("SIRISOS_APNS_TEAM_ID", "TEAM123456")
    apns.reset()
    sent: list[httpx.Request] = []
    answers = iter([httpx.Response(200), httpx.Response(410, json={"reason": "Unregistered"})])

    def apple(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return next(answers)

    monkeypatch.setattr(apns, "_client", lambda env: httpx.Client(base_url=apns.HOSTS[env], transport=httpx.MockTransport(apple)))
    assert client.get("/api/v1/push/app", headers=bearer).json()["instant"] is True

    msg = notifier.message("inbox:1", "inbox", "Approve the backup", "SirisAI asks", "/inbox", "high", "inbox:1", [{"id": "done", "title": "Done"}])
    assert asyncio.run(notifier.deliver([msg])) == 1
    [req] = sent
    assert req.url.path == f"/3/device/{token}" and req.headers["apns-topic"] == "com.bradmairs.sirisos"
    claims = jwt.decode(req.headers["authorization"].removeprefix("bearer "), key.public_key(), algorithms=["ES256"])
    assert claims["iss"] == "TEAM123456" and jwt.get_unverified_header(req.headers["authorization"][7:])["kid"] == "KEY1234567"
    body = __import__("json").loads(req.content)
    assert body["aps"]["alert"]["title"] == "Approve the backup" and body["aps"]["category"] == "sirisos.done"
    assert body["aps"]["interruption-level"] == "time-sensitive" and body["token"] and body["url"].startswith("/act?t=")

    [item] = client.get("/api/v1/push/app/collect?after=0", headers=bearer).json()["items"]
    assert item["pushed"] is True  # Apple showed it: the app doesn't show it again

    # The app was deleted: Apple says so, and the token's forgotten (the queue carries on).
    msg2 = notifier.message("inbox:2", "inbox", "Another", None, "/inbox", "normal", "inbox:2")
    assert asyncio.run(notifier.deliver([msg2])) == 1
    assert client.get("/api/v1/push/app", headers=bearer).json()["instant"] is False
    items = client.get("/api/v1/push/app/collect?after=0", headers=bearer).json()["items"]
    assert [i.get("pushed") for i in items] == [True, None]
    apns.reset()


def test_a_work_trip_from_the_home_screen(client, monkeypatch, tmp_path):
    """App 0.13.0 (CarLogbook.swift): the trip starts from `latest_km` and `defaults`, and the saved trip has `km`."""
    monkeypatch.setenv("SIRISOS_TAX_CAR_PATH", str(tmp_path / "tax-car.json"))
    monkeypatch.setattr("app.tax.api._receipts", lambda hub: _nothing())
    first = client.post("/api/v1/tax/car/trips", headers=AUTH, json={"date": "2026-11-30", "start_km": 81000, "end_km": 81090,
                                                                       "destination": "Shepparton", "purpose": "GVW"})
    assert first.status_code == 200
    _keys(first.json(), "id", "date", "km", "destination")
    start = client.get("/api/v1/tax/car", headers=AUTH).json()
    _keys(start, "latest_km", "defaults")
    assert start["latest_km"] == 81090 and start["defaults"] == {"destination": "Shepparton", "purpose": "GVW"}
    bad = client.post("/api/v1/tax/car/trips", headers=AUTH, json={"date": "2026-12-01", "start_km": 81090, "end_km": 81000})
    assert bad.status_code == 422 and bad.json()["detail"] == "The end reading has to be more than the start."  # as the app says it


async def _nothing():
    return [], None


def test_the_apps_own_tasks_screen(client, monkeypatch, tmp_path):
    """App 0.21.0 (Tasks.swift): the list by group, one added as it's said, several changed at once, and undone."""
    monkeypatch.setenv("SIRISOS_TASKS_PATH", str(tmp_path / "tasks.json"))
    monkeypatch.setenv("SIRISOS_CHANGES_PATH", str(tmp_path / "changes.db"))
    monkeypatch.setenv("SIRISOS_CHANGES", "1")
    for text in ("call the vet", "bins out"):
        assert client.post("/api/v1/tasks", headers=AUTH, json={"text": text}).status_code == 200
    board = client.get("/api/v1/tasks?all=true", headers=AUTH).json()
    _keys(board, "date", "groups", "hidden_work")
    assert set(board["groups"]) == {"overdue", "today", "week", "later", "someday"}
    today = board["groups"]["today"]
    _keys(today[0], "id", "title", "detail", "due", "time", "repeat", "every_days", "area")
    ids = [t["id"] for t in today]
    assert len(ids) == 2

    # TaskEdit: a null date takes it off
    edit = {"title": "Call the vet", "due": None, "time": None, "notes": "", "repeat": "none"}
    vet = next(t["id"] for t in today if "vet" in t["title"].lower())
    assert client.patch(f"/api/v1/tasks/{vet}", headers=AUTH, json=edit).status_code == 200
    assert [t["id"] for t in client.get("/api/v1/tasks", headers=AUTH).json()["groups"]["someday"]] == [vet]

    # A day as well as "tomorrow", and `until` left out for no date
    assert client.post("/api/v1/tasks/many", headers=AUTH, json={"ids": [vet], "action": "move", "until": "2026-12-01"}).json()["changed"] == 1
    assert client.post("/api/v1/tasks/many", headers=AUTH, json={"ids": [vet], "action": "move"}).json()["changed"] == 1
    done = client.post("/api/v1/tasks/many", headers=AUTH, json={"ids": ids, "action": "done"}).json()
    _keys(done, "changed", "undo")
    assert done["changed"] == 2 and done["undo"]
    assert client.post(f"/api/v1/changes/{done['undo']}/undo", headers=AUTH).status_code == 200
    back = client.get("/api/v1/tasks?all=true", headers=AUTH).json()["groups"]
    assert sorted(t["id"] for g in back.values() for t in g) == sorted(ids)


def test_shake_to_undo(client, monkeypatch, tmp_path):
    """App 0.26.0 (Changes.swift): the newest change that's yours, in words, then undone by its save's id."""
    monkeypatch.setenv("SIRISOS_CHANGES", "1")
    monkeypatch.setenv("SIRISOS_TASKS_PATH", str(tmp_path / "tasks.json"))
    monkeypatch.setenv("SIRISOS_CHANGES_PATH", str(tmp_path / "changes.db"))
    assert client.post("/api/v1/tasks", headers=AUTH, json={"text": "call the vet"}).status_code < 300
    saves = client.get("/api/v1/changes?by=me&limit=10", headers=AUTH).json()["saves"]
    newest = next(s for s in saves if s["undoable"])
    _keys(newest, "id", "at", "area", "total", "undoable", "changes")
    _keys(newest["changes"][0], "action", "label", "detail")
    assert newest["area"] == "Tasks" and newest["changes"][0]["action"] in ("added", "removed", "changed")
    assert "vet" in client.post(f"/api/v1/changes/{newest['id']}/undo", headers=AUTH).json()["text"].lower()
    assert not any(s["undoable"] for s in client.get("/api/v1/changes?by=me", headers=AUTH).json()["saves"] if s["id"] == newest["id"])


def test_health_says_when_there_is_nothing_to_show(client, monkeypatch):
    """App 0.26.0 (HealthBoard.swift): `today` and `available` are the two it can't do without. With SirisAI not
    answering, `sources.sirisai` is false, so the app keeps its last figures."""
    body = client.get("/api/v1/health", headers=AUTH).json()
    _keys(body, "today", "available", "guest_mode", "sources", "readiness", "sleep", "vitals", "energy" if body["available"] else "bedtime")
    assert body["available"] is False and body["sources"]["sirisai"] is False


def test_a_fill_up_at_the_pump(client, monkeypatch, tmp_path):
    """App 0.21.0 (FuelFill.swift): the widget and "Log fuel in SirisOS"."""
    monkeypatch.setenv("SIRISOS_TAX_CAR_PATH", str(tmp_path / "tax-car.json"))
    monkeypatch.setenv("SIRISOS_CAR_PATH", str(tmp_path / "car.json"))
    monkeypatch.setenv("SIRISOS_RENEWALS_PATH", str(tmp_path / "renewals.json"))
    fill = {"date": "2026-11-30", "litres": 42.1, "amount": 84.2, "km": 81090, "full": True, "where": ""}
    assert client.post("/api/v1/car/fills", headers=AUTH, json=fill).status_code == 200
    without = {k: v for k, v in fill.items() if k != "km"}  # the odometer can be left out
    assert client.post("/api/v1/car/fills", headers=AUTH, json=without).status_code == 200
    car = client.get("/api/v1/car", headers=AUTH).json()
    assert car["odometer"] == {"km": 81090, "date": "2026-11-30"}
    assert "recent_per_100" in car["fuel"]


def test_reminders_sync_as_the_app_does_it(client, monkeypatch, tmp_path):
    """App 0.28.0: everything in Reminders in, what to change there out, and how each went with the next round."""
    monkeypatch.setenv("SIRISOS_DATA_DIR", str(tmp_path))
    tasks.add(tasks.store.Task(title="Pay rego", due="2026-12-04", time="09:00", notes="Online"))
    code = client.post("/api/v1/devices/pair", headers=AUTH).json()["code"]
    token = client.post("/api/v1/devices/claim", json={"code": code, "name": "iPhone", "platform": "ios", "app_version": "0.28.0"}).json()["access_token"]
    me = {"Authorization": f"Bearer {token}"}
    milk = {"id": "A-1", "ext": "x-1", "list": "L", "title": "Milk", "notes": "", "repeat": "none", "done": False}
    body = {"lists": [{"id": "L", "name": "Groceries", "default": True}], "reminders": [milk], "results": [], "connect": False, "take_over": False}
    off = client.post("/api/v1/tasks/reminders/sync", headers=me, json=body).json()
    assert (off["connected"], off["reason"], off["ops"]) == (False, "new", [])
    out = client.post("/api/v1/tasks/reminders/sync", headers=me, json={**body, "connect": True}).json()
    assert out["connected"] is True
    (op,) = out["ops"]
    assert {k: op[k] for k in ("kind", "title", "notes", "due", "time", "repeat", "every_days")} == {
        "kind": "create", "title": "Pay rego", "notes": "Online", "due": "2026-12-04", "time": "09:00", "repeat": "none", "every_days": None}
    made = {"id": "B-2", "ext": None, "list": "L", "title": "Pay rego", "notes": "Online", "due": "2026-12-04", "time": "09:00", "repeat": "none", "done": False, "mark": op["task"]}
    out = client.post("/api/v1/tasks/reminders/sync", headers=me, json={**body, "reminders": [milk, made], "results": [
        {"kind": "create", "task": op["task"], "ok": True, "id": "B-2", "ext": None}]}).json()
    assert out["connected"] is True and out["ops"] == []
    done = {**milk, "done": True, "done_at": "2026-12-01T08:30:00Z"}
    client.post(f"/api/v1/tasks/sirisos:{op['task']}/done", headers=AUTH)
    (tick,) = client.post("/api/v1/tasks/reminders/sync", headers=me, json={**body, "reminders": [done, made]}).json()["ops"]
    assert (tick["kind"], tick["id"], tick["end"]) == ("complete", "B-2", False)
    assert client.post("/api/v1/tasks/reminders/lost", headers=me).json() == {"ok": True}
