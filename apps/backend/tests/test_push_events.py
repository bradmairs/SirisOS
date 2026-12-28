"""12.89.0: the notifications for what nothing told you about, their buttons, and typed replies."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app import jobs
from app.hub import history
from app.push import actions, apns, appfeed, digest, events, notifier, smart, store
from app.security import service as security
from tests.test_apple_contract import AUTH, client  # noqa: F401 - the fixture

NOW = datetime(2026, 12, 21, 12, 30, tzinfo=timezone.utc)  # a Monday
HUB = SimpleNamespace(by_id={})


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch):
    monkeypatch.setenv("SIRISOS_DATA_DIR", str(tmp_path))
    events.reset()
    history.reset()
    security.reset()
    yield
    events.reset()
    history.reset()
    security.reset()


def run(check, now=NOW, hub=HUB):
    return asyncio.run(check(hub, now))


def at(hour, minute=0, day=21):
    return NOW.replace(day=day, hour=hour, minute=minute)


def patch(monkeypatch, module, **values):
    for name, value in values.items():
        monkeypatch.setattr(module, name, value)


def later(value):
    async def f(*a, **k):
        return value
    return f


# -- every one is set up ------------------------------------------------------------------------------------------------

def test_every_source_has_a_switch_and_every_kind_a_label_a_group_and_a_topic_a_phone_can_have():
    import re
    from pathlib import Path

    for name in events.SOURCES:
        assert f"reminder-{name}" in jobs.JOBS
    grouped = [k for ks in smart.GROUPS.values() for k in ks]
    assert len(grouped) == len(set(grouped))
    assert set(grouped) | {"digest", "timesheet", "push-check", "netdev"} >= set(smart.LABELS)
    # A topic no phone has means it's marked sent and never seen, which "Did you mean to?" and "Usually comes next" were.
    app = Path(events.__file__).parents[1]
    found = {}
    for path in app.rglob("*.py"):
        text = path.read_text()
        for m in re.finditer(r'"topic": "([a-z]+)"|\b_?message\(\s*f?(?:"[^"]*"|key),\s*"([a-z]+)"', text):
            found.setdefault(m.group(1) or m.group(2), path.name)
    assert {"brief", "nudges", "home", "gym", "apps", "career", "inbox"} <= set(found)
    assert set(found) <= set(store.TOPICS), found


def test_the_ones_that_only_help_right_now_never_wait_for_the_roundup():
    for key in ("sirisai-bedtime:ai:1", "plants:x", "odometer:start:x", "tracker-still:x", "tracker-focus:x", "appliance:x", "habits:x", "dinner:x"):
        assert digest.straight_away({"key": key, "urgency": "normal"}), key
    assert not digest.straight_away({"key": "budget-over:x", "urgency": "normal"})


def test_none_of_them_fails_on_an_empty_sirisos(monkeypatch):
    from app.hub.service import Hub

    monkeypatch.setattr(jobs, "_mem", {})
    for hour in (7, 9, 12, 16, 17, 20):
        events.reset()
        for day in (15, 20, 21):
            asyncio.run(notifier.collect(Hub({}), at(hour, 5, day)))
    bad = {k: v["last_error"]["error"] for k, v in jobs._mem.items() if v.get("last_error") and k.removeprefix("reminder-") in events.SOURCES}
    assert bad == {}


# -- security -------------------------------------------------------------------------------------------------------------

def test_too_many_wrong_sign_ins_and_a_paired_device_are_urgent(client):  # noqa: F811
    for _ in range(security.MAX_FAILURES + 2):
        security.failed("192.0.2.9")
    code = client.post("/api/v1/devices/pair", headers=AUTH).json()["code"]
    device = client.post("/api/v1/devices/claim", json={"code": code, "name": "Test iPhone", "platform": "ios"}).json()
    msgs = run(events.security_messages, datetime.now(timezone.utc))
    assert [m["title"] for m in msgs] == ["Too many wrong sign-ins", "Device paired"]
    assert {m["urgency"] for m in msgs} == {"high"}
    assert "Test iPhone" in msgs[1]["body"] and "192.0.2.9" in msgs[0]["body"]
    from app.devices import service as devices

    assert devices.remove(devices.devices()[0].id) and device
    assert not devices.remove("nobody")
    assert [m["title"] for m in run(events.security_messages, datetime.now(timezone.utc))][2:] == ["Device removed"]
    assert run(events.security_messages, datetime.now(timezone.utc) + timedelta(days=2)) == []


def test_a_passkey_and_the_password_coming_back(client, monkeypatch):  # noqa: F811
    key = security.Passkey(id="k1", label="Mac", public_key="x", alg=-7, sign_count=0, rp_id="sirisos.home", created_at="2026-12-01T00:00:00+00:00")
    security.add_passkey(key)
    assert client.put("/api/v1/security/password-signin", headers=AUTH, json={"on": False}).status_code == 200
    assert client.put("/api/v1/security/password-signin", headers=AUTH, json={"on": True}).status_code == 200
    assert client.delete("/api/v1/auth/passkeys/k1", headers=AUTH).status_code == 200
    assert client.delete("/api/v1/auth/passkeys/k1", headers=AUTH).status_code == 404
    msgs = run(events.security_messages, datetime.now(timezone.utc))
    assert [m["title"] for m in msgs] == ["Password sign-in is back on", "Passkey removed"]
    assert "Mac" in msgs[1]["body"]


# -- SirisOS ----------------------------------------------------------------------------------------------------------------

def test_an_update_is_said_once_and_never_on_the_first_run(monkeypatch):
    import app.main as main

    assert run(events.updated) == []
    monkeypatch.setattr(main, "API_VERSION", "99.1.0")
    [m] = run(events.updated)
    assert m["title"] == "SirisOS 99.1.0 is in"
    assert run(events.updated, NOW + timedelta(days=2)) == []


def test_a_newer_version_waiting_once_a_week(monkeypatch):
    from app.hub import service as hub_service
    from app.updates import service as updates

    monkeypatch.setattr(hub_service, "test_mode", lambda: False)
    monkeypatch.setattr(updates, "status", lambda: {"newer": True, "current": "1.0.0", "latest": "1.1.0", "headline": "More."})
    [m] = run(events.update_ready)
    assert (m["title"], m["body"]) == ("SirisOS 1.1.0 is ready", "You're on 1.0.0. More.")
    events.reset()
    store.mark_sent([m["key"]])
    assert run(events.update_ready) == []


def test_an_app_that_was_away_a_while_is_back():
    t = NOW.timestamp()
    for app, away in (("bazarr", 20), ("plex", 3)):
        history.record(app, {"state": "ok"}, t - 3600)
        history.record(app, {"state": "down"}, t - 600 - away * 60)
        history.record(app, {"state": "ok"}, t - 600)
    history.record("sonarr", {"state": "down"}, t - 3600)  # still down
    [m] = run(events.app_back, hub=SimpleNamespace(by_id={"bazarr": SimpleNamespace(name="Bazarr")}))
    assert (m["title"], m["body"]) == ("Bazarr is back", "It didn't answer for 20 min.")
    assert run(events.app_back, NOW + timedelta(hours=1)) == []


# -- health and habits ----------------------------------------------------------------------------------------------------------

def test_last_night_once_its_in_and_sleep_owed(monkeypatch):
    from app.health import service as health

    h = {"readiness": {"score": 81, "band": "High", "advice": "Good day to train."},
         "sleep": {"last_night": {"hours": 7.25, "end": "2026-12-21T06:10:00"}, "debt_h": 8.4}}
    monkeypatch.setattr(health, "overview", later(h))
    [m] = run(events.night, at(7))
    assert (m["title"], m["body"]) == ("You slept 7 h 15", "Readiness 81, high. Good day to train.")
    assert m["until"].startswith("2026-12-21T14:00")
    events.reset()
    h["sleep"]["last_night"]["end"] = "2026-12-20T06:10:00"  # yesterday's: last night isn't in yet
    assert run(events.night, at(7)) == []
    [m] = run(events.sleep_owed, at(17))
    assert "8.4 hours" in m["title"]
    events.reset()
    h["sleep"]["debt_h"] = 2
    assert run(events.sleep_owed, at(17)) == []


def test_habits_left_can_be_ticked_from_the_notification(monkeypatch):
    from app.mind import service as mind

    monkeypatch.setattr(mind, "today", lambda: NOW.date())
    ids = [mind.add_habit(n)[-1]["id"] for n in ("Read", "Stretch")] if hasattr(mind, "add_habit") else []
    assert ids
    assert run(events.habits, at(12)) == []
    [m] = run(events.habits, at(20))
    assert m["title"] == "2 habits left today" and m["topic"] == "nudges"
    # One press can't tick several (Brad, 2026-12-28: all four ticked, none by him), nor from a notification sent before.
    assert not m.get("actions") and m["url"] == "/health?view=habits"
    with pytest.raises(ValueError, match="Nothing was ticked"):
        asyncio.run(actions.perform(HUB, {"t": m["target"], "a": [{"id": "done", "title": "Done"}]}, "done"))
    assert not any(h["today"] for h in mind.habits(NOW.date()))
    # One left: its own button ticks that one.
    mind.mark_habit(ids[0], True, NOW.date().isoformat())
    [m] = run(events.habits, at(20))
    assert m["title"] == "Stretch" and [a["title"] for a in m["actions"]] == ["Tick it"] and [actions.shown(a) for a in m["actions"]] in actions.known()
    assert asyncio.run(actions.perform(HUB, {"t": m["target"], "a": m["actions"]}, "done")) == "Ticked."
    assert all(h["today"] for h in mind.habits(NOW.date())) and run(events.habits, at(20)) == []


def test_a_run_of_a_habit(monkeypatch):
    from app.mind import service as mind

    habit = {"id": "h1", "name": "Read", "streak": 14, "best": 14, "today": True, "due_today": True, "goal_days": 66, "to_go": 52}
    monkeypatch.setattr(mind, "habits", lambda on: [habit])
    monkeypatch.setattr(mind, "achieved_habits", lambda: [{"id": "h2", "name": "Walk", "auto": True, "current": True, "on": "2026-12-21", "streak": 66}])
    assert [m["title"] for m in run(events.habits)] == ["Read: 14 in a row", "Habit kept: Walk"]


# -- training, goals, walks, trips ------------------------------------------------------------------------------------------------

def test_new_bests_a_missed_day_and_a_lighter_week(monkeypatch):
    from app.gym import coach, service, smarter
    from app.gym import store as gym

    s = gym.Session(id="s1", started_at=(NOW - timedelta(hours=2)).isoformat(), ended_at=(NOW - timedelta(hours=1)).isoformat())
    old = gym.Session(id="s0", started_at=(NOW - timedelta(days=9)).isoformat())
    monkeypatch.setattr(gym, "load", lambda: gym.GymDoc(sessions=[s, old]))
    monkeypatch.setattr(gym, "counted", lambda doc: doc.sessions)
    monkeypatch.setattr(service, "new_records", lambda doc, x: [{"exercise": "bench", "kind": "e1rm", "text": "Bench press: 100 kg"},
                        {"exercise": "bench", "kind": "weight", "text": "again"}, {"exercise": "row", "kind": "volume", "text": "volume"}])
    monkeypatch.setattr(smarter, "missed", lambda doc, on: {"date": "2026-12-20", "name": "Pull", "text": "You missed Pull on Sunday", "impact": "Back is behind."})
    monkeypatch.setattr(coach, "deload", lambda doc, on: {"suggest": True, "why": ["six hard weeks", "two lifts stalled"]})
    msgs = run(events.gym)
    assert [m["title"] for m in msgs] == ["New best", "You missed Pull on Sunday", "A lighter week would help"]
    assert msgs[0]["body"] == "Bench press: 100 kg." and msgs[2]["body"] == "Six hard weeks and two lifts stalled."


def test_a_goal_reached_but_not_the_ones_already_there_or_ticked_by_hand(monkeypatch):
    from app.goals import service as goals

    def g(i, state="behind", kind="count"):
        return {"id": i, "title": f"Goal {i}", "kind": kind, "state": state, "target": 5}
    year = {"year": 2026, "goals": [g("a", "done"), g("b")]}

    async def overview(hub, today=None):
        return year
    monkeypatch.setattr(goals, "overview", overview)
    assert run(events.goals_reached) == []
    year["goals"] = [g("a", "done"), g("b", "done"), g("c", "done", "done")]
    events.reset()
    [m] = run(events.goals_reached)
    assert (m["title"], m["body"]) == ("Goal reached", "Goal b")
    year.update(year=2027)
    events.reset()
    assert run(events.goals_reached) == []


def test_a_hike_and_the_longest_walk(monkeypatch):
    from app.trails import service as trails

    def walk(i, km, kind="walk", added=60, days=0):
        return {"id": i, "name": f"Walk {i}", "kind": kind, "km": km, "minutes": 95, "ascent_m": 120,
                "start": (NOW - timedelta(days=days, hours=3)).isoformat(), "added": (NOW - timedelta(minutes=added)).isoformat()}
    old = [walk(f"o{n}", 5, days=30 + n) for n in range(6)]
    monkeypatch.setattr(trails, "load", lambda: {"walks": [walk("h", 4, "hike"), walk("short", 2), walk("now", 3, "hike", added=2), *old]})
    [m] = run(events.walks)
    assert m["body"] == "4 km, 1 h 35, 120 m up."
    events.reset()
    monkeypatch.setattr(trails, "load", lambda: {"walks": [walk("long", 9), *old]})
    [m] = run(events.walks)
    assert m["body"].endswith("Your longest yet.")


def test_packing_two_days_out(monkeypatch):
    from app.travel import service as travel

    trip = {"id": "t1", "destination": "Hobart", "start": "2026-12-23", "end": "2026-12-28", "packing": [{"item": "Boots", "done": False}, {"item": "Hat", "done": True}]}
    monkeypatch.setattr(travel, "load", lambda: [trip])
    assert run(events.packing, at(12)) == []
    [m] = run(events.packing, at(18))
    assert (m["title"], m["body"]) == ("Hobart in 2 days", "1 thing left to pack: Boots")


# -- work, money, home ---------------------------------------------------------------------------------------------------------------

def test_a_break_pauses_the_timer(monkeypatch):
    from app.work import tracker

    tracker.start("Culvert design", at(9))
    assert run(events.work_break, at(11)) == []
    [m] = run(events.work_break, at(11, 45))
    assert m["body"] == "You've been on Culvert design for 2 h 45."
    asyncio.run(actions.perform(HUB, {"t": m["target"], "a": m["actions"]}, "pause", now=at(11, 46)))
    assert tracker.running() is None and tracker.paused()
    with pytest.raises(LookupError):  # it isn't running any more
        asyncio.run(actions.perform(HUB, {"t": m["target"], "a": m["actions"]}, "pause", now=at(11, 47)))


def test_a_site_visit_left_open(monkeypatch):
    from app.everyday import sitevisit

    monkeypatch.setattr(sitevisit, "state", lambda: {"active": {"id": "v1", "project": "Pump station", "started": at(10).isoformat()}})
    assert run(events.site_visit, at(12)) == []
    assert run(events.site_visit, at(16))[0]["title"] == "Finish your site visit: Pump station"


def test_a_budget_line_gone_over_and_spends_to_sort(monkeypatch):
    from app.budget import actuals

    monkeypatch.setattr(actuals, "month", lambda m: {"month": m, "over": [{"id": "food", "name": "Eating out", "plan": 200, "spent": 260}], "unsorted_count": 7})
    [m] = run(events.budget)
    assert (m["title"], m["body"]) == ("Eating out is over budget", "$260 so far this month, against $200.")
    events.reset()
    assert run(events.budget, at(12, day=20))[1]["title"] == "7 spends to sort"


def test_dinner_todays_tasks_and_a_heavy_power_day(monkeypatch):
    from app.meals import service as meals
    from app.power import service as power
    from app.tasks import service as tasks

    monkeypatch.setattr(meals, "tonight", lambda on: {"title": "Lasagne"})
    assert run(events.dinner, at(12)) == []
    assert run(events.dinner, at(16))[0]["title"] == "Tonight: Lasagne"

    groups = {"today": [{"id": "sirisos:a", "title": "Post the parcel"}, {"id": "sirisos:b", "title": "Call", "time": "15:00"}], "overdue": [{"id": "sirisos:c", "title": "Old"}]}
    monkeypatch.setattr(tasks, "collect", later({"groups": groups}))
    [m] = run(events.tasks_today, at(8))
    assert (m["title"], m["body"], m["target"]) == ("Post the parcel", "Due today. 1 other overdue.", "task:sirisos:a")
    groups["today"].append({"id": "sirisos:d", "title": "Water"})
    assert run(events.tasks_today, at(8))[0]["body"] == "Post the parcel, Water. 1 other overdue."

    days = {(NOW.date() - timedelta(days=n)).isoformat(): {"kwh": 12} for n in range(2, 20)}
    monkeypatch.setattr(power, "load", lambda: {"days": days | {"2026-12-20": {"kwh": 24, "devices": {"e": 9}, "names": {"e": "Heater"}}}})
    [m] = run(events.power_day, at(9))
    assert m["body"] == "24 kWh, when 12 is usual. Most of what's measured: Heater, 9 kWh."


def test_a_year_ago_and_cpd_pace(monkeypatch):
    from app.career import cpd
    from app.career import store as career
    from app.smart import memories

    monkeypatch.setattr(memories, "year_ago", later({"lines": [{"kind": "walk", "text": "You walked Mount Buffalo"}, {"kind": "task", "text": "Bins"}]}))
    [m] = run(events.year_ago, at(10, day=20))
    assert m["body"] == "You walked Mount Buffalo."
    monkeypatch.setattr(career, "load", lambda: None)
    monkeypatch.setattr(cpd, "summary", lambda doc, on: {"records": 3})
    monkeypatch.setattr(cpd, "pacing", lambda doc, on: {"on_track": False, "gaps": [{"label": "Risk", "short": 4, "tip": "A webinar does it."}]})
    assert run(events.cpd_pace) == []
    assert run(events.cpd_pace, at(9, day=15))[0]["body"].startswith("Risk: 4 hours short")


# -- typed in the notification -----------------------------------------------------------------------------------------------------------

def phone(client, **more):  # noqa: F811
    code = client.post("/api/v1/devices/pair", headers=AUTH).json()["code"]
    claim = client.post("/api/v1/devices/claim", json={"code": code, "name": "iPhone", "platform": "ios"}).json()
    head = {"Authorization": f"Bearer {claim['access_token']}"}
    said = client.put("/api/v1/push/app", headers=head, json={"topics": list(store.TOPICS), "label": "iPhone", **more}).json()
    return head, said


def deliver(monkeypatch, msgs):
    monkeypatch.setattr(notifier, "test_mode", lambda: False)
    monkeypatch.setattr(notifier, "shared_client", lambda: None)
    asyncio.run(notifier.deliver(msgs))


def odometer_message():
    from app.tax import odometer

    return [m for m in odometer.push_message(datetime(2026, 12, 23, 6, 5, tzinfo=timezone.utc))]


def test_the_odometer_is_typed_in_the_notification_but_only_signed_in(client, monkeypatch):  # noqa: F811
    from app.tax import odometer

    head, said = phone(client, replies=True)
    ids = {c["id"] for c in said["categories"]}
    deliver(monkeypatch, odometer_message())
    [item] = client.get("/api/v1/push/app/collect?after=0", headers=head).json()["items"]
    assert [a["action"] for a in item["actions"]] == ["km", "not"] and item["actions"][0]["input"]["button"] == "Save"
    assert item["category"] in ids  # the app had its buttons ready
    assert item["topic"] == "brief" and item["timely"] is True
    sent = apns.payload(item, apns.category(item))
    assert sent["aps"]["thread-id"] == "brief" and sent["aps"]["interruption-level"] == "time-sensitive"
    assert sent["aps"]["category"] == item["category"] and sent["key"] == item["key"]
    assert len(json.dumps(sent)) < 4096  # Apple's limit

    press = {"token": item["token"], "action": "km", "text": "84,210 km"}
    assert client.post("/api/v1/push/act", json=press).status_code == 401
    bad = client.post("/api/v1/push/act", headers=head, json=press | {"text": "about 84"})
    assert bad.status_code == 422 and "isn't a number" in bad.json()["detail"]
    assert client.post("/api/v1/push/act", headers=head, json=press | {"text": " "}).status_code == 422
    ok = client.post("/api/v1/push/act", headers=head, json=press)
    assert ok.status_code == 200 and "84,210 km" in ok.json()["message"]
    assert odometer._doc()["open_trip"]["start_km"] == 84210
    assert client.post("/api/v1/push/act", headers=head, json=press).status_code == 409


def test_an_app_that_cant_take_text_isnt_offered_it(client, monkeypatch):  # noqa: F811
    head, said = phone(client)
    assert all("input" not in a for c in said["categories"] for a in c["actions"])
    deliver(monkeypatch, odometer_message())
    [item] = client.get("/api/v1/push/app/collect?after=0", headers=head).json()["items"]
    assert [a["action"] for a in item["actions"]] == ["not"] and "category" not in item
    assert apns.category(item) == "sirisos.not"  # as the older app names it


def test_every_set_of_buttons_has_its_own_name(client):  # noqa: F811
    _, said = phone(client, replies=True)
    ids = [c["id"] for c in said["categories"]]
    assert len(ids) == len(set(ids)) and len(ids) >= 15


def test_a_reply_goes_to_sirisai_with_the_card_and_the_answer_comes_back(client, monkeypatch):  # noqa: F811
    from app.assist import asklater
    from app.hub import sirisai_api

    asked = []

    async def post(hub, path, json=None, timeout=0):
        asked.append((path, json))
        return {"conversation_id": "c1", "response": "It's the pump."}
    monkeypatch.setattr(sirisai_api, "post", post)
    item = {"id": "ai:12", "severity": "attention", "title": "Leak?", "body": "Laundry", "source": "home", "origin": "sirisai", "actions": []}
    [m] = notifier.inbox_messages([item])
    assert [a["id"] for a in m["actions"]] == ["snooze", "dismiss", "reply"]
    out = []

    async def deliver_(msgs):
        out.extend(msgs)
        return 1
    monkeypatch.setattr(notifier, "deliver", deliver_)

    async def go(target, text):
        said = await actions.perform(HUB, {"t": target, "a": m["actions"], "ti": m["title"], "b": m["body"]}, "reply", text=text)
        await asyncio.gather(*actions._asking)
        return said
    assert "Asked" in asyncio.run(go(m["target"], "What is it?"))
    assert asked[0] == ("/siris/chat", {"prompt": "What is it?", "card": {"id": 12, "title": "Leak?", "body": "Laundry", "app": "SirisAI"}})
    assert out[0]["target"] == "chat:c1" and out[0]["body"] == "It's the pump." and out[0]["actions"] == [actions.REPLY]
    asyncio.run(go("chat:c1", "Thanks"))
    assert asked[1][1] == {"prompt": "Thanks", "conversation_id": "c1"}
    assert asklater.history()[-1]["answer"] == "It's the pump."


def test_a_decision_is_answered_or_put_off(monkeypatch):
    from app.smart import memories

    monkeypatch.setattr(memories, "follow_ups", later([{"id": "d1|3 months", "question": "Did the new boots work out?"}]))
    [m] = run(events.decisions)
    assert m["actions"][0]["input"]
    store.mark_sent([m["key"]])
    events.reset()
    assert run(events.decisions, NOW + timedelta(days=1)) == []  # one a week
    got = []

    async def answer(hub, key, text, today):
        got.append((key, text))
        return {"text": "Saved in the Decision Log."}
    monkeypatch.setattr(memories, "answer", answer)
    payload = {"t": m["target"], "a": m["actions"]}
    assert asyncio.run(actions.perform(HUB, payload, "outcome", text="Yes")) == "Saved in the Decision Log."
    assert got == [("d1|3 months", "Yes")]
    assert "in a week" in asyncio.run(actions.perform(HUB, payload, "later", now=NOW))


def test_the_other_new_buttons(monkeypatch):
    from app.everyday import returns
    from app.outdoors import garden
    from app.routines import catchups
    from app.tax import odometer
    from app.travel import service as travel
    from app.work import tracker

    def press(target, action, ids=("done",)):
        return asyncio.run(actions.perform(HUB, {"t": target, "a": [{"id": i, "title": i} for i in ids]}, action, now=NOW))

    press("odometer:start:2026-12-23", "not", ("not",))
    assert odometer._doc()["not_driving"] == ["2026-12-23"]
    changed = []
    monkeypatch.setattr(travel, "change", lambda i, f: changed.append((i, f)) or ({} if i == "t1" else None))
    press("travel:t1", "done")
    assert changed == [("t1", {"ooo_done": True})]
    with pytest.raises(LookupError):
        press("travel:gone", "done")
    press("returns:r1", "returned", ("returned",))
    assert returns._load()["set"]["r1"]["state"] == "returned"
    press("garden:2026-12-21", "done")
    assert garden.load()["last_watered"] == "2026-12-21"
    spoke = []

    async def caught_up(hub, person, on):
        spoke.append((person, on))
    monkeypatch.setattr(catchups, "caught_up", caught_up)
    press("catchup:7", "done")
    assert spoke == [(7, NOW.date())]
    tracker.start("Design", at(9))
    ref = tracker.running()["started"]
    press(f"tracker:{ref}", "keep", ("keep",))
    assert tracker.running()["kept"] == "2026-12-21"
    press(f"tracker:{ref}", "stop", ("stop",))
    assert tracker.running() is None


# -- waiting, and the choice for each ----------------------------------------------------------------------------------------------------

def test_one_that_waited_keeps_its_buttons_and_goes_once_its_no_use():
    m = notifier.message("dinner:x", "home", "Tonight: Lasagne", "", "/meals", target="task:1", actions=[{"id": "done", "title": "Done"}], until=at(20))
    doc = smart.load()
    smart._later(doc, m, at(16), until=at(17))
    [back] = smart._release(doc, at(17, 1))
    assert back["target"] == "task:1" and back["actions"] == m["actions"]
    assert asyncio.run(smart.still_true(HUB, [back], NOW.date(), at(19))) == [back]
    assert asyncio.run(smart.still_true(HUB, [back], NOW.date(), at(21))) == []

    digest.hold([m], at(16))
    roundup = digest.due(at(18, 1))
    assert roundup["target"] == "task:1" and roundup["actions"] == m["actions"]


def test_always_means_now(monkeypatch):
    monkeypatch.setattr(smart, "context", later({"bed": "22:30", "wake": "06:30", "events": [], "home": True}))
    m = notifier.message("budget-over:1", "brief", "Over")
    assert asyncio.run(smart.route(HUB, [m], NOW))[:2] == ([], [m])
    smart.set_mode("budget-over", "normal")
    assert asyncio.run(smart.route(HUB, [m], NOW))[:2] == ([m], [])


def test_every_kind_can_be_set_before_it_first_comes():
    report = smart.report(NOW)
    kinds = {k["kind"]: k for k in report["kinds"]}
    assert kinds["dinner"]["group"] == "Home and travel" and kinds["dinner"]["pushed"] == 0
    assert "timesheet" not in kinds  # it's gone
    assert {k["group"] for k in report["kinds"]} <= set(report["groups"])
