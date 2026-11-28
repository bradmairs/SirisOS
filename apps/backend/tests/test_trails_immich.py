"""12.10: walk photos from Immich."""

from datetime import timedelta

import httpx

from app.trails import immich, service, tools
from tests.test_trails import START, folder, hae_workout, track  # noqa: F401

JPEG = b"\xff\xd8\xff\xe0" + b"1" * 100


def test_off_until_set_up(monkeypatch) -> None:
    monkeypatch.delenv("SIRISOS_IMMICH_URL", raising=False)
    assert not immich.configured() and immich.sync() == 0


def test_photos_taken_on_the_walk_are_added_once(monkeypatch) -> None:
    monkeypatch.setenv("SIRISOS_IMMICH_URL", "http://immich.test")
    monkeypatch.setenv("SIRISOS_IMMICH_API_KEY", "k")
    (walk,) = service.from_auto_export({"data": {"workouts": [hae_workout("Outdoor Walk", 75, START, track(start=START))]}})
    t = lambda m: (START + timedelta(minutes=m)).isoformat()  # noqa: E731
    assets = [
        {"id": "a1", "exifInfo": {"dateTimeOriginal": t(10), "latitude": -37.78, "longitude": 145.0}},     # on the route
        {"id": "a2", "exifInfo": {"dateTimeOriginal": t(15)}},                                              # no location: placed by time
        {"id": "a3", "exifInfo": {"dateTimeOriginal": t(12), "latitude": -33.86, "longitude": 151.2}},     # in Sydney: someone else's camera roll moment
    ]
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        assert request.headers["x-api-key"] == "k"
        if request.url.path == "/api/search/metadata":
            return httpx.Response(200, json={"assets": {"items": assets, "nextPage": None}})
        return httpx.Response(200, content=JPEG, headers={"content-type": "image/jpeg"})

    real = httpx.Client
    monkeypatch.setattr(immich, "_client", lambda: real(base_url="http://immich.test", headers={"x-api-key": "k"}, transport=httpx.MockTransport(handler)))
    later = START + timedelta(days=10)
    assert immich.sync(later) == 2
    photos = service.detail(walk["id"])["photos"]
    assert {p["immich"] for p in photos} == {"a1", "a2"} and all(p["at"] for p in photos)
    assert immich.sync(later + timedelta(days=1)) == 0                         # looked at once it's been a while
    tools.remove_photo(walk["id"], photos[0]["id"])                              # removed: not added back
    service.set_fields(walk["id"], immich_checked=None)
    assert immich.sync(later + timedelta(days=2)) == 0
    assert '"takenAfter"' in seen[0].content.decode() and seen[0].url.path == "/api/search/metadata"
