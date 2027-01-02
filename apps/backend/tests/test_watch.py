"""SirisOS on the Apple Watch: what the iPhone app asks for on its behalf. Changing a field here breaks Watches already out."""

from __future__ import annotations

import asyncio
from datetime import timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from app.entrypoint import app
from app.health import service as health
from app.hub import sirisai_api
from app.mind import service as mind
from app.wrist import api as wrist, asks
from tests.test_hub import AUTH

OVERVIEW = {"readiness": {"score": 78, "band": "Steady"}, "energy": {"now": 62, "band": "Steady"},
            "strain": {"today": 8.4, "target": [10, 14], "week": []}, "logged": {"water_ml": 750.0}}
TAGS = {"guest_mode": False, "date": "2026-12-01", "tags": [
    {"key": "late_caffeine", "label": "Late caffeine", "on": True, "source": "apple_health", "front": True, "auto": True, "night": False},
    {"key": "warm_room", "label": "Warm room", "on": False, "source": None, "front": False, "auto": False, "night": False}]}


@pytest.fixture
def siris(monkeypatch, tmp_path):
    """SirisAI, as the Watch's routes use it. `sent` is what it was asked to do."""
    monkeypatch.setenv("SIRISOS_MIND_PATH", str(tmp_path / "mind.json"))
    monkeypatch.setattr(mind, "_look_at", 0.0)
    wrist._done.clear()
    asks._asks.clear()
    s = {"overview": OVERVIEW, "tags": TAGS, "sent": [], "chat": {"conversation_id": "c1", "response": "It's off."}, "fail": None}

    async def overview(hub, on=None):
        return s["overview"]

    async def get(hub, path, params=None, timeout=20.0):
        return s["tags"] if path == wrist.TAGS else None

    async def raw(hub, method, path, timeout=60.0, **kw):
        s["sent"].append((method, path, kw.get("json")))
        return httpx.Response(200, json=TAGS)

    async def tool(hub, name, arguments=None):
        if s["fail"]:
            raise sirisai_api.SirisAIError(s["fail"])
        s["sent"].append((name, arguments))

    async def post(hub, path, json=None, timeout=60.0, headers=None):
        s["sent"].append((path, json))
        await asyncio.sleep(s.get("slow", 0))
        if s["fail"]:
            raise sirisai_api.SirisAIError(s["fail"])
        return s["chat"]

    monkeypatch.setattr(health, "overview", overview)
    monkeypatch.setattr(health, "tool", tool)
    for name, fn in (("get", get), ("raw", raw), ("post", post)):
        monkeypatch.setattr(sirisai_api, name, fn)
    return s


@pytest.fixture
def client(siris):
    with TestClient(app, headers=AUTH) as c:  # one loop, so an answer carries on between requests
        yield c


def test_everything_the_watch_shows_comes_in_one_small_answer(client):
    mind.add_habit("Stretch")
    w = client.get("/api/v1/watch").json()
    assert w["readiness"] == {"score": 78, "band": "Steady", "without_sleep": False}
    assert w["battery"] == {"now": 62, "band": "Steady"} and w["strain"] == {"today": 8.4, "target": [10, 14]}
    assert [(h["name"], h["done"], h["streak"]) for h in w["habits"]] == [("Stretch", False, 0)] and w["habits"][0]["id"]
    assert w["water_ml"] == 750 and w["can_log"] and w["date"] == mind.today().isoformat()
    assert w["tags"] == {"date": "2026-12-01", "list": [
        {"key": "late_caffeine", "label": "Late caffeine", "on": True, "front": True, "from_health": True},
        {"key": "warm_room", "label": "Warm room", "on": False, "front": False, "from_health": False}]}


def test_guest_mode_and_no_sirisai_leave_health_out(client, siris):
    siris["overview"], siris["tags"] = {"readiness": None, "logged": None}, {"guest_mode": True}
    w = client.get("/api/v1/watch").json()
    assert w["readiness"] is w["battery"] is w["strain"] is w["tags"] is w["water_ml"] is None and not w["can_log"] and w["habits"] == []


def test_it_needs_a_sign_in():
    c = TestClient(app)
    assert c.get("/api/v1/watch").status_code == 401 and c.post("/api/v1/watch/ask", json={"id": "aaaaaaaa", "text": "hi"}).status_code == 401


def _log(client, key, **body):
    return client.post("/api/v1/watch/log", json={"id": key, "date": mind.today().isoformat(), **body})


def test_a_habit_is_ticked_on_the_day_it_was_tapped(client):
    mind.add_habit("Stretch")
    mind.add_habit("Read")
    hid = mind.habits()[0]["id"]
    yesterday = (mind.today() - timedelta(days=1)).isoformat()
    assert _log(client, "tap-00001", kind="habit", item=hid).status_code == 200
    assert _log(client, "tap-00002", kind="habit", item=hid, date=yesterday).status_code == 200  # it waited overnight for the iPhone
    assert mind._habit(mind.load(), hid)["done"] == [yesterday, mind.today().isoformat()]
    assert [h["today"] for h in mind.habits()] == [True, False]  # only the one he tapped
    _log(client, "tap-00003", kind="habit", item=hid, on=False)
    assert not mind.habits()[0]["today"]
    assert _log(client, "tap-00004", kind="habit", item="gone").status_code == 404


