"""Mindful minutes from Apple Health tick the meditation habit wherever habits are shown or reminded about."""

from __future__ import annotations

import asyncio
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.entrypoint import app
from app.hub import sirisai_api
from app.mind import service as mind
from app.push import events
from tests.test_hub import AUTH


@pytest.fixture
def health(monkeypatch, tmp_path):
    """Apple Health's days, as SirisAI gives them; `asked` counts how often."""
    monkeypatch.setenv("SIRISOS_MIND_PATH", str(tmp_path / "mind.json"))
    monkeypatch.setattr(mind, "_look_at", 0.0)
    state = {"minutes": 0, "asked": 0, "body": True}

    async def get(hub, path, params=None, timeout=20.0):
        if path != "/siris/hub/v1/health/days" or (params or {}).get("days") != 14:
            return None
        state["asked"] += 1
        return {"days": [{"date": mind.today().isoformat(), "metrics": {"mindful_minutes": state["minutes"]}}]} if state["body"] else None

    monkeypatch.setattr(sirisai_api, "get", get)
    for name in ("Meditate", "Stretch"):
        mind.add_habit(name)
    return state


def evening() -> datetime:
    from app.brief.service import zone

    return datetime.now(zone()).replace(hour=20, minute=0)


def remind() -> list[dict]:
    return asyncio.run(events.habits(None, evening()))


def today() -> dict[str, bool]:
    return {h["name"]: bool(h["today"]) for h in mind.habits()}


def test_the_widgets_show_it_done_without_opening_habits(health):
    health["minutes"] = 1
    g = TestClient(app, headers=AUTH).get("/api/v1/glance/app").json()
    assert g["habits"] == {"done": 1, "of": 2, "left": ["Stretch"]}
    assert [(h["name"], h["done"]) for h in g["habit_list"]] == [("Meditate", True), ("Stretch", False)]


def test_the_evening_reminder_leaves_it_out(health):
    health["minutes"] = 5
    [m] = remind()
    assert m["title"] == "Stretch"
    assert today() == {"Meditate": True, "Stretch": False}  # the others wait for him


def test_unticked_by_hand_stays_unticked(health):
    health["minutes"] = 5
    remind()
    mind.mark_habit(mind.habits()[0]["id"], False)
    mind.health_arrived()
    [m] = remind()
    assert m["title"] == "2 habits left today" and not today()["Meditate"]


def test_its_asked_rarely_but_at_once_when_health_sends_more(health):
    for _ in range(3):
        remind()
    assert health["asked"] == 1
    health["minutes"] = 3
    mind.health_arrived()
    remind()
    assert health["asked"] == 2 and today()["Meditate"]


def test_an_import_looks_again(health, monkeypatch):
    async def post(hub, path, json=None, timeout=60.0, headers=None):
        return {"days": {mind.today().isoformat(): {}}}

    monkeypatch.setattr(sirisai_api, "post", post)
    remind()
    health["minutes"] = 2
    assert TestClient(app, headers=AUTH).post("/api/v1/health/import/app", json={"data": {"metrics": []}}).status_code == 200
    remind()
    assert today()["Meditate"]


def test_no_answer_is_tried_again_within_a_minute_or_so_and_no_meditation_habit_asks_nothing(health, monkeypatch):
    health["body"] = None
    assert remind()[0]["title"] == "2 habits left today"
    assert 0 < mind._look_at - mind.time.monotonic() <= mind.RETRY_AFTER
    mind.change_habit(mind.habits()[0]["id"], archived=True)
    monkeypatch.setattr(mind, "_look_at", 0.0)
    remind()
    assert health["asked"] == 1


def test_sirisos_own_breathing_tool_ticks_it_at_once(health):
    mind.add_session("breathing", 90)
    assert today() == {"Meditate": True, "Stretch": False}
