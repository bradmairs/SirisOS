"""7.2: the Work dashboard and the working day from 8:00."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime

import pytest

from app.brief.service import zone
from app.home import schedule
from app.hub import sirisai_api
from app.tasks import store as tasks_store
from app.work import service


@pytest.fixture(autouse=True)
def _paths(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_HOME_SCHEDULE_PATH", str(tmp_path / "home-schedule.json"))
    monkeypatch.setenv("SIRISOS_TASKS_PATH", str(tmp_path / "tasks.json"))
    monkeypatch.setenv("SIRISOS_PROJECTS_PATH", str(tmp_path / "projects.json"))
    monkeypatch.setenv("SIRISOS_CAREER_PATH", str(tmp_path / "career.json"))
    monkeypatch.setenv("SIRISOS_PROJECT_CONTEXT_PATH", str(tmp_path / "project-context.json"))


def test_a_schedule_on_the_old_830_start_moves_to_8_once(tmp_path):
    (tmp_path / "home-schedule.json").write_text(json.dumps({"weekday": {"morning": "05:00", "day": "08:30", "evening": "16:30", "night": "23:00"}}))
    assert schedule.load().weekday.day == "08:00"
    plan = schedule.load()
    plan.weekday = plan.weekday.model_copy(update={"day": "08:30"})
    schedule.save(plan)  # chosen again after the move: kept
    assert schedule.load().weekday.day == "08:30"


def test_the_dashboard_brings_the_working_day_together(monkeypatch):
    at = datetime(2026, 11, 5, 10, 0, tzinfo=zone())  # a Thursday

    async def get(hub, path, params=None, timeout=20.0):
        if path == "/siris/hub/v1/calendar":
            return {"events": [{"title": "Design review", "start": "2026-11-05T11:00:00+11:00", "end": "2026-11-05T12:00:00+11:00", "location": "Shepparton"},
                               {"title": "Tomorrow", "start": "2026-11-06T09:00:00+11:00"}]}
        if path == "/siris/brain/projects":
            return {"projects": [{"title": "GVW Sewer Upgrade", "path": "Work/GVW/Projects/GVW Sewer Upgrade.md", "status": "active"},
                                 {"title": "Home Lab", "path": "01-Projects/Home Lab.md", "status": "active"}]}
        if path == "/siris/brain/insights":
            return {"deadlines": [{"title": "GVW Sewer Upgrade", "due": "2026-11-20", "days_left": 15}]}
        if path == "/siris/brain/tasks":
            return {"tasks": [{"task": "Issue RFI 3", "note": "GVW Sewer Upgrade", "due": "2026-11-07"}, {"task": "Flash router", "note": "Home Lab"}]}
        return None

    monkeypatch.setattr(sirisai_api, "get", get)
    tasks_store.save(tasks_store.TasksDocument(tasks=[tasks_store.Task(title="Check the pump station drawings", due="2026-11-05"),
                                                      tasks_store.Task(title="Buy milk", due="2026-11-05")]))
    monkeypatch.setattr(service.tasks, "today", lambda: at.date())
    d = asyncio.run(service.dashboard(None, at))
    assert d["hours"] == {"start": "08:00", "end": "16:30", "on": True, "workday": True, "minutes_left": 390, "minutes_in": 120}
    assert "events" not in d and "next" not in d and "projects" not in d  # 7.31: no calendar, no projects
    assert [t["title"] for t in d["tasks"]["groups"]["today"]] == ["Check the pump station drawings"]
    assert [t["task"] for t in d["todos"]] == ["Issue RFI 3"]
    assert d["cpd"]["required"] == 150


def test_the_week_focus_apps_notes_and_logging_cpd(monkeypatch, tmp_path):
    """7.4: the visuals' data: work done this week (tasks and note to-dos), focus minutes, work app links, recent work notes, CPD."""
    from fastapi.testclient import TestClient

    from app.entrypoint import app
    from app.links import store as links
    from tests.test_hub import AUTH

    monkeypatch.setenv("SIRISOS_WORK_PATH", str(tmp_path / "work.json"))
    monkeypatch.setenv("SIRISOS_LINKS_PATH", str(tmp_path / "links.json"))
    at = datetime(2026, 11, 5, 10, 0, tzinfo=zone())  # a Thursday
    tasks_store.save(tasks_store.TasksDocument(tasks=[
        tasks_store.Task(title="Send the RFI to the client", done_at="2026-11-04T01:00:00+00:00", area="work"),
        tasks_store.Task(title="Buy milk", done_at="2026-11-04T01:00:00+00:00")]))
    service.add_focus(at.date(), 25)
    service.add_focus(at.date(), 25)
    service.add_todo_done(at.date())
    links.save(links.LinksDocument(groups=[links.LinkGroup(name="Apps", links=[
        links.Link(name="GVW", url="https://gvw.sirishome.org"), links.Link(name="Plex", url="http://plex.local")])]))

    async def get(hub, path, params=None, timeout=20.0):
        if path == "/siris/brain/recent":
            assert params == {"folder": "Work", "limit": 6}
            return [{"title": "Pump Stations", "path": "Work/GVW/Pump Stations.md", "as_of": "2026-11-05", "excerpt": "Wet wells", "tags": []}]
        return None

    monkeypatch.setattr(sirisai_api, "get", get)
    monkeypatch.setattr(service.tasks, "today", lambda: at.date())
    d = asyncio.run(service.dashboard(None, at))
    wk = {x["weekday"]: x for x in d["week"]["days"]}
    assert wk["Wed"]["done"] == 1 and wk["Thu"]["done"] == 1 and wk["Thu"]["focus_min"] == 50 and d["week"]["focus_today"] == 50
    assert [a["name"] for a in d["apps"]] == ["GVW"]
    assert d["notes"][0]["title"] == "Pump Stations"
    assert {m["category"] for m in d["cpd"]["minimums"]} == {"area", "risk", "business"}
    client = TestClient(app)
    r = client.post("/api/v1/work/cpd", headers=AUTH, json={"title": "Safety in design webinar", "hours": 1.5, "category": "risk", "date": "2026-11-05"}).json()
    assert r["record"]["basis"] == "you" and r["record"]["split"] == {"risk": 1.5}
    assert next(m for m in r["cpd"]["minimums"] if m["category"] == "risk")["hours"] >= 1.5
    assert client.post("/api/v1/work/focus", headers=AUTH, json={"minutes": 25}).json()["today"] >= 25


