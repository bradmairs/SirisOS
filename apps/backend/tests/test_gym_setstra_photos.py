"""12.71: what My SETSTRA and SirisOS didn't keep in step yet: photos, a typed weight and body fat, and the app's settings."""

from __future__ import annotations

import os
import time

import pytest
from fastapi.testclient import TestClient

from app.entrypoint import app
from app.gym import coach, store
from tests.test_hub import AUTH

G = "/api/v1/gym"
JPEG = b"\xff\xd8\xff mine"


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_GYM_PATH", str(tmp_path / "gym.json"))
    return TestClient(app)


def send(client, photo_id: str | None = "a1b2-c3", raw: bytes = JPEG):
    data = {"date": "2026-12-20", "pose": "side"} | ({"id": photo_id} if photo_id else {})
    return client.post(f"{G}/photos", headers=AUTH, files={"file": ("p.jpg", raw, "image/jpeg")}, data=data)


def sync(client, **body):
    r = client.post(f"{G}/setstra/sync", headers=AUTH, json=body)
    assert r.status_code == 200, r.text
    return r.json()


def exported(client) -> dict:
    return client.get(f"{G}/export.json", headers=AUTH).json()


def test_a_photo_from_my_setstra_keeps_its_id_and_is_never_doubled(client):
    assert send(client).json()["id"] == "a1b2-c3"
    assert send(client, raw=b"\xff\xd8\xff again").status_code == 200
    assert [(p["id"], p["pose"]) for p in exported(client)["photos"]] == [("a1b2-c3", "side")]
    assert client.get(f"{G}/photos/a1b2-c3", headers=AUTH).content == JPEG  # the first stands
    assert send(client, "../../etc/x").status_code == 422
    assert len(send(client, None).json()["id"]) > 3  # one added here gets its own


def test_a_deleted_photo_is_kept_for_thirty_days_and_comes_back_if_the_delete_is_undone(client):
    send(client)
    before = store.load().photos
    assert client.delete(f"{G}/photos/a1b2-c3", headers=AUTH).status_code == 200
    assert exported(client)["photos"] == [] and client.get(f"{G}/photos/a1b2-c3", headers=AUTH).status_code == 404
    assert exported(client)["photos_removed"] == ["a1b2-c3.jpg"]  # so My SETSTRA deletes its copy
    aside = store.removed_photo_dir() / "a1b2-c3.jpg"
    assert aside.read_bytes() == JPEG
    doc = store.load()
    doc.photos = before  # as Server > Changes puts it back
    store.save(doc)
    assert client.get(f"{G}/photos/a1b2-c3", headers=AUTH).content == JPEG and not aside.exists()
    client.delete(f"{G}/photos/a1b2-c3", headers=AUTH)
    long_ago = time.time() - 31 * 86_400
    os.utime(aside, (long_ago, long_ago))
    send(client, "other")
    client.delete(f"{G}/photos/other", headers=AUTH)
    assert [p.name for p in store.removed_photo_dir().iterdir()] == ["other.jpg"]


def test_an_exercises_photo_has_a_new_name_each_time_and_the_old_one_is_kept_aside(client):
    def put(raw):
        return client.post(f"{G}/exercises/bench-press/photo", headers=AUTH, files={"file": ("me.jpg", raw, "image/jpeg")}).json()["photo"]

    first, second = put(b"\xff\xd8one"), put(b"\xff\xd8two")
    assert first != second and exported(client)["images"] == {"bench-press": second}
    assert client.get(f"{G}/exercises/bench-press/image", headers=AUTH).content == b"\xff\xd8two"
    assert exported(client)["photos_removed"] == [first.split(":")[1]]
    assert (store.removed_photo_dir() / first.split(":")[1]).read_bytes() == b"\xff\xd8one"


def test_a_typed_weight_and_body_fat_are_kept_and_an_older_app_never_wipes_them(client, monkeypatch):
    sync(client, measurements=[{"id": "m1", "date": "2026-12-20", "weight": 82.4, "body_fat": 17.5, "waist": 84}])
    assert exported(client)["measurements"][0]["weight"] == 82.4
    sync(client, measurements=[{"id": "m1", "date": "2026-12-20", "waist": 83}])  # an app from before 12.71 doesn't say
    m = exported(client)["measurements"][0]
    assert (m["weight"], m["body_fat"], m["waist"]) == (82.4, 17.5, 83)
    sync(client, measurements=[{"id": "m1", "date": "2026-12-20", "waist": 83, "weight": None, "body_fat": 17.5}])
    m = exported(client)["measurements"][0]
    assert (m["weight"], m["body_fat"]) == (None, 17.5)
    out = sync(client, measurements=[{"id": "m2", "date": "2026-12-21", "weight": 900}])
    assert out["skipped"] == ["measurement m2"]


def test_apple_healths_weight_comes_first_and_typed_ones_fill_the_gaps(client):
    doc = store.GymDoc(measurements=[store.Measurement(date="2026-12-01", weight=83), store.Measurement(date="2026-12-10", weight=82)])
    assert coach.bodyweight(doc) == 82 and coach.bodyweight(doc, 81.5) == 81.5
    series = coach.weights(doc, [{"date": "2026-12-10", "weight": 82.3, "trend": 82.5}])
    assert [(w["date"], w["kg"], bool(w.get("typed"))) for w in series] == [("2026-12-01", 83, True), ("2026-12-10", 82.3, False)]


def test_the_apps_settings_are_the_same_in_both(client):
    assert client.get(f"{G}/setstra/app", headers=AUTH).json() == {"settings": {}}
    assert client.put(f"{G}/setstra/app", headers=AUTH, json={"unit": "lb"}).status_code == 409  # nothing to change yet
    out = sync(client, app={"unit": "lb", "distance": None, "today": ["workout", "week"], "rest_mode": "heartTarget", "rest_heart_target": 115,
                            "pictures": {"squat": "none"}, "warmup_sets": 9, "new_one": True})
    assert out["skipped"] == ["app warmup_sets", "app new_one"]
    kept = exported(client)["app_settings"]
    assert kept["unit"] == "lb" and kept["distance"] is None and kept["today"] == ["workout", "week"] and "warmup_sets" not in kept
    assert exported(client)["settings"]["unit"] == "kg"  # SirisOS's own weights stay in kilograms
    got = client.put(f"{G}/setstra/app", headers=AUTH, json={"rest_mode": "time"}).json()["settings"]
    assert got["rest_mode"] == "time" and got["unit"] == "lb"
    assert client.put(f"{G}/setstra/app", headers=AUTH, json={"rest_mode": "never"}).status_code == 422
    assert exported(client)["app_settings"]["rest_mode"] == "time"
