"""12.7: background jobs and data feeds."""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app import jobs
from app.entrypoint import app
from tests.test_hub import AUTH


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch):
    monkeypatch.setenv("SIRISOS_JOBS_PATH", str(tmp_path / "jobs.json"))
    monkeypatch.setenv("SIRISOS_JOBS_OFF_PATH", str(tmp_path / "jobs-off.json"))
    monkeypatch.setenv("SIRISOS_TRAILS_PATH", str(tmp_path / "trails"))
    jobs._mem.clear()
    yield
    jobs._mem.clear()


def test_a_job_that_works_fails_and_stops_is_shown_that_way() -> None:
    with jobs.track("trails-weather") as note:
        note["detail"] = "60 done"
    j = {x["id"]: x for x in jobs.jobs()}
    assert j["trails-weather"]["state"] == "ok" and j["trails-weather"]["detail"] == "60 done" and j["trails-weather"]["runs"] == 1
    assert j["trails-streets"]["state"] == "waiting"
    for _ in range(3):
        with pytest.raises(RuntimeError):
            with jobs.track("trails-streets"):
                raise RuntimeError("Overpass said 502")
    j = {x["id"]: x for x in jobs.jobs()}
    assert j["trails-streets"]["state"] == "failing" and j["trails-streets"]["streak"] == 3
    assert j["trails-streets"]["last_error"]["error"] == "RuntimeError: Overpass said 502"
    later = datetime.now(timezone.utc) + timedelta(hours=1)
    assert jobs.state("trails-weather", later) == "stale"                    # 10-minute job, not run for an hour
    msgs = {m["key"].split(":")[0]: m for m in jobs.push_messages(later)}
    assert msgs["job-failing"]["title"] == "Streets explored keeps failing" and msgs["job-stale"]["url"] == "/jobs"
    jobs._mem.clear()                                                          # a restart: failures are kept on disk
    assert {x["id"]: x for x in jobs.jobs()}["trails-streets"]["state"] == "failing"
    with jobs.track("trails-streets"):
        pass
    assert {x["id"]: x for x in jobs.jobs()}["trails-streets"]["state"] == "ok"


def test_feeds_say_how_old_the_data_is(monkeypatch) -> None:
    from app.trails import service

    service.add(kind="walk", start=datetime(2026, 11, 1, 8, tzinfo=timezone.utc), end=None,
                points=[[-37.8, 145.0, None, None], [-37.79, 145.0, None, None]])
    now = datetime.now(timezone.utc)
    f = {x["id"]: x for x in jobs.feeds(now)}
    assert f["walks"]["age_hours"] < 1 and f["walks"]["stale"] is False and f["walks"]["stale_after_hours"] is None  # walks never nag
    assert jobs._feed("health", "Apple Health", (now - timedelta(hours=40)).isoformat(), 36, "/fitness", "x", now)["stale"] is True
    body = TestClient(app).get("/api/v1/jobs", headers=AUTH).json()
    assert {"jobs", "feeds", "problems"} <= set(body) and any(j["id"] == "trails" for j in body["jobs"])
    assert TestClient(app).get("/api/v1/jobs/feeds", headers=AUTH).status_code == 200


def _job(name: str, now=None) -> dict:
    return {x["id"]: x for x in jobs.jobs(now)}[name]


def test_a_job_you_turn_off_stops_running_and_isnt_a_problem():
    ran = []
    def go() -> None:
        with jobs.track("trails-weather"):
            jobs.check_on("trails-weather")
            ran.append(1)
    go()
    c = TestClient(app)
    body = c.put("/api/v1/jobs/trails-weather", json={"on": False}, headers=AUTH).json()
    j = {x["id"]: x for x in body["jobs"]}["trails-weather"]
    assert j["state"] == "off" and j["turned_off"] and j["runs"] == 1
    go()
    later = datetime.now(timezone.utc) + timedelta(days=5)
    jobs._mem.clear()                                                          # a restart: still off
    assert ran == [1] and _job("trails-weather", later)["state"] == "off"
    assert not any("trails-weather" in m["key"] for m in jobs.push_messages(later))
    c.put("/api/v1/jobs/trails-weather", json={"on": True}, headers=AUTH)
    assert _job("trails-weather", later)["state"] == "waiting"                  # not "stopped running"
    go()
    assert ran == [1, 1]


def test_turning_off_a_parent_turns_off_what_it_holds(monkeypatch):
    monkeypatch.setenv("SIRISOS_PUSH_ENABLED", "1")
    jobs.switch("push", False)
    assert jobs.is_off("reminder-bins") and _job("reminder-bins")["parent_off"] and not jobs.is_off("backup")
    jobs.switch("push", True)
    assert not jobs.is_off("reminder-bins")
    jobs.switch("backup", False)
    assert "backup" not in {f["id"] for f in jobs.feeds()}                      # no nagging about what you turned off


def test_what_cant_be_switched_says_so():
    c = TestClient(app)
    assert c.put("/api/v1/jobs/nothing", json={"on": False}, headers=AUTH).status_code == 404
    assert c.put("/api/v1/jobs/reminder-extras", json={"on": False}, headers=AUTH).status_code == 422
    assert set(jobs.WARN) | jobs.NO_SWITCH <= set(jobs.JOBS)


def test_every_reminder_listed_is_one_that_runs():
    """12.69: the timesheet reminder was removed in 12.39.1 and left on the list, so it showed as "stopped" on Home."""
    import asyncio
    from app.hub.service import Hub
    from app.push import notifier

    asyncio.run(notifier.collect(Hub({}), datetime.now(timezone.utc)))
    ran = {n.removeprefix("reminder-") for n in jobs._mem if n.startswith("reminder-")}
    assert ran == set(jobs.REMINDERS)


def test_a_reminder_turned_off_is_skipped():
    import asyncio
    from app.hub.service import Hub
    from app.push import notifier

    jobs.switch("reminder-bins", False)
    asyncio.run(notifier.collect(Hub({}), datetime.now(timezone.utc)))
    assert "reminder-bins" not in jobs._mem and "reminder-garden" in jobs._mem
