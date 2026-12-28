"""5.4: power use: today's kWh from meters or power, the live view, Your year."""

from __future__ import annotations

from datetime import date

import httpx
import pytest
from fastapi.testclient import TestClient

from app.entrypoint import app
from app.hub import service as hub_service
from app.hub.service import reset_hub
from app.power import service
from tests.test_hub import AUTH, ENV

DAY = date(2026, 10, 30)
USAGE = {"configured": True, "house_watts": 1250.0, "solar_watts": None, "house_meter": None,
         "power": [{"entity_id": "sensor.dishwasher_power", "name": "Dishwasher power", "watts": 1800}],
         "meters": []}


def handler(request: httpx.Request) -> httpx.Response:
    if request.url.path == "/siris/hub/v1/energy/usage":
        return httpx.Response(200, json=USAGE)
    return httpx.Response(404)


@pytest.fixture
def setup(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_POWER_PATH", str(tmp_path / "p.json"))
    monkeypatch.setattr(hub_service, "transport", httpx.MockTransport(handler))
    reset_hub(ENV)


def test_house_meter_wins_and_a_reset_is_not_negative(setup):
    doc = service.load()
    u = {**USAGE, "house_meter": "sensor.house_energy",
         "meters": [{"entity_id": "sensor.house_energy", "kwh": 1000.0}, {"entity_id": "sensor.plug", "kwh": 5.0}]}
    service.record(doc, u, DAY, 0)
    u["meters"][0]["kwh"] = 1008.5
    assert service.record(doc, u, DAY, 600)["kwh"] == 8.5
    u["meters"][0]["kwh"] = 2.0  # the meter was replaced
    service.record(doc, u, DAY, 1200)
    u["meters"][0]["kwh"] = 3.0
    day = service.record(doc, u, DAY, 1800)
    assert day["kwh"] == 9.5 and day["method"] == "house meter"


def test_without_meters_the_power_is_integrated(setup):
    doc = service.load()
    service.record(doc, {**USAGE, "house_watts": 1000.0}, DAY, 0)
    assert service.record(doc, {**USAGE, "house_watts": 3000.0}, DAY, 1800)["kwh"] == 1.0  # 2 kW average for half an hour
    # A long gap isn't guessed.
    assert service.record(doc, {**USAGE, "house_watts": 3000.0}, DAY, 1800 + 7200)["kwh"] == 1.0
    no_house = {**USAGE, "house_watts": None}
    other = service.record(doc, no_house, date(2026, 10, 31), 0)
    assert other["kwh"] == 0 and other["method"] == "devices"  # what the devices use, not the house


def test_api_and_months(setup):
    doc = service.load()
    doc["days"] = {"2026-09-30": {"kwh": 12.0}, "2026-10-01": {"kwh": 10.5}, "2026-10-02": {"kwh": 9.0}}
    service.save(doc)
    assert service.by_month() == {"2026-09": 12.0, "2026-10": 19.5}
    body = TestClient(app).get("/api/v1/power", headers=AUTH).json()
    assert body["configured"] and body["house_watts"] == 1250 and body["power"][0]["name"] == "Dishwasher power"


def test_by_device_and_what_stays_on_overnight(setup):
    """6.2: the day's biggest users, and the overnight floor with a year's cost."""
    doc = service.load()
    u = {"configured": True, "house_watts": 300.0, "house_meter": "sensor.house_energy",
         "power": [{"entity_id": "sensor.rack_power", "name": "Server rack", "watts": 120}, {"entity_id": "sensor.tv_power", "name": "TV", "watts": 4}],
         "meters": [{"entity_id": "sensor.house_energy", "name": "House", "kwh": 100.0}, {"entity_id": "sensor.dryer_energy", "name": "Dryer", "kwh": 50.0}]}
    service.record(doc, u, DAY, 0, hour=2)
    u2 = {**u, "house_watts": 260.0, "power": [{"entity_id": "sensor.rack_power", "name": "Server rack", "watts": 110}, {"entity_id": "sensor.tv_power", "name": "TV", "watts": 3}],
          "meters": [{"entity_id": "sensor.house_energy", "name": "House", "kwh": 112.0}, {"entity_id": "sensor.dryer_energy", "name": "Dryer", "kwh": 53.0}]}
    day = service.record(doc, u2, DAY, 1800, hour=3)
    top = service.top_devices(day)
    assert [t["name"] for t in top] == ["Dryer", "Server rack", "TV"]
    assert top[0]["kwh"] == 3.0 and top[0]["share"] == 25 and top[1]["kwh"] == 0.06  # 115 W for half an hour
    # Daytime samples don't lower the overnight floor.
    service.record(doc, {**u2, "house_watts": 90.0}, DAY, 3600, hour=14)
    on = service.always_on(doc["days"], DAY, tariff=0.30)
    assert on["watts"] == 260.0 and on["kwh_year"] == 2278 and on["cost_year"] == 683
    assert [d["name"] for d in on["devices"]] == ["Server rack"]  # the TV's 3 W is under the line


def _u(watts=(), meters=(), **more):
    return {"configured": True, "house_watts": None, "house_meter": None, "power": [{"entity_id": e, "name": n, "watts": w} for e, n, w in watts],
            "meters": [{"entity_id": e, "name": n, "kwh": k} for e, n, k in meters], **more}


def test_an_idle_meter_doesnt_hide_the_power_sensors(setup):
    """One plug's meter used to be enough for every power sensor to be left out of the day."""
    doc = service.load()
    for at in (0, 1800):
        day = service.record(doc, _u([("sensor.heater_power", "Heater Power", 2000), ("sensor.tv_power", "TV Current consumption", 100)],
                                     [("sensor.blanket_month", "Blanket This month's consumption", 0.4), ("sensor.tv_energy", "TV Total consumption", 9.0)]), DAY, at)
    # The heater has no meter, and the TV's isn't moving: both count by their power.
    assert day["method"] == "devices" and day["kwh"] == 1.05
    assert [(t["name"], t["kwh"]) for t in service.top_devices(day)] == [("Heater", 1.0), ("TV", 0.05)]


def test_a_plug_with_three_meters_counts_once(setup):
    doc = service.load()
    for at, k in ((0, 0.0), (1800, 1.5)):
        day = service.record(doc, _u([("sensor.heater_w", "Heater Current consumption", 3000)],
                                     [("sensor.heater_today", "Heater Today\u2019s consumption", 0.2 + k), ("sensor.heater_month", "Heater This month's consumption", 30 + k),
                                      ("sensor.heater_total", "Heater Total consumption", 400 + k), ("sensor.solar", "Solar production", 80 + k * 4),
                                      ("sensor.fridge_energy", "Fridge Energy", 50 + k / 5), ("sensor.fridge_saved", "Fridge Energy saved", 7 + k), ("sensor.fridge_diff", "Fridge Energy difference", k)]), DAY, at)
    assert day["kwh"] == 1.8 and {t["name"]: t["kwh"] for t in service.top_devices(day)} == {"Heater": 1.5, "Fridge": 0.3}


def test_two_devices_with_the_same_name_both_count(setup):
    doc = service.load()
    for at in (0, 1800):
        day = service.record(doc, _u([("sensor.a", "Lamp", 100), ("sensor.b", "Lamp", 100)]), DAY, at)
    assert day["kwh"] == 0.1


def test_the_houses_own_sensor_beats_added_up_plugs_and_isnt_a_device(setup):
    doc = service.load()
    for at in (0, 1800):
        day = service.record(doc, _u([("sensor.grid", "House Power", 1000), ("sensor.tv", "TV Power", 100)], [("sensor.plug", "Plug Energy", 5.0)],
                                     house_watts=1000.0, house_power="sensor.grid", rate=0.3), DAY, at)
    assert day["kwh"] == 0.5 and day["method"] == "house power" and [t["name"] for t in service.top_devices(day)] == ["TV"]
    # Not answering for a sample: the day isn't swapped for the plugs' figure.
    assert service.record(doc, _u([("sensor.tv", "TV Power", 100)]), DAY, 2400)["kwh"] == 0.5
    assert service.tariff(doc) == 0.3 and service.covers(doc["days"], DAY)["whole_house"]


def test_days_saved_the_old_way_are_worked_out_again(setup):
    """The rule for a changed calculation: what's already saved is worked out again, once, on the first start."""
    old = {"method": "meters", "kwh": 3.0, "first": {"m1": 0, "m2": 0}, "last": {"m1": 1.5, "m2": 1.5}, "used": {},
           "meter_devices": {"first": {"m1": 0, "m2": 10}, "last": {"m1": 1.5, "m2": 11.5}, "used": {}},
           "names": {"m1": "Heater Today's consumption", "m2": "Heater This month's consumption", "p": "TV Power"},
           "devices": {"m1": 1.5, "m2": 1.5, "p": 0.7}, "night_devices": {"p": 20.0}}
    house = {"method": "house meter", "kwh": 20.0, "names": {}, "devices": {}}
    added = {"method": "power", "kwh": 0.7, "watts": 90.0, "device_watts": {"p": 90.0}, "names": {"p": "TV Power"}, "devices": {"p": 0.7}}
    grid = {**added, "kwh": 9.0, "watts": 800.0}
    from app.services import json_store

    json_store.write(service._path(), {"days": {"2026-10-26": old, "2026-10-27": house, "2026-10-28": added, "2026-10-29": grid, "2026-10-30": {"kwh": 5.0}}})
    doc = service.load()
    d = doc["days"]
    assert d["2026-10-26"]["kwh"] == 2.2 and d["2026-10-26"]["devices"] == {"m1": 1.5, "p": 0.7} and d["2026-10-26"]["names"]["p"] == "TV"
    assert [d[f"2026-10-{n}"]["kwh"] for n in (27, 28, 29, 30)] == [20.0, 0.7, 9.0, 5.0]
    assert [d[f"2026-10-{n}"]["method"] for n in (26, 28, 29)] == ["devices", "devices", "house power"]
    service.save(doc)
    assert service.load() == doc  # once is enough
    # The day it's updated on carries on from where it was.
    u = _u([("p", "TV Power", 100)], [("m1", "Heater Today's consumption", 2.0), ("m2", "Heater This month's consumption", 12.0)])
    assert service.record(doc, u, date(2026, 10, 26), 0)["kwh"] == 2.7


def test_a_month_of_next_to_nothing_isnt_shown(setup):
    doc = service.load()
    doc["days"] = {"2026-09-30": {"kwh": 0.04}, "2026-10-01": {"kwh": 10.5}}
    service.save(doc)
    assert service.by_month() == {"2026-10": 10.5}
