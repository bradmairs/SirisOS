"""The Health section. See service.py; the data and scores are SirisAI's (5.8).

    GET    /api/v1/health                   readiness, sleep, activity, vitals, weight, insights, bedtime
    GET    /api/v1/health/today             today's readiness and energy (Home, the brief)
    GET    /api/v1/health/week              12.78.0: recovery, training, sleep and measurements together, and what stands out
    POST   /api/v1/health/log               {"kind": "water", "amount": 250} or {"kind": "symptom", "text": "..."}
    POST   /api/v1/health/meal              a meal photo, for a rough estimate
    GET    /api/v1/health/goals             goals tied to a health number, with progress
    POST   /api/v1/health/goals             {"metric": "running_km", "target": 1000, "end": "2026-12-31"}
    DELETE /api/v1/health/goals/{id}        stop tracking a goal (12.20, SirisAI 4.42)
    POST   /api/v1/health/apple-export      the Health app's export.zip, for years of history
    GET    /api/v1/health/export.csv        ?start=&end=
    GET    /api/v1/health/report            a printable summary for a doctor
    DELETE /api/v1/health/data              ?start=&end=&source=
    PUT    /api/v1/health/sleep-plan        the 8-hour sleep plan: {"on", "target_h", "wake", "clear_wake"} (12.44, SirisAI 4.49)
    GET    /api/v1/health/sleep-debt        the sleep debt settings: target_h, in_readiness, updated_at (12.59, SirisAI 4.60)
    PUT    /api/v1/health/sleep-debt        change them: {"target_h", "in_readiness", "updated_at"}; the newer change wins
    POST   /api/v1/health/rested            this morning's "how rested?" 1-5 (12.44)
    GET    /api/v1/health/rested            12.51: whether it's rated today, a quick read for Home's question
    GET    /api/v1/health/tags              12.62: yesterday's tags (late caffeine, alcohol, ...), ?date= for another evening
    PUT    /api/v1/health/tags              set them: {"date", "tags": {"late_screen": true}}
    GET    /api/v1/health/tags/history      12.101.0: earlier evenings with their tags, and the night that followed (?until=&days=)
    PUT    /api/v1/health/tags/list         12.73: {"key", "action": "add" | "decline"}: add a tag, or turn one down
    PUT    /api/v1/health/readiness/app     12.62: My SETSTRA's kept mornings, which SirisOS then shows as they are
    PUT    /api/v1/health/charge/app        12.69: My SETSTRA's charge today, which Energy then shows
    GET    /api/v1/health/rested/year       NEXT_VERSION: this year's running average of how rested, and its goal
    GET    /api/v1/health/readiness/logged  12.92.0: drinks, how rested and symptoms by morning, for My SETSTRA to count too
    DELETE /api/v1/health/notes/{id}        12.92.0: take a health note back
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, File, HTTPException, Path, Query, UploadFile
from fastapi.responses import HTMLResponse, Response
from pydantic import AwareDatetime, BaseModel, Field, model_validator

from app.auth import require_user
from app.health import service, week
from app.hub import sirisai_api
from app.hub.service import Hub, get_hub
from app.services.inputs import IsoDay

router = APIRouter(prefix="/api/v1/health", tags=["health"], dependencies=[Depends(require_user)])


class LogRequest(BaseModel):
    kind: str = Field(pattern=r"^(water|caffeine|alcohol|mood|energy|symptom|supplement|medication|feeling|note)$")
    amount: float | None = Field(default=None, ge=-20, le=20000)
    text: str = Field(default="", max_length=500)

    @model_validator(mode="after")
    def _only_drinks_go_back(self) -> LogRequest:
        if self.amount is not None and self.amount < 0 and self.kind != "alcohol":
            raise ValueError("Only a drink can be taken back.")
        return self


class GoalRequest(BaseModel):
    metric: str = Field(pattern=r"^(running_km|walk_run_km|exercise_minutes|steps|active_energy_kcal|mindful_minutes)$")
    target: float = Field(gt=0, le=10_000_000)
    start: IsoDay = Field(default="", pattern=r"^(\d{4}-\d{2}-\d{2})?$")
    end: IsoDay = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    title: str = Field(default="", max_length=120)


class SleepPlanRequest(BaseModel):
    on: bool | None = None
    target_h: float | None = Field(default=None, ge=6, le=10)
    wake: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    clear_wake: bool = False


class SleepDebtRequest(BaseModel):
    target_h: float | None = Field(default=None, ge=6, le=10)
    in_readiness: bool | None = None
    updated_at: str | None = Field(default=None, max_length=40)


class RestedRequest(BaseModel):
    rating: int = Field(ge=1, le=5)
    date: IsoDay = Field(default="", pattern=r"^(\d{4}-\d{2}-\d{2})?$")


def _fail(exc: sirisai_api.SirisAIError) -> HTTPException:
    return HTTPException(status_code=exc.status, detail=str(exc))


@router.get("")
async def get_health(hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    return await service.overview(hub)


@router.get("/today")
async def get_today(hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    return await service.today(hub)


@router.get("/week")
async def get_week(hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    """12.78.0: your week, together (app/health/week.py). `ask` says SirisAI can be asked about it."""
    return await week.week(hub)


@router.post("/log")
async def log(body: LogRequest, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    try:
        return {"logged": await service.tool(hub, "health_log", body.model_dump(exclude_none=True))}
    except sirisai_api.SirisAIError as exc:
        raise _fail(exc) from None


@router.get("/goals")
async def goals(hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    try:
        return {"goals": await service.tool(hub, "health_goals") or []}
    except sirisai_api.SirisAIError:
        return {"goals": []}


@router.post("/goals")
async def add_goal(body: GoalRequest, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    try:
        return {"goal": await service.tool(hub, "health_set_goal", {k: v for k, v in body.model_dump().items() if v})}
    except sirisai_api.SirisAIError as exc:
        raise _fail(exc) from None


@router.delete("/goals/{goal_id}")
async def remove_goal(goal_id: int = Path(ge=1), hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    try:
        return await service.tool(hub, "health_remove_goal", {"goal_id": goal_id}) or {"removed": goal_id}
    except sirisai_api.SirisAIError as exc:
        raise _fail(exc) from None


async def _upload(hub: Hub, path: str, file: UploadFile, params: dict[str, Any] | None = None, timeout: float = 120.0) -> Any:
    data = await file.read()
    try:
        response = await sirisai_api.raw(hub, "POST", path, timeout=timeout, params=params,
                                         files={"file": (file.filename or "upload", data, file.content_type or "application/octet-stream")})
    except sirisai_api.SirisAIError as exc:
        raise _fail(exc) from None
    if response.status_code >= 400:
        try:
            detail = response.json().get("detail", response.text)
        except ValueError:
            detail = response.text[:300]
        raise HTTPException(status_code=response.status_code if response.status_code in (404, 413, 422) else 502, detail=f"SirisAI: {detail}")
    return response.json()


@router.post("/apple-export")
async def apple_export(file: UploadFile = File(...), years: int = Query(5, ge=1, le=20), hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    return await _upload(hub, "/siris/health/apple-export", file, {"years": years}, timeout=900.0)


@router.post("/meal")
async def meal(file: UploadFile = File(...), hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    return await _upload(hub, "/siris/health/meal", file)


async def _get(hub: Hub, path: str, params: dict[str, Any]) -> Any:
    try:
        response = await sirisai_api.raw(hub, "GET", path, params={k: v for k, v in params.items() if v}, timeout=120.0)
    except sirisai_api.SirisAIError as exc:
        raise _fail(exc) from None
    if response.status_code >= 400:
        raise HTTPException(status_code=response.status_code if response.status_code in (403, 404, 422) else 502, detail="SirisAI couldn't do that.")
    return response


@router.get("/export.csv")
async def export_csv(start: str = "", end: str = "", hub: Hub = Depends(get_hub)) -> Response:
    response = await _get(hub, "/siris/health/export.csv", {"start": start, "end": end})
    return Response(response.content, media_type="text/csv",
                    headers={"Content-Disposition": response.headers.get("content-disposition", 'attachment; filename="health.csv"')})


@router.get("/report", response_class=HTMLResponse)
async def report(days: int = Query(90, ge=7, le=730), hub: Hub = Depends(get_hub)) -> HTMLResponse:
    response = await _get(hub, "/siris/health/report", {"days": days})
    return HTMLResponse(response.text)


async def _send(hub: Hub, method: str, path: str, body: dict[str, Any] | None,
                needs: str = "SirisAI needs 4.49 or later for the sleep plan.") -> Any:
    try:
        response = await sirisai_api.raw(hub, method, path, json=body)
    except sirisai_api.SirisAIError as exc:
        raise _fail(exc) from None
    if response.status_code == 404:
        raise HTTPException(status_code=502, detail=needs)
    if response.status_code >= 400:
        try:
            detail = response.json().get("detail", response.text)
        except ValueError:
            detail = response.text
        raise HTTPException(status_code=422 if response.status_code == 422 else 502, detail=str(detail))
    return response.json()


@router.put("/sleep-plan")
async def sleep_plan(body: SleepPlanRequest, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    """Turn the 8-hour plan on or off, or change its target or wake-up time (SirisAI keeps it)."""
    return await _send(hub, "PUT", "/siris/hub/v1/health/sleep-plan", body.model_dump(exclude_none=True))


DEBT_NEEDS = "SirisAI needs 4.60 or later for the sleep debt settings."


@router.get("/sleep-debt")
async def sleep_debt(hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    """12.59: the sleep debt settings, kept by SirisAI: target_h (the hours a night it's counted against, 7.5 unless
    changed), in_readiness (whether it counts against readiness) and updated_at. My SETSTRA reads them to stay in step."""
    return await _send(hub, "GET", "/siris/hub/v1/health/sleep-debt", None, DEBT_NEEDS)


@router.put("/sleep-debt")
async def sleep_debt_change(body: SleepDebtRequest, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    """12.59: change the sleep debt settings, from Settings here or from My SETSTRA (which sends when it changed them,
    `updated_at`): the newer change wins, and SirisAI scores every kept readiness morning again."""
    return await _send(hub, "PUT", "/siris/hub/v1/health/sleep-debt", body.model_dump(exclude_none=True), DEBT_NEEDS)


TAGS_NEEDS = "SirisAI needs 4.63 or later for yesterday's tags."


class TagsRequest(BaseModel):
    date: IsoDay | None = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    tags: dict[str, bool | None] = Field(max_length=40)  # 12.101.0: null takes back what you said


@router.get("/tags")
async def tags(date: Annotated[IsoDay | None, Query(pattern=r"^\d{4}-\d{2}-\d{2}$")] = None, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    """12.62: an evening's tags, yesterday's by default: each {key, label, on, source}, where source is "you",
    "apple_health" (ticked from what the iPhone sent) or null. 12.73: `front` tags show before you open the rest,
    `suggest` is one to try and `removed` the ones that went."""
    return await _send(hub, "GET", "/siris/hub/v1/health/tags" + (f"?date={date}" if date else ""), None, TAGS_NEEDS)


@router.put("/tags")
async def tags_set(body: TagsRequest, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    """12.62: set an evening's tags. SirisAI weighs them against the next night's sleep, readiness and How rested."""
    change = {"tags": body.tags, **({"date": body.date} if body.date else {})}
    return await _send(hub, "PUT", "/siris/hub/v1/health/tags", change, TAGS_NEEDS)


@router.get("/tags/history")
async def tags_history(until: Annotated[IsoDay | None, Query(pattern=r"^\d{4}-\d{2}-\d{2}$")] = None, days: Annotated[int, Query(ge=1, le=62)] = 14,
                       hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    """12.101.0: earlier evenings, newest first, each with its tags, the hours slept, readiness and how rested you felt. `first`
    is the earliest one that can be looked at and changed."""
    return await _send(hub, "GET", f"/siris/hub/v1/health/tags/history?days={days}" + (f"&until={until}" if until else ""), None,
                       "SirisAI needs an update to look back at earlier sleep tags.")


class TagsListRequest(BaseModel):
    key: str = Field(max_length=40)
    action: Literal["add", "decline"]


@router.put("/tags/list")
async def tags_list(body: TagsListRequest, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    """12.73: add a tag to the ones you're asked about, or turn a suggested one down so it's never offered again."""
    return await _send(hub, "PUT", "/siris/hub/v1/health/tags/list", body.model_dump(), "SirisAI needs 4.72 or later to change your tags.")


WOKE_NEEDS = "SirisAI needs an update to work out what woke you."


class WokeSensors(BaseModel):
    temperature: list[str] = Field(default_factory=list, max_length=1)
    noise: list[str] = Field(default_factory=list, max_length=5)
    movement: list[str] = Field(default_factory=list, max_length=5)


@router.get("/woke")
async def woke(hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    """12.88.0: the times you woke against the bedroom's temperature, noise and movement: `causes` with how often each
    was there when you woke and when you didn't, the last nights' wake-ups, and the sensors chosen and to choose from."""
    return await _send(hub, "GET", "/siris/hub/v1/health/woke", None, WOKE_NEEDS)


@router.put("/woke/sensors")
async def woke_sensors(body: WokeSensors, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    """12.88.0: which Home Assistant sensors are the bedroom's."""
    return await _send(hub, "PUT", "/siris/hub/v1/health/woke/sensors", body.model_dump(), WOKE_NEEDS)


