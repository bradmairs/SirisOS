"""12.41.0: work trips a reading at a time, asked for on Home and by notification."""

from __future__ import annotations

from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.entrypoint import app
from app.tax import car, odometer
from tests.test_hub import AUTH

WED = "2026-12-23"  # a Wednesday
THU = "2026-12-24"
O = "/api/v1/tax/car/odometer"


def at(day: str, hhmm: str) -> datetime:
    return datetime.fromisoformat(f"{day}T{hhmm}:00")


@pytest.fixture
def store(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_TAX_CAR_PATH", str(tmp_path / "tax-car.json"))


def test_wednesday_asks_for_the_start_from_6_and_the_end_from_8pm(store):
    assert odometer.ask(at(WED, "05:59")) is None
    a = odometer.ask(at(WED, "06:00"))
    assert a["kind"] == "start" and a["date"] == WED and a["time"] == "06:00"
    assert odometer.push_message(at(WED, "06:00"))[0]["key"] == f"odometer:start:{WED}"
    odometer.start({"km": 81000}, at(WED, "06:10").date())
    assert odometer.ask(at(WED, "12:00")) is None  # driving: nothing to ask until 8 pm
    assert odometer.ask(at(WED, "19:59")) is None
    end = odometer.ask(at(WED, "20:00"))
    assert end["kind"] == "end" and end["start_km"] == 81000
    assert "81,000" in odometer.push_message(at(WED, "20:00"))[0]["body"]
    trip = odometer.finish({"km": 81384})
    assert trip["km"] == 384 and trip["date"] == WED
    assert [t["km"] for t in car.load()["trips"]] == [384]
    assert odometer.ask(at(WED, "21:00")) is None  # logged: done for the day


def test_thursday_asks_at_8_and_7pm_and_other_days_not_at_all(store):
    assert odometer.ask(at(THU, "07:59")) is None
    assert odometer.ask(at(THU, "08:00"))["kind"] == "start"
    odometer.start({"km": 81384}, at(THU, "08:00").date())
    assert odometer.ask(at(THU, "18:59")) is None
    assert odometer.ask(at(THU, "19:00"))["kind"] == "end"
    assert odometer.ask(at("2026-12-22", "09:00")) is None  # Tuesday


def test_a_trip_left_open_is_asked_for_next_day_and_not_driving_stops_the_ask(store):
    odometer.start({"km": 81000}, at(WED, "06:00").date())
    assert odometer.ask(at(THU, "06:00"))["kind"] == "end"  # yesterday's, at once
    odometer.cancel()
    odometer.not_driving(THU)
    assert odometer.ask(at(THU, "09:00")) is None


def test_the_end_reading_must_be_more_than_the_start(store):
    odometer.start({"km": 81000}, at(WED, "06:00").date())
    with pytest.raises(ValueError):
        odometer.finish({"km": 80000})
    with pytest.raises(ValueError):
        odometer.start({"km": "abc"}, at(WED, "06:00").date())


def test_routes_and_days(store):
    c = TestClient(app)
    r = c.get(O, headers=AUTH).json()
    assert [(d["name"], d["start"], d["end"]) for d in r["days"]] == [("Wednesday", "06:00", "20:00"), ("Thursday", "08:00", "19:00")]
    assert c.post(f"{O}/end", headers=AUTH, json={"km": 5}).status_code == 422  # nothing started
    assert c.post(f"{O}/start", headers=AUTH, json={"km": 81000}).json()["open"]["start_km"] == 81000
    done = c.post(f"{O}/end", headers=AUTH, json={"km": 81200}).json()
    assert done["trip"]["km"] == 200 and done["open"] is None
    r = c.put(f"{O}/days", headers=AUTH, json={"days": [{"day": 0, "start": "07:00", "end": "18:00"}]})
    assert [d["name"] for d in r.json()["days"]] == ["Monday"]
    assert c.put(f"{O}/days", headers=AUTH, json={"days": [{"day": 0, "start": "18:00", "end": "07:00"}]}).status_code == 422


# 12.42.0: editing the logbook

def test_a_trip_a_reading_and_the_trip_started_can_be_changed(store):
    c = TestClient(app)
    trip = c.post("/api/v1/tax/car/trips", headers=AUTH, json={"date": WED, "start_km": 81000, "end_km": 81300}).json()
    t = c.put(f"/api/v1/tax/car/trips/{trip['id']}", headers=AUTH, json={"date": THU, "end_km": 81384}).json()
    assert (t["date"], t["km"]) == (THU, 384)
    assert c.put(f"/api/v1/tax/car/trips/{trip['id']}", headers=AUTH, json={"end_km": 80000}).status_code == 422
    by_km = c.put(f"/api/v1/tax/car/trips/{trip['id']}", headers=AUTH, json={"start_km": None, "end_km": None, "km": 250}).json()
    assert by_km["km"] == 250 and by_km["start_km"] is None
    r = c.post("/api/v1/tax/car/readings", headers=AUTH, json={"date": WED, "km": 81500}).json()
    r2 = c.put(f"/api/v1/tax/car/readings/{r['id']}", headers=AUTH, json={"km": 81550, "date": THU}).json()
    assert (r2["km"], r2["date"]) == (81550, THU)
    assert c.put("/api/v1/tax/car/readings/odo_nope", headers=AUTH, json={"km": 1}).status_code == 404
    assert c.put(f"{O}/start", headers=AUTH, json={"km": 1}).status_code == 422  # nothing started
    c.post(f"{O}/start", headers=AUTH, json={"km": 81600})
    s = c.put(f"{O}/start", headers=AUTH, json={"km": 81650, "date": WED}).json()
    assert s["open"]["start_km"] == 81650 and s["open"]["date"] == WED
