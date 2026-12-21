"""Yearly goals (4.4). See service.py.

    GET    /api/v1/goals?year=          the year's goals with progress (default: this year)
    POST   /api/v1/goals?year=          {title, kind, target?, unit?, notes?, measure?, new_measure?}
    PATCH  /api/v1/goals/{id}?year=     {title?, target?, progress?, done?, notes?, category?}
    GET    /api/v1/goals/categories         (12.36) the categories, in order, and a guess for a new goal (?title=&kind=)
    DELETE /api/v1/goals/{id}?year=
    GET    /api/v1/goals/prompt             (8.3) what SirisAI asks on Home: set this year's goals, or review a year's
    POST   /api/v1/goals/set?year=          (8.3) "I've set my goals": the January prompt stops
    POST   /api/v1/goals/review?year=       (8.3) {carry: [ids]}: finish the review; those goals start again next year
    POST   /api/v1/goals/suggest        (12.48) {title}: how SirisAI would track it: {kind, measure?, new_measure?, target,
                                            unit, category, why, by}
    POST   /api/v1/goals/{id}/log?year= (12.48) {day, amount}: a day ticked (1) or not (0), or a day's amount, on a goal
                                            tracked a way SirisAI made up
    PUT    /api/v1/goals/setstra            (12.39) {goals: [{exercise, name, target, by, reps}]}: My SETSTRA's lift goals,
                                            each kept in step in the year of its day
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field

from app.auth import require_user
from app.goals import service
from app.hub.service import Hub, get_hub
from app.tasks import service as tasks
from app.services.inputs import IsoDay

router = APIRouter(prefix="/api/v1/goals", tags=["goals"], dependencies=[Depends(require_user)])

Year = Query(default=None, ge=2000, le=2100)


class Change(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    target: float | None = Field(default=None, gt=0, le=1_000_000)
    unit: str | None = Field(default=None, max_length=20)
    progress: float | None = Field(default=None, ge=0, le=1_000_000)
    done: bool | None = None
    notes: str | None = Field(default=None, max_length=1000)
    category: service.Category | None = None  # 12.36


def _year(year: int | None) -> int:
    return year or tasks.today().year


class Review(BaseModel):
    carry: list[str] = Field(default_factory=list, max_length=100)


@router.get("/prompt")
def goals_prompt() -> dict[str, Any]:
    return {"prompt": service.prompt(tasks.today())}


@router.get("/categories")
def goal_categories(title: str = Query(default="", max_length=200), kind: str = Query(default="done", max_length=30)) -> dict[str, Any]:
    return {"categories": [{"id": k, "label": v} for k, v in service.CATEGORIES.items()],
            "guess": service.guess_category(title, kind)}


@router.post("/set")
def goals_set(year: int | None = Year) -> dict[str, Any]:
    service.mark("set", _year(year))
    return {"prompt": service.prompt(tasks.today())}


@router.post("/review")
def goals_review(body: Review, year: int | None = Year) -> dict[str, Any]:
    y = _year(year)
    moved = service.carry(y, body.carry)
    service.mark("review", y)
    return {"carried": [g.model_dump() for g in moved], "into": y + 1, "prompt": service.prompt(tasks.today())}


class SuggestBody(BaseModel):
    title: str = Field(min_length=1, max_length=200)


@router.post("/suggest")
async def suggest_goal(body: SuggestBody, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    """12.48: how a goal could be tracked, its target and its category."""
    found = await service.m_.suggest(hub, body.title, service.saved_measures(), service.guess_category)
    return found.model_dump()


class LogBody(BaseModel):
    day: IsoDay = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    amount: float = Field(ge=0, le=1_000_000)


@router.post("/{goal_id}/log")
def log_goal(goal_id: str, body: LogBody, year: int | None = Year) -> dict[str, Any]:
    y = _year(year)
    if not body.day.startswith(str(y)):
        raise HTTPException(status_code=422, detail=f"That day isn't in {y}.")
    try:
        return service.log_entry(y, goal_id, body.day, body.amount).model_dump()
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="No such goal.") from exc
    except ValueError as exc:  # 12.53: not before the year starts, nor ahead of today
        raise HTTPException(status_code=422, detail=str(exc)) from exc


class NewGoal(service.Goal):
    """12.48: a goal, and a way of tracking it SirisAI made up, saved with it."""
    new_measure: service.m_.MeasureSpec | None = None


class SetstraGoals(BaseModel):
    goals: list[service.SetstraGoal] = Field(default_factory=list, max_length=100)


@router.put("/setstra")
def setstra_goals(body: SetstraGoals) -> dict[str, Any]:
    """12.39: My SETSTRA's lift goals, all of them each time; the yearly goals are made to match."""
    return service.sync_setstra(body.goals, tasks.today())


@router.get("")
async def list_goals(year: int | None = Year, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    return await service.overview(hub, _year(year))


@router.post("")
def add_goal(body: NewGoal, year: int | None = Year) -> dict[str, Any]:
    spec = body.new_measure
    goal = service.Goal.model_validate(body.model_dump(exclude={"new_measure"}))
    if goal.kind == "measure":
        if spec is not None:
            goal.measure = service.save_measure(spec).id
        if not goal.measure or not any(x.id == goal.measure for x in service.saved_measures()):
            raise HTTPException(status_code=422, detail="Pick how it's tracked.")
    if goal.kind == "lift" and not goal.exercise:
        raise HTTPException(status_code=422, detail="Pick the lift from SETSTRA's exercises.")
    if goal.kind != "done" and not goal.target:
        raise HTTPException(status_code=422, detail="Give the goal a number to reach, e.g. 1000 km.")
    return service.add(_year(year), goal).model_dump()


@router.patch("/{goal_id}")
def change_goal(goal_id: str, body: Change, year: int | None = Year) -> dict[str, Any]:
    try:
        return service.update(_year(year), goal_id, body.model_dump(exclude_none=True)).model_dump()
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="No such goal.") from exc
    except ValueError as exc:  # 12.52: a goal another app keeps in step
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.delete("/{goal_id}", status_code=204, response_class=Response)
def delete_goal(goal_id: str, year: int | None = Year) -> Response:
    try:
        service.delete(_year(year), goal_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="No such goal.") from exc
    return Response(status_code=204)
