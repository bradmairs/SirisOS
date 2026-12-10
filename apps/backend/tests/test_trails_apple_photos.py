"""12.31: walk photos from Apple Photos, sent by the iPhone app."""

from datetime import timedelta

from app.trails import apple_photos, service, tools
from tests.test_trails import START, folder, hae_workout, track  # noqa: F401

JPEG = b"\xff\xd8\xff\xe0" + b"1" * 100


def test_the_phone_is_told_which_walks_want_photos_and_each_comes_once() -> None:
    (walk,) = service.from_auto_export({"data": {"workouts": [hae_workout("Outdoor Walk", 75, START, track(start=START))]}})
    (want,) = apple_photos.wanted(START + timedelta(days=2))["walks"]
    assert want["id"] == walk["id"] and want["room"] == 20 and want["have"] == [] and 1 < len(want["route"]) <= apple_photos.ROUTE_POINTS
    assert apple_photos.wanted(START + timedelta(days=30))["walks"] == []          # long over: left alone

    taken = (START + timedelta(minutes=10)).isoformat()
    first = tools.add_photo(walk["id"], JPEG, JPEG, taken, None, None, 4032, 3024, apple="ABC/L0/001")
    assert first["source"] == "apple" and not first.get("skipped")
    again = tools.add_photo(walk["id"], JPEG, JPEG, taken, None, None, apple="ABC/L0/001")
    assert again["skipped"] and again["id"] == first["id"]
    assert len(service.detail(walk["id"])["photos"]) == 1
    (want,) = apple_photos.wanted(START + timedelta(days=2))["walks"]
    assert want["have"] == ["ABC/L0/001"] and want["room"] == 19

    tools.remove_photo(walk["id"], first["id"])                                     # removed: not brought back
    assert tools.add_photo(walk["id"], JPEG, JPEG, taken, None, None, apple="ABC/L0/001")["skipped"]
    assert service.detail(walk["id"])["photos"] == []
    (want,) = apple_photos.wanted(START + timedelta(days=2))["walks"]
    assert want["have"] == ["ABC/L0/001"]


def test_the_routes_the_app_uses(monkeypatch) -> None:
    from fastapi.testclient import TestClient

    from app.entrypoint import app
    from tests.test_hub import AUTH

    (walk,) = service.from_auto_export({"data": {"workouts": [hae_workout("Outdoor Walk", 75, START, track(start=START))]}})
    monkeypatch.setattr(apple_photos, "DAYS", 10_000)
    c = TestClient(app)
    body = c.get("/api/v1/trails/apple-photos?days=60", headers=AUTH).json()
    assert {"walks", "near_minutes", "near_route_m"} <= set(body)
    files = {"photo": ("a.jpg", JPEG, "image/jpeg"), "thumb": ("t.jpg", JPEG, "image/jpeg")}
    data = {"taken": (START + timedelta(minutes=5)).isoformat(), "apple": "XYZ/L0/001", "w": "4032", "h": "3024"}
    one = c.post(f"/api/v1/trails/{walk['id']}/photos", headers=AUTH, files=files, data=data).json()
    two = c.post(f"/api/v1/trails/{walk['id']}/photos", headers=AUTH, files=files, data=data).json()
    assert one["apple"] == "XYZ/L0/001" and two["skipped"] and two["id"] == one["id"]