def test_water_sent_twice_counts_once_and_can_be_taken_back(client, siris):
    for _ in range(2):
        assert _log(client, "tap-00001", kind="water", amount=250).status_code == 200
    _log(client, "tap-00002", kind="water", amount=-250)
    assert siris["sent"] == [("health_log", {"kind": "water", "amount": 250}), ("health_log", {"kind": "water", "amount": -250})]
    yesterday = (mind.today() - timedelta(days=1)).isoformat()
    assert _log(client, "tap-00003", kind="water", amount=250, date=yesterday).status_code == 409 and len(siris["sent"]) == 2


def test_water_that_didnt_go_in_can_be_sent_again(client, siris):
    siris["fail"] = "SirisAI unreachable: ConnectError"
    assert _log(client, "tap-00001", kind="water", amount=250).status_code == 502
    siris["fail"] = None
    assert _log(client, "tap-00001", kind="water", amount=250).status_code == 200 and len(siris["sent"]) == 1


def test_a_tag_sets_only_that_one(client, siris):
    assert _log(client, "tap-00001", kind="tag", item="warm_room", date="2026-12-01").status_code == 200
    assert siris["sent"] == [("PUT", wrist.TAGS, {"date": "2026-12-01", "tags": {"warm_room": True}})]


def _ask(client, key="ask-00001", text="turn the lounge off", **more):
    return client.post("/api/v1/watch/ask", json={"id": key, "text": text, **more}).json()


def test_a_question_is_answered_once_however_often_its_sent(client, siris):
    a = _ask(client, conversation_id="c0")
    assert a == {"id": "ask-00001", "done": True, "conversation_id": "c1", "say": "It's off.", "error": None, "confirm": None}
    assert _ask(client) == a and client.get("/api/v1/watch/ask/ask-00001").json() == a
    assert siris["sent"] == [("/siris/chat", {"prompt": "turn the lounge off", "conversation_id": "c0"})]
    assert client.get("/api/v1/watch/ask/ask-99999").status_code == 404


def test_a_slow_answer_is_come_back_for(client, siris, monkeypatch):
    monkeypatch.setattr(asks, "WAIT", 0.05)
    siris["slow"] = 0.3
    first = _ask(client)
    assert not first["done"] and first["say"] == ""
    monkeypatch.setattr(asks, "WAIT", 5.0)
    assert client.get("/api/v1/watch/ask/ask-00001").json()["say"] == "It's off."


CALL = {"name": "lock_door", "arguments": {"door": "back", "locked": False}, "description": None}


def _answer(client, **body):
    return client.post("/api/v1/watch/ask/ask-00001/answer", json=body).json()


def test_nothing_runs_without_a_yes(client, siris):
    siris["chat"] = {"conversation_id": "c1", "response": None, "confirmation_required": CALL, "used_planner": True}
    a = _ask(client, text="unlock the back door")
    assert a["confirm"] == {"title": "Lock door", "details": "Door: back\nLocked: false", "needs": None, "note": ""}
    assert _answer(client, yes=False)["say"] == "Okay, it wasn't run."
    assert _answer(client, yes=True)["confirm"] is None  # too late: it's been turned down
    assert len(siris["sent"]) == 1


def test_a_yes_runs_it_once_as_sirisai_asked(client, siris):
    siris["chat"] = {"conversation_id": "c1", "response": None, "confirmation_required": CALL, "used_planner": True}
    _ask(client)
    siris["chat"] = {"conversation_id": "c1", "response": "Unlocked."}
    assert _answer(client, yes=True)["say"] == "Unlocked." == _answer(client, yes=True)["say"]
    assert siris["sent"][1:] == [("/siris/chat/confirm", {"conversation_id": "c1", "tool_name": "lock_door", "arguments": CALL["arguments"], "use_planner": True})]


def test_the_pin_is_asked_for_and_never_kept(client, siris):
    siris["chat"] = {"conversation_id": "c1", "confirmation_required": CALL}
    _ask(client)
    siris["fail"] = "SirisAI: pin_required"
    assert _answer(client, yes=True)["confirm"]["needs"] == "pin"
    siris["fail"] = "SirisAI: Wrong PIN. 4 tries left."
    wrong = _answer(client, yes=True, pin="1111")
    assert wrong["confirm"]["needs"] == "pin" and wrong["confirm"]["note"] == "Wrong PIN. 4 tries left."
    siris["fail"], siris["chat"] = None, {"conversation_id": "c1", "response": "Done it."}
    assert _answer(client, yes=True, pin="4321")["say"] == "Done it."
    assert siris["sent"][-1][1]["pin"] == "4321" and "4321" not in repr(asks.get("ask-00001"))


def test_a_server_password_and_a_long_action_are_for_the_app(client, siris):
    siris["chat"] = {"conversation_id": "c1", "confirmation_required": CALL}
    _ask(client)
    siris["fail"] = "SirisAI: sudo_required: password for brad"
    out = _answer(client, yes=True)
    assert out["confirm"] is None and "on your iPhone" in out["say"]
    siris["fail"], siris["chat"] = None, {"conversation_id": "c1", "confirmation_required": {**CALL, "arguments": {"text": "x" * 800}}}
    assert _ask(client, key="ask-00002") | {"id": ""} == {"id": "", "done": True, "conversation_id": "c1", "say": asks.IN_APP, "error": None, "confirm": None}


def test_a_dropped_line_after_a_yes_says_to_check(client, siris):
    siris["chat"] = {"conversation_id": "c1", "confirmation_required": CALL}
    _ask(client)
    siris["fail"] = "SirisAI unreachable: ReadTimeout"
    out = _answer(client, yes=True)
    assert out["error"] == asks.UNSURE and out["confirm"] is None
