"""Time off: Home stays out of work between two dates, then goes back by itself."""

from datetime import date, datetime, timedelta, timezone

import jwt
import pytest
from fastapi.testclient import TestClient

from app.assist import dayplan
from app.home import context, schedule
from app.main import app
from app.tasks import service as tasks
from app.work import day as work_day
from app.work import service as work

OFF = {"start": "2026-12-25", "end": "2027-01-05"}


@pytest.fixture(autouse=True)
def _files(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_WORK_PATH", str(tmp_path / "work.json"))
    monkeypatch.setenv("SIRISOS_HOME_SCHEDULE_PATH", str(tmp_path / "home.json"))
    monkeypatch.setenv("SIRISOS_TASKS_PATH", str(tmp_path / "tasks.json"))


def _auth() -> dict[str, str]:
    now = datetime.now(timezone.utc)
    token = jwt.encode({"sub": "brad", "iat": now, "exp": now + timedelta(hours=1), "iss": "sirisos-api"},
                       "change-this-development-secret", algorithm="HS256")
    return {"Authorization": f"Bearer {token}"}


def _take_off():
    schedule.save(schedule.Schedule.model_validate({"time_off": [OFF]}))


def _at(d: str, h: int = 11) -> datetime:
    return datetime.fromisoformat(d).replace(hour=h, tzinfo=tasks.zone())


def test_the_break_is_there_by_itself_and_ends_by_itself(monkeypatch):
    monkeypatch.delenv("SIRISOS_BUILT_IN_TIME_OFF", raising=False)
    # A schedule saved before time off existed gets it too, with its own times kept.
    old = schedule.Schedule().model_dump(mode="json")
    old.pop("time_off")
    old["weekday"]["day"] = "09:15"
    schedule.json_store.write(schedule._path(), old)
    assert schedule.load().weekday.day == "09:15"
    assert schedule.phase(_at("2026-12-28")) == schedule.phase(_at("2027-01-05")) == "weekend"
    assert schedule.phase(_at("2027-01-06")) == "work"
    # Once removed it stays removed.
    schedule.save(schedule.load().model_copy(update={"time_off": []}))
    assert schedule.phase(_at("2026-12-28")) == "work"


@pytest.mark.anyio
async def test_home_and_the_day_plan_leave_work_out(monkeypatch):
    async def nothing(*a, **k):
        return None

    monkeypatch.setattr("app.hub.sirisai_api.get", nothing)
    _take_off()
    assert (await context.current(None, _at("2026-12-29")))["phase"] == "weekend"
    assert (await context.current(None, _at("2027-01-06")))["phase"] == "work"
    tasks.add(tasks.store.Task(title="Send the RFI", area="work", due="2026-12-29"))
    tasks.add(tasks.store.Task(title="Mow the lawn", area="personal", due="2026-12-29"))
    off = await tasks.collect(None, date(2026, 12, 29))
    assert [t["title"] for t in off["groups"]["today"]] == ["Mow the lawn"] and off["hidden_work"] == 1
    assert (await tasks.collect(None, date(2027, 1, 6)))["hidden_work"] == 0
    assert (await work._tasks(None, date(2026, 12, 29)))["counts"]["today"] == 1, "the Work page still has them"
    plan = await dayplan.today(None, _at("2026-12-29"))
    assert [b["title"] for b in plan["blocks"]] == ["Mow the lawn"]


def test_work_is_off_but_its_hours_and_flexi_are_untouched():
    days = [{"start": "07:00", "end": "15:00"}] * 7
    work.save_settings({"hours_by_day": days})
    before = work_day.expected(date(2026, 12, 29))
    _take_off()
    assert schedule.phase(_at("2027-01-03")) == "weekend", "even a day you usually work"
    assert work.hours(_at("2026-12-29"))["workday"] is False and work.wrapup_due(_at("2026-12-29", 15)) is False
    assert work.hours(_at("2027-01-06"))["workday"] is True and work.wrapup_due(_at("2027-01-06", 15)) is True
    assert work.next_workday(date(2026, 12, 24)) == date(2027, 1, 6)
    assert work.settings()["hours_by_day"] == days and work_day.expected(date(2026, 12, 29)) == before


def test_a_timed_work_task_still_alerts():
    _take_off()
    tasks.add(tasks.store.Task(title="Call the contractor", area="work", due="2026-12-29", time="10:30"))
    assert [t.title for t in tasks.due_now(_at("2026-12-29"))] == ["Call the contractor"]


def test_an_older_page_keeps_it_and_the_wrong_way_round_is_refused():
    client = TestClient(app, headers=_auth())
    _take_off()
    body = client.get("/api/v1/home/schedule").json()
    assert body["time_off"] == [OFF]
    old = {k: v for k, v in body.items() if k != "time_off"}
    assert client.put("/api/v1/home/schedule", json=old).json()["time_off"] == [OFF]
    assert client.put("/api/v1/home/schedule", json={**body, "time_off": [{"start": "2027-01-05", "end": "2027-01-01"}]}).status_code == 422
    assert client.put("/api/v1/home/schedule", json={**body, "time_off": []}).json()["time_off"] == []