def test_the_work_wrap_up_carries_tasks_to_the_next_workday_and_tells_siris(monkeypatch, tmp_path):
    """7.5: at home time: what got done to Siris, open work tasks to Monday (from a Friday), the first thing for Monday, CPD logged."""
    monkeypatch.setenv("SIRISOS_WORK_PATH", str(tmp_path / "work.json"))
    friday = datetime(2026, 11, 6, 16, 20, tzinfo=zone())
    assert service.wrapup_due(friday) and not service.wrapup_due(friday.replace(hour=15))
    assert not service.wrapup_due(datetime(2026, 11, 7, 16, 20, tzinfo=zone()))  # Saturday
    assert service.wrapup_push(friday)[0]["url"] == "/work?wrapup=1"
    task = tasks_store.Task(title="Check the pump station drawings", due="2026-11-06", area="work")
    tasks_store.save(tasks_store.TasksDocument(tasks=[task]))
    sent = []

    async def post(hub, path, json=None, **kw):
        sent.append(json)
        return {}

    monkeypatch.setattr(sirisai_api, "post", post)
    entry = asyncio.run(service.wrapup(None, friday.date(), "Finished the RFI response.", [f"sirisos:{task.id}"], "Call the contractor",
                                       "", {"title": "Toolbox talk: confined spaces", "hours": 0.5, "category": "risk"}))
    assert entry["next_workday"] == "2026-11-09" and entry["carried"] == 1 and entry["cpd"]["split"] == {"risk": 0.5}
    doc = tasks_store.load()
    assert {t.title: t.due for t in doc.tasks} == {"Check the pump station drawings": "2026-11-09", "Call the contractor": "2026-11-09"}
    assert [s["text"] for s in sent] == ["Friday 6 November 2026: At work: Finished the RFI response."]
    assert service.wrapup_saved(friday.date())["first"] == "Call the contractor"
    assert not service.wrapup_due(friday) and service.wrapup_push(friday) == []


def test_settings_change_the_focus_times_and_pick_the_apps(monkeypatch, tmp_path):
    from app.links import store as links

    monkeypatch.setenv("SIRISOS_WORK_PATH", str(tmp_path / "work.json"))
    doc = links.LinksDocument.model_validate({"groups": [{"id": "g", "name": "Tools", "links": [
        {"id": "a", "name": "Timesheet", "url": "https://t.example"}, {"id": "b", "name": "Maps", "url": "https://m.example"}]}]})
    monkeypatch.setattr(links, "load", lambda: doc)
    assert service.settings()["focus_min"] == 25 and [a["id"] for a in service.apps()] == ["a"]  # automatic: work-sounding names
    service.save_settings({"focus_min": 50, "break_min": 10, "apps": ["b", "a", "gone"], "career": False})
    assert service.settings() == {"focus_min": 50, "break_min": 10, "apps": ["b", "a", "gone"], "calculators": True, "career": False, "hours_by_day": None,
                                  "round_min": 0, "lunch_min": 30, "flexi_from": None, "flexi_opening": 0.0}
    assert [a["id"] for a in service.apps()] == ["b", "a"], "your order; a link that's gone is skipped"
    service.save_settings({"apps": None})
    assert [a["id"] for a in service.apps()] == ["a"]


def test_each_days_work_hours_drive_homes_times_of_day(monkeypatch, tmp_path):  # 12.18
    monkeypatch.setenv("SIRISOS_WORK_PATH", str(tmp_path / "work.json"))
    mon = datetime(2026, 12, 7, 7, 30)
    assert schedule.phase(mon) == "morning" and schedule.phase(mon.replace(hour=10)) == "work"
    days = [{"start": "07:00", "end": "15:00"}, None, None, None, None, None, {"start": "10:00", "end": "14:00"}]
    days[1:5] = [{"start": "09:00", "end": "17:00"}] * 4
    service.save_settings({"hours_by_day": days})
    assert schedule.phase(mon.replace(hour=7, minute=30)) == "work"          # Monday starts at 7
    assert schedule.phase(mon.replace(hour=15, minute=30)) == "evening"      # and finishes at 3
    sat = datetime(2026, 12, 12, 11, 0)
    assert schedule.phase(sat) == schedule.phase(sat, schedule.load())       # a day off: the weekend's times
    sun = datetime(2026, 12, 13, 11, 0)
    assert schedule.phase(sun) == "work" and schedule.phase(sun.replace(hour=14, minute=30)) == "evening"  # Sunday 10 to 2
    # Home hands its schedule in, and follows the same hours (NEXT_VERSION: it used the general weekday times).
    plan = schedule.load()
    assert [schedule.phase(mon.replace(hour=h, minute=30), plan) for h in (6, 7, 14, 15)] == ["morning", "work", "work", "evening"]
    assert schedule.phase(sun, plan) == "work"
    plan.time_off = [schedule.TimeOff(start=mon.date(), end=mon.date())]
    assert schedule.phase(mon.replace(hour=10), plan) == "weekend", "time off still wins"
