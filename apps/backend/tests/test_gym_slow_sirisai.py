"""12.35: SirisGym doesn't wait on a slow SirisAI. The gym page and today's plan wait 1.5 s at most for a first read of
Apple Health, finishing a workout waits 2 s at most for SirisAI to take it, and the workouts it hasn't got yet are
counted, with a way to send them now."""

from __future__ import annotations

import asyncio
import time

import pytest
from fastapi.testclient import TestClient

from app.entrypoint import app
from app.gym import api as gym_api, store
from tests.test_hub import AUTH

SLOW_S = 4.0


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_GYM_PATH", str(tmp_path / "gym.json"))
    monkeypatch.setattr(gym_api, "_health_saved", None)
    monkeypatch.setattr(gym_api, "_health_refresh", None)
    monkeypatch.setattr(gym_api, "_effort_task", None)
    with TestClient(app, headers=AUTH) as c:  # one event loop for the requests, so work left behind can finish
        yield c


def _routine(client) -> str:
    return client.post("/api/v1/gym/routines", json={"template": "tpl-full-body"}).json()["id"]


WORKOUT = {"id": "w1", "title": "Push", "started_at": "2026-11-10T07:00:00+00:00", "ended_at": "2026-11-10T08:00:00+00:00", "entries": [
    {"exercise": "bench-press", "sets": [{"weight": 80, "reps": 8, "done": True, "at": "2026-11-10T07:05:00"}]}]}


def test_the_gym_and_todays_plan_dont_wait_for_a_slow_first_read_of_apple_health(client, monkeypatch):
    async def slow(_hub):
        await asyncio.sleep(SLOW_S)
        return {"readiness": {"score": 80, "band": "Primed"}, "recent": []}

    monkeypatch.setattr(gym_api, "_read_health", slow)
    rid = _routine(client)
    started = time.monotonic()
    assert client.get("/api/v1/gym").status_code == 200
    assert client.get("/api/v1/gym/plan", params={"routine": rid}).status_code == 200
    assert time.monotonic() - started < SLOW_S  # each waited 1.5 s at most, not the whole read


def test_a_quick_first_read_is_still_used(client, monkeypatch):
    async def quick(_hub):
        return {"readiness": {"score": 80, "band": "Primed"}, "recent": []}

    monkeypatch.setattr(gym_api, "_read_health", quick)
    plan = client.get("/api/v1/gym/plan", params={"routine": _routine(client)}).json()
    assert plan["readiness"] == {"score": 80, "band": "Primed"}


def test_the_plan_doesnt_wait_for_the_watchs_effort(client, monkeypatch):
    monkeypatch.setattr(gym_api, "_read_health", lambda _hub: asyncio.sleep(0, result={}))
    asked = []

    async def slow_effort(hub, doc):
        asked.append(1)
        await asyncio.sleep(SLOW_S)
        return doc

    monkeypatch.setattr(gym_api, "_refresh_effort", slow_effort)
    started = time.monotonic()
    assert client.get("/api/v1/gym/plan", params={"routine": _routine(client)}).status_code == 200
    assert time.monotonic() - started < SLOW_S and asked == [1]


def test_finishing_doesnt_wait_for_a_slow_sirisai_and_it_gets_the_workout_after(client, monkeypatch):
    sent: list[str] = []

    async def slow_post(hub, path, **kw):
        await asyncio.sleep(SLOW_S / 2)
        sent.append(path)
        return {}

    monkeypatch.setattr(gym_api.sirisai_api, "post", slow_post)
    started = time.monotonic()
    r = client.post("/api/v1/gym/sessions", json=WORKOUT)
    assert time.monotonic() - started < SLOW_S  # three calls of 2 s each would be 6 s
    assert r.status_code == 200 and r.json()["ai_pending"] is False  # still going, not known to have failed
    assert store.load().sessions[0].ai_pending  # marked until SirisAI has it, so a restart doesn't lose it
    assert client.get("/api/v1/gym/sirisai").json()["count"] == 1
    for _ in range(80):
        if not store.load().sessions[0].ai_pending:
            break
        client.get("/api/v1/gym/sirisai")  # lets the event loop run the send
        time.sleep(0.1)
    assert not store.load().sessions[0].ai_pending
    assert "/siris/health/gym/session" in sent


