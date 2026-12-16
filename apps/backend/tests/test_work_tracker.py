"""12.37: the Now tracker, codewords, the day as a timeline, and hours against the contract."""

from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from app.entrypoint import app
from app.work import day as work_day, service, timesheet, tracker
from tests.test_hub import AUTH

MEL = ZoneInfo("Australia/Melbourne")
WEEK = [{"start": "08:00", "end": "16:30"}] * 5 + [None, None]


def at(d: str, hhmm: str) -> datetime:
    return datetime.fromisoformat(f"{d}T{hhmm}:00").replace(tzinfo=MEL)


@pytest.fixture
def stores(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_TIMESHEET_PATH", str(tmp_path / "timesheet.json"))
    monkeypatch.setenv("SIRISOS_WORK_PATH", str(tmp_path / "work.json"))
    service.save_settings({"hours_by_day": WEEK})
    return tmp_path


def test_switching_writes_down_what_was_running_with_its_times(stores):
    tracker.start("Pump station review", at("2026-12-14", "08:05"), code="GVW-123")
    out = tracker.start("Team meeting", at("2026-12-14", "09:35"))
    assert out["closed"]["start"] == "08:05" and out["closed"]["end"] == "09:35"
    assert out["closed"]["hours"] == 1.5 and out["closed"]["code"] == "GVW-123" and out["closed"]["from"] == "tracker"
    assert out["running"]["what"] == "Team meeting" and out["running"]["start"] == "09:35"
    s = tracker.state(at("2026-12-14", "10:05"))
    assert s["running"]["elapsed_min"] == 30 and s["today_h"] == 2.0
    # the same words again keep the code they had
    tracker.start("pump station review", at("2026-12-14", "10:05"))
    assert tracker.running()["code"] == "GVW-123"
    # a typed note still saves beside the tracker's state
    timesheet.add("Calcs 1h", None, date(2026, 12, 14))
    assert tracker.running() is not None


def test_pause_for_lunch_then_resume_and_stop(stores):
    tracker.start("Hydraulic model", at("2026-12-14", "11:00"))
    p = tracker.pause(at("2026-12-14", "12:30"))
    assert p["running"] is None and p["paused"]["what"] == "Hydraulic model" and p["closed"]["hours"] == 1.5
    tracker.resume(at("2026-12-14", "13:00"))
    s = tracker.stop(at("2026-12-14", "14:00"))
    assert s["running"] is None and s["paused"] is None and s["closed"]["start"] == "13:00"
    with pytest.raises(LookupError):
        tracker.pause(at("2026-12-14", "14:05"))


def test_entries_are_rounded_to_the_setting_but_times_stay_exact(stores):
    service.save_settings({"round_min": 15})
    tracker.start("RFI", at("2026-12-14", "08:00"))
    closed = tracker.start("Email", at("2026-12-14", "08:52"))["closed"]
    assert closed["hours"] == 0.75 and closed["end"] == "08:52"
    service.save_settings({"round_min": 6})
    closed = tracker.stop(at("2026-12-14", "08:55"))["closed"]
    assert closed["hours"] == 0.1  # three minutes is still one six-minute unit


def test_codewords_and_project_names(stores):
    tracker.save_codeword("pump", "GVW-123", "Melrose East Pump Station")
    projects = ["Cobram RWPS Building Remediation", "SPS02 Dunrobin Street Stairs Replacement"]
    assert tracker.resolve("Pump", "", projects) == {"what": "Melrose East Pump Station", "code": "GVW-123",
                                                      "project": "Melrose East Pump Station", "word": "pump"}
    assert tracker.resolve("GVW-123")["code"] == "GVW-123"
    assert tracker.resolve("cobram", "", projects)["project"] == "Cobram RWPS Building Remediation"
    assert tracker.resolve("dunrobin stairs", "", projects)["what"] == "SPS02 Dunrobin Street Stairs Replacement"
    assert tracker.resolve("co", "", projects)["project"] == ""  # too short to guess
    assert tracker.resolve("Site visit", "", projects) == {"what": "Site visit", "code": "", "project": "", "word": ""}
    assert tracker.remove_codeword("PUMP") and tracker.codewords() == []


def test_focus_on_the_running_task(stores):
    tracker.start("Design check", at("2026-12-14", "09:00"))
    s = tracker.set_focus(at("2026-12-14", "09:00"), 25)
    assert s["running"]["focus"]["minutes"] == 25 and s["running"]["focus"]["seconds_left"] == 1500
    msgs = tracker.push_message(at("2026-12-14", "09:26"))
    assert [m["title"] for m in msgs] == ["Focus block done"]
    tracker.stop(at("2026-12-14", "09:40"))
    assert service.week(date(2026, 12, 14))["focus_today"] == 25


def test_a_forgotten_timer_is_asked_about_then_stopped_at_the_finish(stores):
    tracker.start("Report", at("2026-12-14", "15:00"))
    assert tracker.push_message(at("2026-12-14", "16:20")) == []
    asked = tracker.push_message(at("2026-12-14", "16:35"))
    assert asked[0]["title"] == "Still on Report?" and asked[0]["url"] == "/work?still=1"
    stopped = tracker.push_message(at("2026-12-14", "17:31"))
    assert stopped[0]["title"] == "Timer stopped" and "16:30" in stopped[0]["body"]
    assert tracker.running() is None and timesheet.load()[-1]["hours"] == 1.5


def test_still_on_it_keeps_the_timer_going_and_yesterdays_stops_at_its_finish(stores):
    tracker.start("Report", at("2026-12-14", "15:00"))
    tracker.keep(at("2026-12-14", "16:40"))
    assert tracker.guard(at("2026-12-14", "18:00")) is None and tracker.running()
    entry = tracker.guard(at("2026-12-15", "08:00"))
    assert entry["date"] == "2026-12-14" and entry["end"] == "16:30" and entry["stopped_by"] == "guard"


def test_the_day_as_a_timeline_with_gaps_meetings_and_untimed_notes(stores):
    tracker.start("Pump", at("2026-12-14", "08:00"))
    tracker.start("Email", at("2026-12-14", "10:00"))
    tracker.stop(at("2026-12-14", "10:40"))
    timesheet.add("Calcs 1h", None, date(2026, 12, 14))
    events = [{"title": "Design review", "start": "2026-12-14T11:15:00+11:00", "end": "2026-12-14T12:00:00+11:00"},
              {"title": "Holiday", "start": "2026-12-14", "all_day": True}]
    t = work_day.timeline(date(2026, 12, 14), at("2026-12-14", "12:00"), events)
    assert [(b["start"], b["end"]) for b in t["blocks"]] == [("08:00", "10:00"), ("10:00", "10:40")]
    assert t["gaps"] == [{"start": "10:40", "end": "12:00"}]
    assert t["meetings"] == [{"title": "Design review", "start": "11:15", "end": "12:00", "logged": False}]
    assert [u["what"] for u in t["untimed"]] == ["Calcs"]
    # fill the gap with the meeting
    timesheet.add("Design review", None, date(2026, 12, 14), start="11:15", end="12:00")
    t = work_day.timeline(date(2026, 12, 14), at("2026-12-14", "12:00"), events)
    assert t["gaps"] == [{"start": "10:40", "end": "11:15"}] and t["meetings"][0]["logged"]


def test_hours_against_the_contract_and_the_flexi_balance(stores):
    service.save_settings({"lunch_min": 30, "flexi_from": "2026-12-14", "flexi_opening": 2.0})
    assert work_day.expected(date(2026, 12, 14)) == 8.0 and work_day.expected(date(2026, 12, 19)) == 0
    timesheet.add("Long day", 9.0, date(2026, 12, 14))
    timesheet.add("Short day", 7.5, date(2026, 12, 15))
    b = work_day.balance(date(2026, 12, 16), at("2026-12-16", "10:00"))
    assert b["flexi"]["hours"] == 2.5  # 2 + (9 - 8) + (7.5 - 8)
    assert b["hours_today"] == {"hours": 0, "expected": 8.0} and b["flexi"]["with_today"] == -5.5
    assert b["week"]["hours"] == 16.5 and b["week"]["expected"] == 40.0 and b["week"]["expected_so_far"] == 24.0


def test_the_tracker_routes(stores, monkeypatch):
    async def names(hub):
        return ["Melrose East Pump Station"]

    monkeypatch.setattr(service, "project_names", names)
    client = TestClient(app)
    assert client.post("/api/v1/work/tracker/start", headers=AUTH, json={}).status_code == 422
    r = client.post("/api/v1/work/tracker/start", headers=AUTH, json={"text": "melrose"})
    assert r.status_code == 200 and r.json()["running"]["project"] == "Melrose East Pump Station"
    assert client.post("/api/v1/work/tracker/focus", headers=AUTH, json={"minutes": 25}).json()["running"]["focus"]["minutes"] == 25
    assert client.post("/api/v1/work/tracker/pause", headers=AUTH).json()["paused"]["what"] == "Melrose East Pump Station"
    assert client.post("/api/v1/work/tracker/resume", headers=AUTH).json()["running"]
    assert client.post("/api/v1/work/tracker/keep", headers=AUTH).status_code == 200
    assert client.post("/api/v1/work/tracker/stop", headers=AUTH).json()["running"] is None
    assert client.post("/api/v1/work/tracker/pause", headers=AUTH).status_code == 409
    assert client.put("/api/v1/work/codewords/pump", headers=AUTH, json={"code": "GVW-1"}).json()["codewords"][0]["code"] == "GVW-1"
    assert client.get("/api/v1/work/codewords", headers=AUTH).json()["projects"] == ["Melrose East Pump Station"]
    assert client.delete("/api/v1/work/codewords/nope", headers=AUTH).status_code == 404
    d = client.get("/api/v1/work/day?on=2026-12-14", headers=AUTH).json()
    assert {"blocks", "gaps", "meetings", "untimed", "today", "hours_today", "week", "flexi"} <= set(d)
    assert client.put("/api/v1/work/settings", headers=AUTH, json={"round_min": 15, "lunch_min": 45}).json()["round_min"] == 15
    assert client.put("/api/v1/work/settings", headers=AUTH, json={"round_min": 10}).status_code == 422
    r = client.post("/api/v1/work/timesheet", headers=AUTH, json={"what": "Gap", "date": "2026-12-14", "start": "10:40", "end": "11:10"})
    assert r.json()["entry"]["hours"] == 0.5 and r.json()["entry"]["start"] == "10:40"
