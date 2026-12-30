"""12.44: the 8-hour sleep plan: the 2027 sleep goals, measured as averages, the plan's routes, and lights-out
replacing SirisOS's own wind-down nudge."""

from __future__ import annotations

import asyncio
import json
from datetime import date, datetime

import httpx
import pytest
from fastapi.testclient import TestClient

from app.entrypoint import app
from app.goals import service
from app.hub import service as hub_service
from app.hub.service import reset_hub
from app.nudges import service as nudges
from tests.test_hub import AUTH, ENV

SEEN: list[tuple[str, str, dict]] = []


def handler(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if path == "/siris/hub/v1/health/days":
        return httpx.Response(200, json={"guest_mode": False, "days": [
            {"date": "2026-12-31", "metrics": {"sleep_hours": 4, "rested": 1}},  # last year: not counted
            {"date": "2027-01-02", "metrics": {"sleep_hours": 7.5, "rested": 4}},
            {"date": "2027-01-03", "metrics": {"sleep_hours": 8.25}},
            {"date": "2027-01-04", "metrics": {"sleep_hours": 7.75, "rested": 3}}]})
    if path == "/siris/hub/v1/health/sleep-debt":  # 12.59
        body = json.loads(request.content or b"{}")
        SEEN.append((request.method, path, body))
        if body.get("target_h") == 9.5:
            return httpx.Response(422, json={"detail": "The sleep target is between 6 and 10 hours."})
        return httpx.Response(200, json={"guest_mode": False, "target_h": body.get("target_h", 7.5), "in_readiness": body.get("in_readiness", True),
                                         "updated_at": body.get("updated_at", "2026-12-20T09:00:00Z"), "changed": request.method == "PUT", "rescored": 3})
    if path in ("/siris/hub/v1/health/tags", "/siris/hub/v1/health/tags/list", "/siris/hub/v1/health/readiness/app"):  # 12.62
        body = json.loads(request.content or b"{}")
        SEEN.append((request.method, path + (f"?{request.url.query.decode()}" if request.url.query else ""), body))
        if path.endswith("app"):
            return httpx.Response(200, json={"guest_mode": False, "kept": len(body["days"]), "days": len(body["days"]), "used": True})
        tags = [{"key": "late_caffeine", "label": "Late caffeine", "on": body.get("tags", {}).get("late_caffeine", True),
                 "source": "you" if "late_caffeine" in body.get("tags", {}) else "apple_health"}]
        return httpx.Response(200, json={"guest_mode": False, "date": body.get("date", "2027-01-04"), "tags": tags})
    if path == "/siris/hub/v1/health/tags/history":
        SEEN.append((request.method, f"{path}?{request.url.query.decode()}", {}))
        return httpx.Response(200, json={"guest_mode": False, "first": "2026-01-05", "evenings": [{"date": "2027-01-02", "tags": [], "yours": False, "sleep_h": 7.5, "readiness": 80, "rested": 4}]})
    if path == "/siris/hub/v1/health/readiness/logged":
        return httpx.Response(200, json={"guest_mode": False, "days": [{"day": "2027-01-04", "drinks": 2.0, "rested": None, "cap": 60, "tagged": False}]})
    if path == "/siris/hub/v1/health/notes/7" and request.method == "DELETE":
        return httpx.Response(200, json={"guest_mode": False, "removed": 7})
    if path == "/siris/hub/v1/health/charge/app":  # 12.69
        SEEN.append((request.method, path, json.loads(request.content)))
        return httpx.Response(200, json={"guest_mode": False, "kept": True, "day": "2027-01-04"})
    if path in ("/siris/hub/v1/health/sleep-plan", "/siris/hub/v1/health/rested"):
        body = json.loads(request.content or b"{}")
        SEEN.append((request.method, path, body))
        if path.endswith("rested"):
            return httpx.Response(200, json={"guest_mode": False, "date": "2027-01-05", "rating": body["rating"], "pct": body["rating"] * 20})
        return httpx.Response(200, json={"guest_mode": False, "plan": {"on": body.get("on", True), "bed": "22:15"}})
    return httpx.Response(404)


@pytest.fixture
def setup(monkeypatch, tmp_path):
    for env, name in (("SIRISOS_GOALS_PATH", "goals.json"), ("SIRISOS_TRENDS_PATH", "t.json"), ("SIRISOS_CAREER_PATH", "c.json"),
                      ("SIRISOS_TASKS_PATH", "tasks.json"), ("SIRISOS_WRAPUP_PATH", "w.json")):
        monkeypatch.setenv(env, str(tmp_path / name))
    monkeypatch.setattr(hub_service, "transport", httpx.MockTransport(handler))
    reset_hub(ENV)
    SEEN.clear()


def overview(year=2027, today=date(2027, 1, 5)):
    return asyncio.run(service.overview(hub_service.get_hub(), year, today))


def test_the_2027_sleep_goals_are_added_once_and_averaged(setup, monkeypatch):
    monkeypatch.setenv("SIRISOS_BUILT_IN_GOALS", "1")
    body = overview()
    sleep, rested, _, _ = body["goals"]  # then the toothbrush goal (test_toothbrush_goal.py) and the mood one (test_mood_goal.py)
    assert sleep["title"] == "Sleep 8 hours a night on average" and sleep["category"] == "health" and sleep["unit"] == "h"
    assert (sleep["value"], sleep["percent"], sleep["state"]) == (7.83, 98, "behind")  # under 8 hours: behind, however early
    assert (rested["value"], rested["percent"], rested["state"]) == (70.0, 100, "on_track")  # his goal is 70% now, 80% before
    # Deleted once, it stays deleted.
    service.delete(2027, rested["id"])
    assert [g["title"] for g in overview()["goals"]] == ["Sleep 8 hours a night on average", "Use my electric toothbrush at least 80% of nights",
                                                       "Average mood of Slightly Pleasant"]


def test_an_average_at_target_is_on_track_until_the_year_is_over(setup):
    service.add(2027, service.Goal(title="Sleep 7.5", kind="sleep_avg_h", target=7.5))
    assert overview()["goals"][0]["state"] == "on_track"
    assert overview(today=date(2028, 1, 2))["goals"][0]["state"] == "done"


def test_before_the_year_starts_an_average_is_not_yet_not_zero(setup):
    service.add(2027, service.Goal(title="Sleep 8", kind="sleep_avg_h", target=8))
    goal = overview(today=date(2026, 12, 18))["goals"][0]
    assert goal["value"] is None and goal["state"] == "open" and goal["starts"] == "2027-01-01"  # 12.53


def test_built_in_goals_stay_out_when_turned_off(setup):
    assert overview()["goals"] == []


def test_the_plan_and_rested_routes_go_to_sirisai(setup):
    with TestClient(app) as client:
        plan = client.put("/api/v1/health/sleep-plan", headers=AUTH, json={"wake": "06:30", "target_h": 8})
        assert plan.status_code == 200 and plan.json()["plan"]["bed"] == "22:15"
        assert client.put("/api/v1/health/sleep-plan", headers=AUTH, json={"wake": "6.30"}).status_code == 422
        rested = client.post("/api/v1/health/rested", headers=AUTH, json={"rating": 4})
        assert rested.json()["pct"] == 80
        assert client.post("/api/v1/health/rested", headers=AUTH, json={"rating": 6}).status_code == 422
    assert SEEN == [("PUT", "/siris/hub/v1/health/sleep-plan", {"wake": "06:30", "target_h": 8, "clear_wake": False}),
                    ("POST", "/siris/hub/v1/health/rested", {"rating": 4})]


def test_no_wind_down_nudge_when_the_plan_is_on(monkeypatch):
    from app.health import service as health

    async def plan_on(hub, on=None):
        return {"bedtime": {"bedtime": "22:15", "text": "8 hours", "plan": True}}

    async def plan_off(hub, on=None):
        return {"bedtime": {"bedtime": "22:15", "text": "Bed by 22:15", "plan": False}}

    async def no_tasks(hub, today):
        return {"groups": {"overdue": [], "today": []}}

    async def no_events(hub, start, end):
        return {"events": []}

    from app.calendar import service as calendar
    from app.tasks import service as tasks

    monkeypatch.setattr(tasks, "collect", no_tasks)
    monkeypatch.setattr(calendar, "events", no_events)
    monkeypatch.setattr(nudges, "enabled", lambda: True)
    now = datetime(2027, 1, 5, 22, 0)
    monkeypatch.setattr(health, "overview", plan_on)
    assert asyncio.run(nudges.messages(None, now)) == []
    monkeypatch.setattr(health, "overview", plan_off)
    assert [m["title"] for m in asyncio.run(nudges.messages(None, now))] == ["Time to start winding down"]


def test_the_sleep_debt_settings_go_to_sirisai(setup):
    """12.59: SirisOS's Settings and My SETSTRA both read and change them through here; SirisAI keeps the newer."""
    SEEN.clear()
    with TestClient(app) as client:
        got = client.get("/api/v1/health/sleep-debt", headers=AUTH).json()
        assert (got["target_h"], got["in_readiness"]) == (7.5, True)
        put = client.put("/api/v1/health/sleep-debt", headers=AUTH, json={"in_readiness": False, "updated_at": "2026-12-20T10:00:00Z"}).json()
        assert put["in_readiness"] is False and put["rescored"] == 3
        assert client.put("/api/v1/health/sleep-debt", headers=AUTH, json={"target_h": 11}).status_code == 422
        assert client.put("/api/v1/health/sleep-debt", headers=AUTH, json={"target_h": 9.5}).status_code == 422
    assert SEEN == [("GET", "/siris/hub/v1/health/sleep-debt", {}),
                    ("PUT", "/siris/hub/v1/health/sleep-debt", {"in_readiness": False, "updated_at": "2026-12-20T10:00:00Z"}),
                    ("PUT", "/siris/hub/v1/health/sleep-debt", {"target_h": 9.5})]


def test_yesterdays_tags_and_my_setstras_readiness_go_to_sirisai(setup):
    """12.62: the morning card's tags, and My SETSTRA's kept mornings so SirisOS shows the very score the app does."""
    SEEN.clear()
    with TestClient(app) as client:
        got = client.get("/api/v1/health/tags", headers=AUTH).json()
        assert got["tags"][0] == {"key": "late_caffeine", "label": "Late caffeine", "on": True, "source": "apple_health"}
        put = client.put("/api/v1/health/tags", headers=AUTH, json={"date": "2027-01-04", "tags": {"late_caffeine": False}}).json()
        assert put["tags"][0]["on"] is False and put["tags"][0]["source"] == "you"
        assert client.get("/api/v1/health/tags?date=2027-01-03", headers=AUTH).status_code == 200
        day = {"day": "2027-01-04", "score": 93, "band": "Primed", "parts": []}
        kept = client.put("/api/v1/health/readiness/app", headers=AUTH, json={"days": [day], "signature": "7.50:on", "app_version": "0.83.0"}).json()
        assert kept == {"guest_mode": False, "kept": 1, "days": 1, "used": True}
    assert [s[:2] for s in SEEN] == [("GET", "/siris/hub/v1/health/tags"), ("PUT", "/siris/hub/v1/health/tags"),
                                     ("GET", "/siris/hub/v1/health/tags?date=2027-01-03"), ("PUT", "/siris/hub/v1/health/readiness/app")]


def test_my_setstras_charge_goes_to_sirisai_as_the_app_sent_it(setup):
    """12.69: Energy and My SETSTRA's charge are one number (Brad, 2026-12-22)."""
    SEEN.clear()
    charge = {"day": "2027-01-04", "start": 82, "woke": "2027-01-03T19:30:00Z", "app_version": "0.86.0",
              "workouts": [{"label": "Push", "at": "2027-01-03T20:00:00Z", "points": 24}]}
    with TestClient(app) as client:
        assert client.put("/api/v1/health/charge/app", headers=AUTH, json=charge).json() == {"guest_mode": False, "kept": True, "day": "2027-01-04"}
        assert client.put("/api/v1/health/charge/app", headers=AUTH, json={**charge, "start": 140}).status_code == 422
        assert client.put("/api/v1/health/charge/app", json=charge).status_code == 401
    assert SEEN == [("PUT", "/siris/hub/v1/health/charge/app", charge)]


def test_what_you_log_is_shared_with_my_setstra_and_can_be_taken_back(setup):
    """Alcohol, how rested you feel and symptoms count in readiness (Brad, 2026-12-26), the same in both."""
    with TestClient(app) as client:
        got = client.get("/api/v1/health/readiness/logged", headers=AUTH).json()
        assert got["days"] == [{"day": "2027-01-04", "drinks": 2.0, "rested": None, "cap": 60, "tagged": False}]
        assert client.get("/api/v1/health/readiness/logged").status_code == 401
        assert client.delete("/api/v1/health/notes/7", headers=AUTH).json()["removed"] == 7
        gone = client.delete("/api/v1/health/notes/8", headers=AUTH)
        assert gone.status_code == 502 and "already gone" in gone.json()["detail"]
        assert client.delete("/api/v1/health/notes/7").status_code == 401
        # Only a drink goes back.
        assert client.post("/api/v1/health/log", headers=AUTH, json={"kind": "water", "amount": -250}).status_code == 422
        assert client.post("/api/v1/health/log", headers=AUTH, json={"kind": "alcohol", "amount": -1}).status_code != 422


def test_a_suggested_tag_can_be_added_or_turned_down(setup):
    """12.73: the list of tags looks after itself, and you have the last word."""
    client = TestClient(app)
    SEEN.clear()
    assert client.put("/api/v1/health/tags/list", headers=AUTH, json={"key": "worked_late", "action": "add"}).status_code == 200
    assert client.put("/api/v1/health/tags/list", headers=AUTH, json={"key": "worked_late", "action": "eat"}).status_code == 422
    assert [s[:2] for s in SEEN] == [("PUT", "/siris/hub/v1/health/tags/list")]


def test_earlier_tags_are_listed_and_an_answer_is_taken_back(setup):
    with TestClient(app) as client:
        got = client.get("/api/v1/health/tags/history?days=28&until=2027-01-02", headers=AUTH).json()
        assert got["evenings"][0]["date"] == "2027-01-02" and got["first"] == "2026-01-05"
        for bad in ("days=90", "until=yesterday"):
            assert client.get(f"/api/v1/health/tags/history?{bad}", headers=AUTH).status_code == 422
        assert client.put("/api/v1/health/tags", headers=AUTH, json={"date": "2027-01-02", "tags": {"alcohol": None, "nap": True}}).status_code == 200
    assert SEEN == [("GET", "/siris/hub/v1/health/tags/history?days=28&until=2027-01-02", {}),
                    ("PUT", "/siris/hub/v1/health/tags", {"tags": {"alcohol": None, "nap": True}, "date": "2027-01-02"})]


def test_the_gps_drinks_go_by_the_alcohol_tag():
    from app.health import gp

    got = gp._drinks({"a": {"alcohol_drinks": 3.0, "tag_alcohol": 0.0}, "b": {"tag_alcohol": 1.0}, "c": {"alcohol_drinks": 1.0, "tag_alcohol": 1.0}, "d": {"alcohol_drinks": 4.0}, "e": {"steps": 9.0}})
    assert [m.get("alcohol_drinks") for m in got.values()] == [0.0, 2.0, 1.0, 4.0, None]