def test_a_quick_sirisai_is_reported_as_it_was(client, monkeypatch):
    async def down(hub, path, **kw):
        raise RuntimeError("SirisAI unreachable")

    monkeypatch.setattr(gym_api.sirisai_api, "post", down)
    r = client.post("/api/v1/gym/sessions", json=WORKOUT)
    assert r.json()["ai_pending"] is True
    waiting = client.get("/api/v1/gym").json()["ai_waiting"]
    assert waiting == {"count": 1, "oldest": "2026-11-10", "every_minutes": 5}


def test_send_now_sends_the_waiting_workouts(client, monkeypatch):
    up = {"ok": False}

    async def post(hub, path, **kw):
        if not up["ok"]:
            raise RuntimeError("SirisAI unreachable")
        return {}

    monkeypatch.setattr(gym_api.sirisai_api, "post", post)
    client.post("/api/v1/gym/sessions", json=WORKOUT)
    assert client.post("/api/v1/gym/sirisai/send").json() == {"sent": 0, "count": 1, "oldest": "2026-11-10", "every_minutes": 5}
    up["ok"] = True
    assert client.post("/api/v1/gym/sirisai/send").json() == {"sent": 1, "count": 0, "oldest": None, "every_minutes": 5}


def test_a_whole_workout_from_the_plan_to_history(client, monkeypatch, tmp_path):
    """12.35: the gym's whole path in one go, as on the phone: today's plan, the workout in progress shared with the
    Watch, finish, then history, the exercise's page, the next plan, and SirisAI getting it."""
    monkeypatch.setattr(gym_api, "_read_health", lambda _hub: asyncio.sleep(0, result={}))
    sent: list[str] = []

    async def post(hub, path, **kw):
        sent.append(path)
        return {}

    monkeypatch.setattr(gym_api.sirisai_api, "post", post)
    rid = _routine(client)
    plan = client.get("/api/v1/gym/plan", params={"routine": rid}).json()
    first = plan["exercises"][0]
    assert plan["day"] == 0 and first["sets"] >= 1
    session = {"id": "j1", "title": plan["title"], "started_at": "2026-12-10T07:00:00+11:00", "routine_id": rid, "day": plan["day"],
               "entries": [{"exercise": first["exercise"], "sets": [{"weight": 60, "reps": 8, "done": True, "at": "2026-12-10T07:05:00+11:00"}]}]}
    put = client.put("/api/v1/gym/active", json={"session": session, "plan": plan, "by": "web"})
    assert put.status_code == 200
    assert client.get("/api/v1/gym/active").json()["session"]["id"] == "j1"  # what the Watch and the PC see
    done = client.post("/api/v1/gym/sessions", json={**session, "ended_at": "2026-12-10T08:00:00+11:00"})
    assert done.status_code == 200 and done.json()["summary"]["sets"] == 1 and done.json()["ai_pending"] is False
    assert client.delete("/api/v1/gym/active", params={"id": "j1"}).status_code == 200
    assert client.get("/api/v1/gym/active").json()["session"] is None
    assert [s["id"] for s in client.get("/api/v1/gym/sessions").json()["sessions"]] == ["j1"]
    assert client.get(f"/api/v1/gym/exercises/{first['exercise']}").json()["last"] is not None
    nxt = client.get("/api/v1/gym/plan", params={"routine": rid}).json()
    assert nxt["day"] == 1  # the next day of the routine
    assert "/siris/health/gym/session" in sent and not store.load().sessions[0].ai_pending
