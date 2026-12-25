"""12.88.0: the plan for a very hot day, the evening before."""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from app.brief.service import zone
from app.entrypoint import app
from app.hub import service as hub_service
from app.hub.service import get_hub, reset_hub
from app.outdoors import hot_day
from app.plants import service as plants
from app.push import store as push_store
from app.routines import api as routines_api
from tests.test_hub import AUTH, ENV

EVE = datetime(2026, 12, 25, 17, 5, tzinfo=zone())
HOT = [22, 21, 20, 19, 18, 18, 19, 22, 25, 28, 31, 34, 36, 38, 39, 39, 38, 35, 31, 27, 25, 23, 22, 21]


def hours(temps=HOT, rain=0.0, days=3) -> list[dict]:
    return [{"time": f"{(EVE.date() + timedelta(days=d)).isoformat()}T{h:02d}:00", "temperature_c": temps[h] if d == 1 else 20.0,
             "rain_mm": rain if (d, h) == (1, 4) else 0} for d in range(days) for h in range(24)]


@pytest.fixture
def world(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_HOT_DAY_PATH", str(tmp_path / "hot.json"))
    monkeypatch.setenv("SIRISOS_PLANTS_PATH", str(tmp_path / "plants.json"))
    monkeypatch.setattr(push_store, "sent", lambda: set())
    state = {"hours": hours(), "now": EVE}
    monkeypatch.setattr(routines_api, "_now", lambda: state["now"])
    monkeypatch.setattr(hub_service, "transport", httpx.MockTransport(
        lambda r: httpx.Response(200, json={"hours": state["hours"]}) if r.url.path.endswith("/forecast/hourly") and state["hours"] else httpx.Response(503)))
    reset_hub(ENV)
    hot_day.forget_weather()
    plants.save(plants.Document(plants=[
        plants.Plant(id="l", name="Lemon tree", place="outside", thirst="medium"), plants.Plant(id="c", name="Cactus", place="outside", thirst="dry"),
        plants.Plant(id="f", name="Fern", place="inside", thirst="high")]))
    yield TestClient(app, headers=AUTH), state
    hot_day.forget_weather()


def ask(client) -> dict:
    hot_day.forget_weather()
    r = client.get("/api/v1/hot-day")
    assert r.status_code == 200, r.text
    return r.json()


def test_the_evening_before(world):
    client, _ = world
    p = ask(client)["plan"]
    assert (p["high_c"], p["close_by"], p["open_from"], p["tomorrow"]) == (39, "08:00", "21:00", True)
    assert p["run"] == {"start": "05:00", "end": "07:00", "temp_c": 19, "skip": False} and p["plants"] == ["Lemon tree"]
    assert p["text"] == ["Close the windows and blinds by 8am.", "Extra water for Lemon tree.", "Coolest for a run: 5am to 7am, up to 19°."]


def test_not_a_very_hot_day_or_switched_off(world):
    client, state = world
    state["hours"] = hours([t - 8 for t in HOT])
    assert ask(client)["plan"] is None
    client.put("/api/v1/hot-day", json={"hot_c": 30})
    assert ask(client)["plan"]["high_c"] == 31
    client.put("/api/v1/hot-day", json={"on": False})
    assert ask(client) == {"settings": {"on": False, "hot_c": 30}, "plan": None}
    assert client.put("/api/v1/hot-day", json={"hot_c": 5}).status_code == 422


def test_a_night_that_never_cools_down(world):
    client, state = world
    state["hours"] = hours([t + 11 for t in HOT])
    p = ask(client)["plan"]
    assert p["close_by"] is None and p["run"]["skip"] and p["open_from"] is None and p["open_next_day"] == "00:00"
    assert p["text"][0].startswith("Keep the windows") and "Too hot to run" in p["text"][-1]


def test_rain_on_the_way_waters_the_plants(world):
    client, state = world
    state["hours"] = hours(rain=8)
    assert ask(client)["plan"]["plants"] == []


def test_on_the_day_until_three_and_no_forecast(world):
    client, state = world
    state["now"] = EVE + timedelta(days=1) - timedelta(hours=9)  # 8am on the day
    p = ask(client)["plan"]
    assert p["high_c"] == 39 and not p["tomorrow"]
    state["now"] = EVE + timedelta(days=1)  # that evening: about the day after, which is mild
    assert ask(client)["plan"] is None
    state["hours"] = None
    assert ask(client)["unavailable"]


def test_one_notification_at_five(world, monkeypatch):
    push = lambda at: asyncio.run(hot_day.push_message(get_hub(), at))  # noqa: E731
    assert push(EVE.replace(hour=16)) == []
    (m,) = push(EVE)
    assert m["title"] == "39° tomorrow" and m["body"].startswith("Close the windows") and m["key"] == "hot-day:2026-12-26"
    monkeypatch.setattr(push_store, "sent", lambda: {m["key"]})
    assert push(EVE) == []


def test_half_a_day_of_forecast_is_not_a_plan():
    assert hot_day.plan(hours()[:27], date(2026, 12, 26), 35) is None


def test_a_warm_midnight_isnt_when_to_close_up():
    """The night before was hot too: 26 at midnight, 18 by five, warm again at nine."""
    p = hot_day.plan(hours([26, 25, 23, 21, 19, 18, 19, 21, 23, 26, 29, 32, 35, 37, 39, 39, 38, 35, 31, 28, 26, 24, 23, 22]), date(2026, 12, 26), 35)
    assert p["close_by"] == "09:00"


def test_no_run_is_suggested_for_hours_that_have_gone():
    day = date(2026, 12, 26)
    assert hot_day.plan(hours(), day, 35)["run"]["start"] == "05:00"
    later = hot_day.plan(hours(), day, 35, from_hour=9)["run"]
    assert int(later["start"][:2]) >= 9
    assert hot_day.plan(hours(), day, 35, from_hour=20)["run"] is None


def test_too_hot_all_day_says_the_coolest_it_gets():
    run = hot_day.plan(hours([30, 30, 30, 30, 30, 29, 31, 33, 35, 36, 37, 38, 39, 40, 41, 41, 40, 39, 38, 36, 34, 33, 32, 31]), date(2026, 12, 26), 35)["run"]
    assert run["skip"] and run["temp_c"] == 29


def test_one_missed_answer_doesnt_hide_the_card(monkeypatch):
    from app.outdoors import weather

    answers, clock = [{"hours": [1]}, None, {"hours": [2]}, None], [1000.0]

    async def hourly(*_a, **_k):
        return answers.pop(0)

    monkeypatch.setattr(weather, "hourly", hourly)
    monkeypatch.setattr(weather.time, "monotonic", lambda: clock[0])
    kept = weather.Kept(days=3)

    def at(seconds: float):
        clock[0] = 1000.0 + seconds
        return asyncio.run(kept.get(None))

    assert at(0) == at(60) == {"hours": [1]}
    assert at(1801) == {"hours": [1]}  # no answer: the last one stands
    assert at(1801 + 121) == {"hours": [2]}  # and it asks again in two minutes, not half an hour
    assert at(1922 + 3 * 3600 + 1) is None  # but not for ever