LOGGED_NEEDS = "SirisAI needs an update to share what you log."


class AppReadinessRequest(BaseModel):
    days: list[dict[str, Any]] = Field(max_length=200)
    signature: str = Field(max_length=40)
    rules: int | None = None
    app_version: str = Field("", max_length=40)


@router.put("/readiness/app")
async def readiness_from_app(body: AppReadinessRequest, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    """12.62: My SETSTRA's kept readiness mornings. SirisAI uses them as they are, so SirisOS shows the very score the
    app does (they differed by a few points when each worked it out from its own copy of Apple Health)."""
    return await _send(hub, "PUT", "/siris/hub/v1/health/readiness/app", body.model_dump(), "SirisAI needs 4.63 or later to take My SETSTRA's readiness.")


@router.get("/readiness/logged")
async def readiness_logged(hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    """12.92.0: what you logged that counts in readiness, by morning: drinks the evening before, how rested you felt, and
    how far a symptom holds the score (never its words). My SETSTRA puts it on its own mornings, so the two agree."""
    return await _send(hub, "GET", "/siris/hub/v1/health/readiness/logged", None, LOGGED_NEEDS)


@router.delete("/notes/{note_id}")
async def remove_note(note_id: int = Path(ge=1), hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    """12.92.0: take back a symptom or another health note logged by mistake."""
    return await _send(hub, "DELETE", f"/siris/hub/v1/health/notes/{note_id}", None, "That note is already gone, or SirisAI needs an update to remove it.")


class AppChargeWorkout(BaseModel):
    label: str = Field("", max_length=160)
    at: AwareDatetime
    points: int = Field(ge=0, le=100)


class AppChargeRequest(BaseModel):
    day: IsoDay = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    start: int = Field(ge=0, le=100)
    woke: AwareDatetime
    workouts: list[AppChargeWorkout] = Field(default_factory=list, max_length=40)
    app_version: str = Field("", max_length=40)


@router.put("/charge/app")
async def charge_from_app(body: AppChargeRequest, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    """12.69: My SETSTRA's charge today: where it started, when you woke and what each workout took. SirisAI counts
    Energy down from it by the app's own rule, so the two show the same number."""
    return await _send(hub, "PUT", "/siris/hub/v1/health/charge/app", body.model_dump(mode="json"), "SirisAI needs 4.71 or later to take My SETSTRA's charge.")


@router.get("/rested")
async def rested_today(hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    """12.51: today's "how rested?" rating, or null: what Home's morning question goes on. It used to wait for the
    whole Health overview, the slowest thing SirisOS asks SirisAI for, and when that was slow or came back without the
    sleep plan the question never showed. This is one day of the daily records: a quick read."""
    from app.tasks import service as tasks

    day = tasks.today().isoformat()
    body = await sirisai_api.get(hub, "/siris/hub/v1/health/days", params={"days": 1}, timeout=8.0)
    if body is None or body.get("guest_mode"):
        return {"date": day, "available": False, "today": None}
    rating = next((d.get("metrics", {}).get("rested") for d in body.get("days") or [] if d.get("date") == day), None)
    return {"date": day, "available": True, "today": rating}


@router.get("/rested/year")
async def rested_year(hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    """NEXT_VERSION: How rested you feel, averaged from 1 January to today: the same figure the year's rested goal goes by."""
    from app.goals import service as goals
    from app.tasks import service as tasks

    return await goals.rested_year(hub, tasks.today())


@router.post("/rested")
async def rested(body: RestedRequest, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    """This morning's "how rested do you feel?" (1-5, 20% a step)."""
    return await _send(hub, "POST", "/siris/hub/v1/health/rested", {k: v for k, v in body.model_dump().items() if v})


@router.delete("/data")
async def delete_data(start: Annotated[IsoDay, Query(pattern=r"^\d{4}-\d{2}-\d{2}$")], end: Annotated[IsoDay, Query(pattern=r"^\d{4}-\d{2}-\d{2}$")],
                      source: str = "", hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    try:
        response = await sirisai_api.raw(hub, "DELETE", "/siris/health/data", params={"start": start, "end": end, **({"source": source} if source else {})})
    except sirisai_api.SirisAIError as exc:
        raise _fail(exc) from None
    if response.status_code >= 400:
        raise HTTPException(status_code=502, detail="SirisAI couldn't delete that.")
    return response.json()



@router.get("/sources")
async def sources(day: Annotated[IsoDay, Query(pattern=r"^\d{4}-\d{2}-\d{2}$")], hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    """The data inspector (6.93): each metric that day, every source's value and which one counts (from SirisAI 4.17)."""
    body = await sirisai_api.get(hub, "/siris/health/sources", params={"day": day})
    if body is None:
        raise HTTPException(status_code=502, detail="SirisAI didn't answer (it needs 4.17 or later).")
    return body
