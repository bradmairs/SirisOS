"""12.8: a walk for each good window."""

from datetime import timedelta

from app.trails import explore, plan, service
from tests.test_trails import START, folder, hae_workout, track  # noqa: F401


def test_walk_time_and_drive() -> None:
    assert plan.walk_hours(12, 600) == 4.0 and plan.walk_hours(None, None) == 1.2
    assert plan.drive_minutes([-37.78, 145.03], [-37.78, 145.031]) == 0               # from home
    assert 85 <= plan.drive_minutes([-37.78, 145.03], [-37.38, 145.75]) <= 100          # ~78 km away


def test_a_wishlist_track_when_theres_time_else_a_favourite() -> None:
    wish = {"source": "wishlist", "id": "x1", "name": "Big Track", "walk_hours": 4.0, "drive_min": 60}
    loop = {"source": "favourite", "id": "g1", "name": "Creek loop", "walk_hours": 1.2, "drive_min": 0, "times": 12}
    assert plan.pick(7, [wish, loop], False, set())["id"] == "x1"           # 4 h + 2 h driving fits 7 h
    assert plan.pick(4, [wish, loop], False, set())["id"] == "g1"           # it doesn't fit 4
    assert plan.pick(7, [wish, loop], True, set())["id"] == "g1"            # recovering: the short one
    assert plan.pick(7, [wish, loop], False, {"x1"})["id"] == "g1"          # each walk once a weekend
    assert plan.pick(0.5, [wish, loop], False, set()) is None


def test_windows_get_walks_from_your_own(monkeypatch) -> None:
    body = {"data": {"workouts": [hae_workout("Outdoor Walk", 70, START + timedelta(days=d), track(start=START + timedelta(days=d))) for d in range(3)]}}
    service.from_auto_export(body)
    explore._save_wishes([{"id": "x_0000000001", "osm": "R1", "name": "Far Hike", "kind": "track", "center": [-37.40, 145.70], "km": 10.0,
                           "ascent_m": 300, "lines": [], "area": [], "done": None, "where": "Victoria"}])
    windows = [{"date": "2024-03-09", "start": "08:00", "end": "12:00", "hours": 4, "span_hours": 8}, {"date": "2024-03-10", "start": "15:00", "end": "17:00", "hours": 2}]
    monkeypatch.setattr(plan, "weather_there", lambda item, day, start, end: {"low_c": 14, "high_c": 19, "rain_chance": 10, "ok": True, "sky": "Clear", "icon": "☀️", "wind_kmh": 10})
    plan.fill(windows, recover=False)
    assert windows[0]["walk"]["name"] == "Far Hike" and windows[0]["walk"]["weather_there"]["high_c"] == 19
    assert windows[1]["walk"]["source"] == "favourite" and windows[1]["walk"]["times"] == 3
