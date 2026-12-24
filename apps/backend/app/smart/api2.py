"""SirisOS 12.14's API.

    GET  /api/v1/smart/home                   the cards Home shows now: energy story, a year ago, picks, decisions, together,
                                              spending checks, a trip's recap (each null or empty when not due)
    GET  /api/v1/livecheck                    the last live check and the phone list
    POST /api/v1/livecheck/run                run the checks on the server now
    POST /api/v1/livecheck/{id}               {ok, note}: a phone check ticked
    GET  /api/v1/done-for-you?days=7          what SirisAI and SirisOS did on their own
    POST /api/v1/done-for-you/undo            {id}: undo one
    GET  /api/v1/together                     things that usually come next
    POST /api/v1/together/{id}/task           add it as a task for today
    DELETE /api/v1/together/{id}              not related
    GET  /api/v1/spending/checks              did you mean to?
    POST /api/v1/spending/checks/{id}/fine    that's fine (learns)
    POST /api/v1/spending/checks/{id}/cancel  a task to cancel or dispute it
    GET  /api/v1/energy/story                 the week's power
    GET  /api/v1/memories/year-ago            a year ago this week
    GET  /api/v1/decisions/follow-ups         decisions to look back on
    POST /api/v1/decisions/answer             {id, text}: how it turned out (into the Decision Log)
    POST /api/v1/decisions/later              {id, skip}: next week, or not at this stage
    POST /api/v1/ask-your-life                {question}: an answer and a chart
    GET  /api/v1/picks                        what to watch, play or read
    GET  /api/v1/travel/recap                 the trip just over
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import quiet
from app.auth import require_user
from app.hub import sirisai_api
from app.hub.service import Hub, get_hub

router = APIRouter(prefix="/api/v1", tags=["smart"], dependencies=[Depends(require_user)])


def _local() -> datetime:
    from app.brief.service import zone

    return datetime.now(zone())


def _missing(exc: KeyError) -> HTTPException:
    return HTTPException(status_code=404, detail=str(exc.args[0]) if exc.args else "That's gone already.")


async def _quiet(coro: Any, default: Any) -> Any:
    try:
        return await coro
    except Exception:  # noqa: BLE001 - one card never stops the rest
        quiet.note()
        return default


@router.get("/smart/home")
async def smart_home(hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    from app.smart import energy, media, memories, spending, together, tripmode

    local = _local()
    today = local.date()

    async def year() -> Any:
        return await memories.year_ago(hub, today) if memories.show_year_ago(local) else None

    async def picks() -> Any:
        return await media.picks(hub) if media.show(local) else None

    def plain(fn: Any, default: Any) -> Any:
        try:
            return fn()
        except Exception:  # noqa: BLE001
            quiet.note()
            return default

    return {
        "energy": _unusual_energy(today, local),
        "year_ago": await _quiet(year(), None),
        "picks": await _quiet(picks(), None),
        "decisions": await _quiet(memories.follow_ups(hub, today), []),
        "together": plain(lambda: together.suggestions(today), []),
        "spending": plain(lambda: spending.findings(today)[:3], []),
        "trip_recap": plain(lambda: tripmode.recap(today), None),
    }


# -- check it live ----------------------------------------------------------------------------------------------------

class TickIn(BaseModel):
    ok: bool
    note: str = Field(default="", max_length=300)


@router.get("/livecheck")
def livecheck() -> dict[str, Any]:
    from app.smart import livecheck as lc

    return lc.view()


@router.post("/livecheck/run")
async def livecheck_run(hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    from app.smart import livecheck as lc

    return await lc.run(hub)


@router.post("/livecheck/{check_id}")
def livecheck_tick(check_id: str, body: TickIn) -> dict[str, Any]:
    from app.smart import livecheck as lc

    try:
        return lc.tick(check_id, body.ok, body.note)
    except KeyError as exc:
        raise _missing(exc) from None


# -- done for you -----------------------------------------------------------------------------------------------------

class UndoIn(BaseModel):
    id: str = Field(min_length=3, max_length=80)


@router.get("/done-for-you")
async def done_for_you(days: int = 7, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    from app.smart import donefor

    return await donefor.view(hub, max(1, min(days, 14)))


@router.post("/done-for-you/undo")
async def done_undo(body: UndoIn, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    from app.smart import donefor

    try:
        return await donefor.undo(hub, body.id)
    except KeyError as exc:
        raise _missing(exc) from None
    except sirisai_api.SirisAIError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from None


# -- things that come together, spending checks -------------------------------------------------------------------------

@router.get("/together")
def together_list() -> dict[str, Any]:
    from app.smart import together

    return {"items": together.suggestions()}


@router.post("/together/{rule_id:path}/task")
def together_task(rule_id: str) -> dict[str, Any]:
    from app.smart import together

    try:
        return together.add_task(rule_id)
    except KeyError as exc:
        raise _missing(exc) from None


@router.delete("/together/{rule_id:path}")
def together_dismiss(rule_id: str) -> dict[str, Any]:
    from app.smart import together

    return together.not_related(rule_id)


@router.get("/spending/checks")
def spending_checks() -> dict[str, Any]:
    from app.smart import spending

    return {"items": spending.findings()}


@router.post("/spending/checks/{finding_id}/fine")
def spending_fine(finding_id: str) -> dict[str, Any]:
    from app.smart import spending

    try:
        return spending.fine(finding_id)
    except KeyError as exc:
        raise _missing(exc) from None


@router.post("/spending/checks/{finding_id}/cancel")
def spending_cancel(finding_id: str) -> dict[str, Any]:
    from app.smart import spending

    try:
        return spending.cancel(finding_id)
    except KeyError as exc:
        raise _missing(exc) from None


def _unusual_energy(today: Any, local: Any) -> dict[str, Any] | None:
    """12.28: Home's power card only when the week is unusual (well up, or a device drawing power it shouldn't)."""
    from app.smart import energy

    if not energy.show(local):
        return None
    try:
        s = energy.story(today)
    except Exception:  # noqa: BLE001
        quiet.note()
        return None
    return s if energy.unusual(s) else None


# -- energy, memories, decisions --------------------------------------------------------------------------------------

@router.get("/energy/story")
def energy_story() -> dict[str, Any]:
    from app.smart import energy

    return {"story": energy.story(_local().date())}


@router.get("/memories/year-ago")
async def year_ago(hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    from app.smart import memories

    return await memories.year_ago(hub, _local().date())


class AnswerIn(BaseModel):
    id: str = Field(min_length=10, max_length=200)
    text: str = Field(min_length=1, max_length=1000)


class LaterIn(BaseModel):
    id: str = Field(min_length=10, max_length=200)
    skip: bool = False


@router.get("/decisions/follow-ups")
async def decision_follow_ups(hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    from app.smart import memories

    return {"items": await memories.follow_ups(hub, _local().date())}


@router.post("/decisions/answer")
async def decision_answer(body: AnswerIn, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    from app.smart import memories

    try:
        return await memories.answer(hub, body.id, body.text, _local().date())
    except KeyError as exc:
        raise _missing(exc) from None
    except sirisai_api.SirisAIError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from None


@router.post("/decisions/later")
def decision_later(body: LaterIn) -> dict[str, Any]:
    from app.smart import memories

    return memories.later(body.id, _local().date(), body.skip)


# -- ask your life, picks, trip recap -----------------------------------------------------------------------------------

class AskIn(BaseModel):
    question: str = Field(min_length=3, max_length=300)


@router.post("/ask-your-life")
async def ask_your_life(body: AskIn, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    from app.smart import askyourlife

    return await askyourlife.answer(hub, body.question, _local().date())


@router.get("/picks")
async def picks(hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    from app.smart import media

    return await media.picks(hub)


@router.get("/travel/recap")
def trip_recap() -> dict[str, Any]:
    from app.smart import tripmode

    return {"recap": tripmode.recap(_local().date())}
