"""Plants: named from a photo, a watering cycle by place and season, rain and heat outside, and the daily reminder."""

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
from app.plants import service, species
from app.push import actions, smart, store as push_store
from app.tasks import service as tasks
from tests.test_hub import AUTH, ENV

TODAY = date(2026, 12, 24)  # summer
JPEG = b"\xff\xd8\xff\xe0a-plant"
P = "/api/v1/plants"


class World:
    def __init__(self) -> None:
        self.today = TODAY
        self.fallen, self.coming, self.high = 0.0, 0.0, 24.0
        self.forecasts = 0
        self.scan = httpx.Response(200, json={"name": "Swiss cheese plant", "species": "Monstera deliciosa", "sure": "high", "others": ["Philodendron"],
                                              "thirst": "high", "light": "Bright", "tip": "Wipe the leaves."})

    def hours(self) -> list[dict]:
        return [{"time": f"{(self.today + timedelta(days=d)).isoformat()}T{h:02d}:00", "temperature_c": self.high if h == 14 else 15.0,
                 "rain_mm": self.coming if (d, h) == (1, 9) else 0, "rain_chance_percent": 0} for d in range(3) for h in range(24)]


@pytest.fixture
def world(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_PLANTS_PATH", str(tmp_path / "plants.json"))
    monkeypatch.setenv("SIRISOS_PUSH_ACTIONS_PATH", str(tmp_path / "used.json"))
    w = World()
    monkeypatch.setattr(tasks, "today", lambda: w.today)
    monkeypatch.setattr(push_store, "sent", lambda: set())

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/siris/hub/v1/forecast/hourly":
            w.forecasts += 1
            return httpx.Response(200, json={"hours": w.hours(), "past_rain_mm": w.fallen})
        if request.url.path in ("/siris/plants/identify", "/siris/plants/check-up"):
            assert JPEG in request.content
            return w.scan
        return httpx.Response(404, json={"detail": "Not Found"})

    monkeypatch.setattr(hub_service, "transport", httpx.MockTransport(handler))
    reset_hub(ENV)
    service.forget_weather()
    yield w
    service.forget_weather()


@pytest.fixture
def client(world):
    return TestClient(app)


def add(client, name="Monstera", place="inside", **more) -> dict:
    r = client.post(P, headers=AUTH, json={"name": name, "place": place, **more})
    assert r.status_code == 200, r.text
    return next(p for p in r.json()["plants"] if p["id"] == r.json()["added"])


def one(client, plant_id) -> dict:
    service.forget_weather()
    return next(p for p in client.get(P, headers=AUTH).json()["plants"] if p["id"] == plant_id)


def push(at="08:05", day=None) -> list[dict]:
    service.forget_weather()
    h, m = map(int, at.split(":"))
    return asyncio.run(service.push_message(get_hub(), datetime.combine(day or tasks.today(), datetime.min.time(), tzinfo=zone()).replace(hour=h, minute=m)))


# -- the photo --

def test_a_scan_fills_in_the_details_and_saves_nothing(client):
    got = client.post(f"{P}/scan", headers=AUTH, files={"file": ("p.jpg", JPEG, "image/jpeg")}).json()
    assert (got["name"], got["species"], got["sure"], got["tip"]) == ("Swiss cheese plant", "Monstera deliciosa", "high", "Wipe the leaves.")
    assert got["thirst"] == "medium"  # what's known of a monstera, over the photo's guess
    assert client.get(P, headers=AUTH).json()["plants"] == []


def test_a_plant_nobody_has_listed_takes_the_photos_reading(client, world):
    world.scan = httpx.Response(200, json={"name": "Odd thing", "thirst": "dry"})
    assert client.post(f"{P}/scan", headers=AUTH, files={"file": ("p.jpg", JPEG)}).json()["thirst"] == "dry"
    world.scan = httpx.Response(200, json={"name": "Odd thing", "thirst": "buckets"})
    assert client.post(f"{P}/scan", headers=AUTH, files={"file": ("p.jpg", JPEG)}).json()["thirst"] is None


@pytest.mark.parametrize("answer, status, says", [
    (httpx.Response(404, json={"detail": "Not Found"}), 502, "needs an update"),
    (httpx.Response(422, json={"detail": "Couldn't tell what plant that is."}), 422, "Couldn't tell"),
    (httpx.Response(409, json={"detail": "Reading photos needs a vision model."}), 502, "vision model"),
    (httpx.Response(500, text="oops"), 502, "Fill it in below"),
])
def test_a_scan_that_fails_says_why(client, world, answer, status, says):
    world.scan = answer
    r = client.post(f"{P}/scan", headers=AUTH, files={"file": ("p.jpg", JPEG)})
    assert r.status_code == status and says in r.json()["detail"]


def test_photos_are_kept_served_and_checked(client):
    p = add(client)
    assert client.post(f"{P}/{p['id']}/photo", headers=AUTH, files={"file": ("x.png", b"\x89PNG")}).status_code == 422
    assert client.post(f"{P}/{p['id']}/photo", headers=AUTH, files={"file": ("x.jpg", JPEG)}).status_code == 200
    photo = one(client, p["id"])["photo"]
    assert client.get(f"{P}/photos/{photo}", headers=AUTH).content == JPEG
    assert client.get(f"{P}/photos/{photo}").status_code in (401, 403)
    assert client.get(f"{P}/photos/..%2Fplants", headers=AUTH).status_code == 404
    assert client.post(f"{P}/nope/photo", headers=AUTH, files={"file": ("x.jpg", JPEG)}).status_code == 404


def test_common_plants_are_known_by_either_name():
    assert species.look_up("Dracaena trifasciata")["thirst"] == "low"
    assert species.look_up(None, "Mother-in-law's tongue")["thirst"] == "low"
    assert species.look_up("Christmas cactus")["thirst"] == "medium" and species.look_up("Golden barrel cactus")["thirst"] == "dry"
    assert species.look_up("Peace Lily")["thirst"] == "high"
    assert species.look_up("Peacock feather") is None and species.look_up("", None) is None


# -- the cycle --

def test_inside_or_outside_has_to_be_said(client):
    assert client.post(P, headers=AUTH, json={"name": "Fern"}).status_code == 422
    assert client.post(P, headers=AUTH, json={"name": "  ", "place": "inside"}).status_code == 422


def test_the_cycle_depends_on_place_and_season(client, world):
    inside, outside = add(client, last_watered="2026-12-20"), add(client, "Lemon tree", "outside", last_watered="2026-12-23")
    assert (inside["every"], inside["due_on"], inside["days"], inside["state"]) == (7, "2026-12-27", 3, "ok")
    assert outside["every"] == 3
    world.today = date(2026, 7, 10)
    assert one(client, inside["id"])["every"] == 12 and one(client, outside["id"])["every"] == 9
    assert [service.season(date(2026, m, 1)) for m in (2, 3, 6, 9, 12)] == ["summer", "autumn", "winter", "spring", "summer"]


def test_every_cycle_is_shorter_outside_in_warmth_and_for_thirstier_plants():
    for at in range(4):
        for where in ("inside", "outside"):
            days = [service.CYCLES[t][where][at] for t in ("dry", "low", "medium", "high")]
            assert days == sorted(days, reverse=True)
    for places in service.CYCLES.values():
        assert all(o < i for i, o in zip(places["inside"], places["outside"]))
        assert all(d[0] == min(d) and d[2] == max(d) for d in places.values())


def test_your_own_number_replaces_it_and_clearing_goes_back(client):
    p = add(client, last_watered="2026-12-20")
    client.patch(f"{P}/{p['id']}", headers=AUTH, json={"every_days": 10})
    assert (one(client, p["id"])["every"], one(client, p["id"])["recommended"]) == (10, 7)
    client.patch(f"{P}/{p['id']}", headers=AUTH, json={"every_days": None})
    assert one(client, p["id"])["every"] == 7


def test_watered_damp_and_removed(client):
    p = add(client)
    assert p["state"] == "due"  # never watered as far as SirisOS knows
    r = client.post(f"{P}/damp", headers=AUTH, json={"ids": [p["id"]]}).json()
    assert r["plants"][0]["due_on"] == "2026-12-26" and r["due"] == []
    client.patch(f"{P}/{p['id']}", headers=AUTH, json={"name": "Monty", "last_watered": None})
    assert one(client, p["id"])["due_on"] == "2026-12-26"  # a new name doesn't undo that
    r = client.post(f"{P}/watered", headers=AUTH, json={"ids": [p["id"]]}).json()
    assert r["plants"][0]["last_watered"] == "2026-12-24" and r["plants"][0]["due_on"] == "2026-12-31"
    assert client.post(f"{P}/watered", headers=AUTH, json={"ids": [p["id"]], "on": "2026-12-25"}).status_code == 422
    assert client.post(f"{P}/watered", headers=AUTH, json={"ids": ["nope"]}).status_code == 404
    assert client.delete(f"{P}/{p['id']}", headers=AUTH).json()["plants"] == []
    assert client.delete(f"{P}/{p['id']}", headers=AUTH).status_code == 404


# -- outside: rain and heat --

def test_rain_counts_as_a_watering_only_where_it_reaches(client, world):
    out = add(client, "Rose", "outside", last_watered="2026-12-20")
    under = add(client, "Fern on the porch", "outside", last_watered="2026-12-20", rain=False)
    inside = add(client, "Basil", "inside", last_watered="2026-12-10")
    assert all(one(client, p["id"])["state"] == "due" for p in (out, under, inside))
    world.fallen = 8
    got = one(client, out["id"])
    assert got["state"] == "ok" and got["due_on"] == "2026-12-27" and got["why"] == "The rain watered it."
    assert one(client, under["id"])["state"] == "due" and one(client, inside["id"])["state"] == "due"
    world.fallen = 4
    assert one(client, out["id"])["state"] == "due"


def test_rain_is_remembered_once_it_leaves_the_forecast(client, world):
    out = add(client, "Rose", "outside", last_watered="2026-12-20")
    world.fallen = 12
    assert push() == []
    world.today, world.fallen = date(2026, 12, 26), 0
    assert one(client, out["id"])["state"] == "ok" and one(client, out["id"])["due_on"] == "2026-12-27"


def test_one_thats_due_waits_for_rain_thats_coming(client, world):
    out = add(client, "Rose", "outside", last_watered="2026-12-20")
    world.coming = 9
    got = one(client, out["id"])
    assert got["state"] == "rain" and "9 mm" in got["why"] and push() == []


def test_a_hot_day_brings_it_forward_a_day(client, world):
    out = add(client, "Rose", "outside", last_watered="2026-12-22")
    daily = add(client, "Basil", "outside", thirst="high", last_watered="2026-12-24")
    assert one(client, out["id"])["state"] == "ok"
    world.high = 36
    assert one(client, out["id"])["state"] == "due" and "36°" in one(client, out["id"])["why"]
    assert one(client, daily["id"])["state"] == "ok"  # done today already


def test_the_forecast_is_only_asked_for_when_something_is_outside(client, world):
    add(client)
    client.get(P, headers=AUTH)
    assert world.forecasts == 0
    add(client, "Rose", "outside")
    client.get(P, headers=AUTH)
    assert world.forecasts == 1


def test_no_forecast_leaves_the_days_to_decide(client, world, monkeypatch):
    monkeypatch.setattr(world, "hours", lambda: None)
    assert one(client, add(client, "Rose", "outside", last_watered="2026-12-20")["id"])["state"] == "due"


# -- the reminder --

def test_one_reminder_names_every_plant_and_its_buttons_work(client, world):
    a, b = add(client, last_watered="2026-12-17"), add(client, "Rose", "outside", last_watered="2026-12-19")
    add(client, "Cactus", thirst="dry", last_watered="2026-12-23")
    world.today = date(2026, 12, 25)
    assert push("07:59") == []
    [m] = push()
    assert m["key"] == "plants:2026-12-25" and m["title"] == "Water Rose and Monstera" and m["url"] == "/plants"
    assert m["body"] == "Inside: Monstera · Outside: Rose. Rose and Monstera were due before today."
    token = actions.verify(actions.sign(m["target"], m["actions"], m["title"], m["body"], m["url"]))
    assert asyncio.run(actions.perform(get_hub(), token, "done")) in ("Watered: Monstera and Rose.", "Watered: Rose and Monstera.")
    assert {one(client, p["id"])["last_watered"] for p in (a, b)} == {"2026-12-25"} and push() == []


def test_still_damp_from_the_notification(client, world):
    p = add(client, last_watered="2026-12-10")
    world.today = date(2026, 12, 25)
    [m] = push()
    assert "Left for 2 days" in asyncio.run(actions.perform(get_hub(), {"t": m["target"], "a": m["actions"]}, "snooze"))
    assert one(client, p["id"])["due_on"] == "2026-12-27"


def test_when_it_doesnt_remind(client, world, monkeypatch):
    add(client)
    assert push() == []  # added today
    world.today = date(2026, 12, 25)
    assert push()
    client.put(f"{P}/settings", headers=AUTH, json={"at": "18:30"})
    assert push() == [] and push("18:30")
    assert client.put(f"{P}/settings", headers=AUTH, json={"at": "25:00"}).status_code == 422
    client.put(f"{P}/settings", headers=AUTH, json={"on": False})
    assert push("18:30") == []
    client.put(f"{P}/settings", headers=AUTH, json={"on": True})
    monkeypatch.setattr(push_store, "sent", lambda: {"plants:2026-12-25"})
    assert push("18:30") == []


def test_a_held_reminder_is_dropped_once_theyre_watered(client, world):
    p = add(client, last_watered="2026-12-10")
    world.today = date(2026, 12, 25)
    msgs = push()
    assert asyncio.run(smart.still_true(get_hub(), msgs, world.today)) == msgs
    client.post(f"{P}/watered", headers=AUTH, json={"ids": [p["id"]]})
    assert asyncio.run(smart.still_true(get_hub(), msgs, world.today)) == []


def test_many_plants_stay_readable():
    some = [{"name": n} for n in ("Fern", "Rose", "Basil", "Mint", "Olive", "Fig")]
    assert service.names(some[:1]) == "Fern" and service.names(some[:4]) == "Fern, Rose, Basil and Mint"
    assert service.names(some) == "Fern, Rose, Basil and 3 more"


# -- NEXT_VERSION: a check-up, and every photo kept --

SICK = {"looks": "unwell", "seen": "Yellow lower leaves, wet soil.", "problems": [{"what": "Too much water", "why": "The soil is wet", "do": "Let it dry out", "sure": "medium"}],
        "water": "less", "look_again_days": 14}


def look(client, plant_id, answer=None, world=None):
    if answer is not None:
        world.scan = answer
    return client.post(f"{P}/{plant_id}/check-up", headers=AUTH, files={"file": ("p.jpg", JPEG, "image/jpeg")})


def test_a_check_up_is_kept_with_its_photo_and_suggests_a_cycle(client, world):
    p = add(client)  # every 7 days inside in summer
    got = next(x for x in look(client, p["id"], httpx.Response(200, json=SICK), world).json()["plants"] if x["id"] == p["id"])
    c = got["check"]
    assert (c["looks"], c["water"], c["every_days"], c["again_on"], c["problems"][0]["do"]) == ("unwell", "less", 10, "2027-01-07", "Let it dry out")
    assert got["photo"] == got["photos"][-1]["id"] and got["photos"][-1]["on"] == "2026-12-24" and got["every"] == 7
    # Taking the suggestion changes the cycle; leaving it only stops asking.
    got = client.patch(f"{P}/{p['id']}", headers=AUTH, json={"every_days": 10, "check": "taken"}).json()["plants"][0]
    assert got["every"] == 10 and got["check"]["every_days"] is None and got["check"]["seen"]
    assert client.delete(f"{P}/{p['id']}/check-up", headers=AUTH).json()["plants"][0]["check"] is None


@pytest.mark.parametrize("answer, status, says", [
    (httpx.Response(404, json={"detail": "Not Found"}), 502, "needs an update before it can check a plant"),
    (httpx.Response(422, json={"detail": "That doesn't look like a plant."}), 422, "look like a plant"),
])
def test_a_check_up_that_fails_keeps_nothing(client, world, answer, status, says):
    p = add(client)
    r = look(client, p["id"], answer, world)
    assert r.status_code == status and says in r.json()["detail"]
    assert one(client, p["id"])["photos"] == [] and one(client, p["id"])["check"] is None
    assert look(client, "nope").status_code == 404


def test_a_reading_that_makes_no_sense_is_made_safe(client, world):
    p = add(client)
    odd = {"looks": "dreadful", "water": "buckets", "problems": ["x", {"what": "Mites"}], "look_again_days": 900}
    c = look(client, p["id"], httpx.Response(200, json=odd), world).json()["plants"][0]["check"]
    assert (c["looks"], c["water"], c["every_days"], len(c["problems"])) == ("watch", "same", None, 1) and c["again_on"] == "2027-02-22"


@pytest.mark.parametrize("water, now, want", [("more", 7, 5), ("more", 2, 1), ("more", 1, None), ("less", 1, 2), ("less", 180, 180), ("same", 7, None)])
def test_the_suggested_cycle(water, now, want):
    assert service.suggested(water, now) == want


def test_every_photo_is_kept_and_one_can_go(client, world):
    p = add(client)
    service.save_photo(p["id"], JPEG, TODAY)
    doc = service.load()
    doc.plants[0].photos = []  # as it was before they were all kept
    service.save(doc)
    world.today = TODAY + timedelta(days=90)
    client.post(f"{P}/{p['id']}/photo", headers=AUTH, files={"file": ("p.jpg", JPEG, "image/jpeg")})
    got = one(client, p["id"])
    assert [x["on"] for x in got["photos"]] == ["2026-12-24", "2027-03-24"]
    first, last = (x["id"] for x in got["photos"])
    import os
    os.utime(service.photo_path(first), (1, 1))
    service.tidy_photos(service.load())
    assert service.photo_path(first).is_file()  # old, but part of how it's grown
    got = client.delete(f"{P}/{p['id']}/photos/{last}", headers=AUTH).json()["plants"][0]
    assert got["photo"] == first and len(got["photos"]) == 1
    assert client.delete(f"{P}/{p['id']}/photos/{last}", headers=AUTH).status_code == 404


def test_told_to_look_again_on_the_day(client, world, monkeypatch):
    p = add(client, last_watered=TODAY.isoformat())
    look(client, p["id"], httpx.Response(200, json={**SICK, "look_again_days": 3}), world)
    assert push() == []
    (m,) = push(day=TODAY + timedelta(days=3))
    assert m["key"] == "plant-check:2026-12-27" and m["title"] == "How is Monstera going?"
    monkeypatch.setattr(push_store, "sent", lambda: {m["key"]})
    assert push(day=TODAY + timedelta(days=3)) == []
