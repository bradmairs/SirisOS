"""Work (7.2). See service.py.

    GET  /api/v1/work          the working day: hours, work tasks, to-dos in work notes, this week (done, focus),
                               work apps, recent work notes, the engineering project, CPD
    POST /api/v1/work/focus    {minutes}: focus time from the timer (7.4)
    POST /api/v1/work/todo-done   a work-note to-do ticked on the Work page, for the week's chart
    POST /api/v1/work/cpd      {title, hours, category, date?, provider?}: log CPD
    POST /api/v1/work/wrapup   {done, carry[], first, note, cpd?}: the end-of-work wrap-up (7.5)
    GET  /api/v1/work/timesheet?on=YYYY-MM-DD   the week's timesheet notes (9.8); POST {what, hours?, date?, code?};
         PATCH/DELETE /api/v1/work/timesheet/{id}
    PUT  /api/v1/work/settings {focus_min?, break_min?, apps? (link ids, or null for automatic), calculators?, career?} (8.21)
         12.38: round_min? (0, 6, 15), lunch_min?, flexi_from? (YYYY-MM-DD), flexi_opening? (hours)

The Now tracker (12.38, tracker.py), one timer shared by every device:
    GET  /api/v1/work/tracker              what's running (elapsed, focus), what's paused, today's hours, recent, codewords
    POST /api/v1/work/tracker/start        {text, code?}: start, or switch (what was running is written down)
    POST /api/v1/work/tracker/pause        lunch: written down and remembered; /resume starts it again
    POST /api/v1/work/tracker/resume
    POST /api/v1/work/tracker/stop
    POST /api/v1/work/tracker/keep         "Still on X?": yes, past today's finish
    POST /api/v1/work/tracker/focus        {minutes|null, break_min?}: focus on the running task, or not
    GET  /api/v1/work/codewords            yours, and the work projects in Siris to make them from
    PUT  /api/v1/work/codewords/{word}     {code?, project?}; DELETE /api/v1/work/codewords/{word}
    GET  /api/v1/work/day?on=YYYY-MM-DD    the day as a timeline (blocks, gaps, meetings) and hours against your contract
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator

from app import quiet
from app.auth import require_user
from app.hub.service import Hub, get_hub
from app.brief.service import zone
from app.work import service, timesheet, tracker
from app.services.inputs import IsoDay

router = APIRouter(prefix="/api/v1/work", tags=["work"], dependencies=[Depends(require_user)])


@router.get("")
async def work(hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    return await service.dashboard(hub, datetime.now(zone()))


class Focus(BaseModel):
    minutes: int = Field(ge=1, le=240)
    label: str | None = Field(default=None, max_length=200)  # 9.9: what it was for: onto the timesheet notes
    code: str | None = Field(default=None, max_length=40)


class DayHours(BaseModel):
    start: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    end: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")

    @model_validator(mode="after")
    def _order(self) -> "DayHours":
        if self.end <= self.start:
            raise ValueError("A day's finish has to be after its start.")
        return self


class WorkSettings(BaseModel):
    # 11.10: Monday first; None for a day off. Leave the whole list out (or null) for Times of day, Monday to Friday.
    hours_by_day: list[DayHours | None] | None = Field(default=None, min_length=7, max_length=7)
    focus_min: int | None = Field(default=None, ge=5, le=180)
    break_min: int | None = Field(default=None, ge=1, le=60)
    apps: list[str] | None = Field(default=None, max_length=24)
    calculators: bool | None = None
    career: bool | None = None
    round_min: Literal[0, 6, 15] | None = None
    lunch_min: int | None = Field(default=None, ge=0, le=120)
    flexi_from: IsoDay | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    flexi_opening: float | None = Field(default=None, ge=-500, le=500)


@router.put("/settings")
def put_settings(body: WorkSettings) -> dict[str, Any]:
    changes = body.model_dump(exclude_unset=True)
    return service.save_settings({k: v for k, v in changes.items() if v is not None or k in ("apps", "hours_by_day", "flexi_from")})


@router.post("/focus")
def focus(body: Focus) -> dict[str, Any]:
    day = datetime.now(zone()).date()
    out: dict[str, Any] = {"today": service.add_focus(day, body.minutes)}
    if body.label and body.label.strip():
        out["timesheet"] = timesheet.add_time(body.label.strip(), body.minutes / 60, day, body.code or "")
    return out


@router.post("/todo-done")
def todo_done() -> dict[str, Any]:
    service.add_todo_done(datetime.now(zone()).date())
    return {"ok": True}


class CpdLog(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    hours: float = Field(gt=0, le=200)
    category: Literal["area", "risk", "business", "other"] = "area"
    date: IsoDay | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    provider: str = Field(default="", max_length=120)


@router.post("/cpd")
def log_cpd(body: CpdLog) -> dict[str, Any]:
    from datetime import date as date_type

    day = date_type.fromisoformat(body.date) if body.date else datetime.now(zone()).date()
    return {"record": service.log_cpd(body.title, body.hours, body.category, day, body.provider), "cpd": service._cpd(day)}


class WrapCpd(BaseModel):
    title: str = Field(default="", max_length=200)
    hours: float = Field(default=0, ge=0, le=24)
    category: Literal["area", "risk", "business", "other"] = "area"


class WorkWrapUp(BaseModel):
    done: str = Field(default="", max_length=2000)
    carry: list[str] = Field(default_factory=list, max_length=30)
    first: str = Field(default="", max_length=300)
    note: str = Field(default="", max_length=2000)
    cpd: WrapCpd | None = None


@router.post("/wrapup")
async def wrap_up(body: WorkWrapUp, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    day = datetime.now(zone()).date()
    return await service.wrapup(hub, day, body.done, body.carry, body.first, body.note, body.cpd.model_dump() if body.cpd else None)


# -- Timesheet notes (9.8) -----------------------------------------------------------------------

_HHMM = r"^([01]\d|2[0-3]):[0-5]\d$"


class TimesheetIn(BaseModel):
    what: str = Field(min_length=1, max_length=200)
    hours: float | None = Field(default=None, gt=0, le=24)
    date: IsoDay | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    code: str = Field(default="", max_length=40)
    start: str | None = Field(default=None, pattern=_HHMM)  # 12.38: a gap filled, from start to end
    end: str | None = Field(default=None, pattern=_HHMM)
    project: str = Field(default="", max_length=200)


class TimesheetChange(BaseModel):
    what: str | None = Field(default=None, min_length=1, max_length=200)
    hours: float | None = Field(default=None, gt=0, le=24)
    date: IsoDay | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    code: str | None = Field(default=None, max_length=40)
    start: str | None = Field(default=None, pattern=_HHMM)
    end: str | None = Field(default=None, pattern=_HHMM)


def _today():
    return datetime.now(zone()).date()


@router.get("/timesheet")
def get_timesheet(on: str | None = None) -> dict[str, Any]:
    from datetime import date as _date

    try:
        day = _date.fromisoformat(on) if on else _today()
    except ValueError:
        raise HTTPException(status_code=422, detail="on must be YYYY-MM-DD.") from None
    return {**timesheet.week(day), "recent_codes": timesheet.codes(), "today": _today().isoformat()}


@router.post("/timesheet")
def add_timesheet(body: TimesheetIn) -> dict[str, Any]:
    from datetime import date as _date

    day = _date.fromisoformat(body.date) if body.date else _today()
    try:
        entry = timesheet.add(body.what, body.hours, day, body.code, body.start, body.end, body.project)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    return {"entry": entry, **timesheet.week(day)}


@router.patch("/timesheet/{entry_id}")
def change_timesheet(entry_id: str, body: TimesheetChange) -> dict[str, Any]:
    try:
        entry = timesheet.change(entry_id, **body.model_dump(exclude_none=True))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    if entry is None:
        raise HTTPException(status_code=404, detail="No such entry.")
    from datetime import date as _date

    return {"entry": entry, **timesheet.week(_date.fromisoformat(entry["date"]))}


@router.delete("/timesheet/{entry_id}")
def delete_timesheet(entry_id: str) -> dict[str, Any]:
    if not timesheet.remove(entry_id):
        raise HTTPException(status_code=404, detail="No such entry.")
    return {"deleted": entry_id}


# -- The Now tracker, codewords and the day (12.38) ------------------------------------------------------------

def _now() -> datetime:
    return datetime.now(zone()).replace(microsecond=0)


@router.get("/tracker")
def get_tracker() -> dict[str, Any]:
    return tracker.state(_now())


class TrackerStart(BaseModel):
    text: str = Field(default="", max_length=200)
    code: str = Field(default="", max_length=40)


@router.post("/tracker/start")
async def tracker_start(body: TrackerStart, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    if not body.text.strip() and not body.code.strip():
        raise HTTPException(status_code=422, detail="What are you starting? Type a codeword, a code or what it is.")
    names = await service.project_names(hub) if body.text.strip() else []
    try:
        return tracker.start(body.text, _now(), body.code, names)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


def _act(fn) -> dict[str, Any]:
    try:
        return fn(_now())
    except LookupError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None


@router.post("/tracker/pause")
def tracker_pause() -> dict[str, Any]:
    return _act(tracker.pause)


@router.post("/tracker/resume")
def tracker_resume() -> dict[str, Any]:
    return _act(tracker.resume)


@router.post("/tracker/stop")
def tracker_stop() -> dict[str, Any]:
    return _act(tracker.stop)


@router.post("/tracker/keep")
def tracker_keep() -> dict[str, Any]:
    return _act(tracker.keep)


class TrackerFocus(BaseModel):
    minutes: int | None = Field(default=None, ge=5, le=180)
    break_min: int | None = Field(default=None, ge=1, le=60)


@router.post("/tracker/focus")
def tracker_focus(body: TrackerFocus) -> dict[str, Any]:
    return _act(lambda at: tracker.set_focus(at, body.minutes, body.break_min))


@router.get("/codewords")
async def get_codewords(hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    return {"codewords": tracker.codewords(), "projects": await service.project_names(hub)}


class CodewordIn(BaseModel):
    code: str = Field(default="", max_length=40)
    project: str = Field(default="", max_length=200)


@router.put("/codewords/{word}")
def put_codeword(word: str, body: CodewordIn) -> dict[str, Any]:
    try:
        return {"codewords": tracker.save_codeword(word, body.code, body.project)}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


@router.delete("/codewords/{word}")
def delete_codeword(word: str) -> dict[str, Any]:
    if not tracker.remove_codeword(word):
        raise HTTPException(status_code=404, detail="No such codeword.")
    return {"codewords": tracker.codewords()}


@router.get("/day")
async def get_day(on: str | None = None, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    from datetime import date as _date

    from app.calendar import service as calendar
    from app.work import day as work_day

    now = _now()
    tracker.guard(now)
    try:
        when = _date.fromisoformat(on) if on else now.date()
    except ValueError:
        raise HTTPException(status_code=422, detail="on must be YYYY-MM-DD.") from None
    try:
        events = (await calendar.events(hub, when, when)).get("events")
    except Exception:  # noqa: BLE001 - the timeline stands without the calendar
        quiet.note()
        events = None
    return {**work_day.timeline(when, now, events), **work_day.balance(when, now), "today": now.date().isoformat()}
