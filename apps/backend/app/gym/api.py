"""The gym (6.5). See service.py.

    GET    /api/v1/gym                       settings, exercises, routines, recent sessions, this week, streak
    PUT    /api/v1/gym/settings              {unit, bar, plates, increment, rest_s}
    POST   /api/v1/gym/exercises             your own exercise {name, primary, secondary, equipment, kind}
    DELETE /api/v1/gym/exercises/{id}
    GET    /api/v1/gym/exercises/{id}        its history, records, last time, and a chart series
    GET    /api/v1/gym/anatomy?name=         (9.44) the main muscle and helpers a name says
    GET    /api/v1/gym/last?exercises=a,b&exclude=   (9.0) each exercise's sets last time, for a workout with no plan
    GET    /api/v1/gym/templates             starter routines
    POST   /api/v1/gym/routines              a routine (or {template: id} to copy one)
    PUT    /api/v1/gym/routines/{id}
    DELETE /api/v1/gym/routines/{id}
    GET    /api/v1/gym/plan?routine=&day=    a routine day ready to lift: last time and what to lift for each
    POST   /api/v1/gym/sessions              a finished session (same id again replaces it); returns its summary and records
    GET    /api/v1/gym/sessions?month=YYYY-MM
    GET    /api/v1/gym/sessions/{id}
    DELETE /api/v1/gym/sessions/{id}
    GET    /api/v1/gym/plates?weight=        the plates for each side
    GET    /api/v1/gym/warmups?exercise=&weight=&gym=   (6.7) warm-up sets up to a working weight
    GET    /api/v1/gym/heatmap?days=         (6.7) each day with a workout: volume, sets, main muscles
    POST   /api/v1/gym/deload                (6.8) {on, days}: a deload week (half the sets, 10% lighter, no records)
    GET    /api/v1/gym/strength              (6.8) main lifts' best estimated 1RM against bodyweight
    GET    /api/v1/gym/year?year=            (6.8) the year in review
    POST   /api/v1/gym/builder               (6.9) a routine drafted from a goal ({text, days, goal, minutes, equipment, avoid})
    GET    /api/v1/gym/body                  (6.9) measurements, photos and the weight series (from SirisAI)
    POST   /api/v1/gym/measurements, DELETE /api/v1/gym/measurements/{id}
    POST   /api/v1/gym/photos (file, date, pose, note); GET/DELETE /api/v1/gym/photos/{id}
    POST   /api/v1/gym/rest {seconds, next}; DELETE /api/v1/gym/rest   (6.9) a push when the rest is over
    GET    /api/v1/gym/swap?exercise=&gym=   (6.93) other exercises for the same job
    GET    /api/v1/gym/sessions/{id}/effort  (6.96) the Watch's heart rate lined up with each set, from SirisAI
    GET    /api/v1/gym/duplicates; POST /api/v1/gym/merge {source, into}   (7.0) exercises that look the same, and merging one into the other
    POST   /api/v1/gym/duplicates/dismiss {source, into}   (8.6) they aren't the same: don't suggest them again
    GET    /api/v1/gym/merges; POST /api/v1/gym/merges/{id}/undo   (8.6) merges you can undo, and undoing one
    POST   /api/v1/gym/sessions/{id}/review {verdict}   (7.0) an imported day too big to be one workout: real, wrong, or not looked at yet
    GET    /api/v1/gym/morning               (7.0) today's plan for the morning card
    GET    /api/v1/gym/coach                 (7.0) the week's one or two changes, from SirisAI
    GET    /api/v1/gym/protein               (6.93) today's protein against a target from bodyweight
    POST   /api/v1/gym/schedule {day, minutes, dry_run}   (6.93) a free slot for the gym, then into the calendar
    POST   /api/v1/gym/sessions/{id}/feel {feel}           (8.7) how it felt, 1-5
    PUT    /api/v1/gym/sessions/{id}/sets {exercise, sets}  (8.7) correct one exercise's working sets in a saved workout
    PUT    /api/v1/gym/exercises/{id}                      (8.7) change one of your own exercises (name, muscles, equipment, kind)
    GET    /api/v1/gym/exercise-fixes; POST /api/v1/gym/exercise-fixes {ids, keep?}   (8.7) your imported exercises' tidy-up
    GET    /api/v1/gym/links; POST /api/v1/gym/links {source, into?, keep?}          (8.7) the routine linked to your history
    GET    /api/v1/gym/plan?...&mode=normal|tired|short      (8.8) how you are today
    GET    /api/v1/gym/muscle-trends?months=                 (8.8) working sets a month per muscle
    GET    /api/v1/gym/next-block; POST /api/v1/gym/next-block {accept}   (8.8) the next block of the routine
    PUT    /api/v1/gym/exercises/{id}/cues {text}            (8.8) form cues for an exercise
    POST   /api/v1/gym/gyms/{gym}/swaps {source, into?}     (8.8) a swap this gym always needs (into empty: forget it)
    POST   /api/v1/gym/voice-key; DELETE /api/v1/gym/voice-key   (8.8) Siri's key for logging sets (shown once)
    GET    /api/v1/gym/voice-log; POST /api/v1/gym/voice-log/ack {ids}   (8.8) sets said to Siri, waiting for the workout
    POST   /api/v1/gym-voice/log {text} with X-SirisGym-Key   (8.8) from the Siri Shortcut: no sign-in, can only add to the queue
  6.8 also: the overview has sets per muscle against targets, a deload suggestion and today's readiness;
  /plan adjusts for readiness and a deload week; a saved session goes to SirisAI for strain; a session
  shows the Apple Watch workout that overlaps it.
    POST   /api/v1/gym/import                (6.6) a JEFIT export or any CSV/zip: form `file`, `unit` (auto/kg/lb),
                                             `dry_run` (default true: a preview), `choices` (JSON: name -> exercise id or "new")
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Header, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

import asyncio
import logging
import time
from datetime import datetime, timedelta, timezone

from app import quiet
from app.auth import require_user
from app.gym import active, builder, coach, good, images, importer, liftgoals, notes, service, setstra, smarter, store, templates, tidy, watch
from app.hub import sirisai_api
from app.hub.service import Hub, get_hub
from app.tasks import service as tasks
from app.services.inputs import IsoDay

log = logging.getLogger(__name__)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/gym", tags=["gym"], dependencies=[Depends(require_user)])


def _missing(what: str) -> HTTPException:
    return HTTPException(status_code=404, detail=f"No such {what}.")


HEALTH_FRESH_S = 300
HEALTH_WAIT_S = 1.5  # 12.35: the longest a gym page waits for a first read of Apple Health from SirisAI
_health_saved: tuple[float, dict[str, Any]] | None = None
_health_refresh: asyncio.Task | None = None


async def _health(hub: Hub) -> dict[str, Any]:
    """_read_health, kept for five minutes (7.0): SirisAI works out 70 days of scores for it (about 2 s), and
    nearly every gym page wants it. Once it's old, the saved answer is served while a new one is fetched behind it."""
    global _health_saved, _health_refresh

    async def fetch() -> dict[str, Any]:
        global _health_saved
        found = await _read_health(hub)
        if found:
            _health_saved = (time.monotonic(), found)
        return found

    if _health_saved is None:
        # 12.35: the first read after a restart waits HEALTH_WAIT_S at most, so a slow SirisAI doesn't hold up the gym
        # page or a workout's start (it took 5 s and more). The read carries on behind, and the next page has it.
        if _health_refresh is None or _health_refresh.done():
            _health_refresh = asyncio.create_task(fetch())
        try:
            return await asyncio.wait_for(asyncio.shield(_health_refresh), timeout=HEALTH_WAIT_S)
        except Exception:  # noqa: BLE001 - a timeout, or SirisAI failing: the gym works without it
            quiet.note()
            return {}
    at, saved = _health_saved
    if time.monotonic() - at > HEALTH_FRESH_S and (_health_refresh is None or _health_refresh.done()):
        _health_refresh = asyncio.create_task(fetch())
    return saved


def _ready(r: dict[str, Any] | None) -> dict[str, Any] | None:
    """What SirisGym shows of a morning's readiness, and whether it's without last night's sleep (NEXT_VERSION)."""
    return {"score": r.get("score"), "band": r.get("band"), **({"without_sleep": True} if r.get("without_sleep") else {})} if r else None


async def _read_health(hub: Hub) -> dict[str, Any]:
    """Today's readiness, the last few mornings and the latest weight, from SirisAI (6.8); nothing when it can't be reached."""
    from app.health import service as health

    async def scored() -> dict[str, Any]:
        try:
            return await asyncio.wait_for(health.overview(hub), timeout=6)
        except Exception:  # noqa: BLE001 - the gym works without it
            quiet.note()
            return {}

    async def weighed() -> list[dict[str, Any]] | None:
        try:
            return await asyncio.wait_for(health.weights(hub), timeout=8)
        except Exception:  # noqa: BLE001
            quiet.note()
            return None

    # 7.91: weight comes from the daily records, not the overview: the overview can take longer than the gym waits
    # (and then there was no weight at all), and it only looks 70 days back.
    body, series = await asyncio.gather(scored(), weighed())
    weight = (body.get("weight") or {}) if isinstance(body.get("weight"), dict) else {}
    if series:
        latest, latest_date = series[-1]["weight"], series[-1]["date"]
    else:
        latest, latest_date = weight.get("latest") or weight.get("current") or weight.get("kg"), weight.get("latest_date")
        series = weight.get("series") or []
    if not body and not series:
        return {}
    return {"readiness": body.get("readiness"), "recent": body.get("readiness_recent") or [],
            "sick": _sick(body.get("getting_sick")),
            "weight_kg": latest, "weight_date": latest_date, "weight_series": series[-60:]}


def _sick(gs: Any) -> list[str] | None:
    """12.12: the signs, when SirisAI thinks you're likely getting sick (its 2-of-3 rule); else None."""
    if isinstance(gs, dict) and gs.get("level", "likely") == "likely" and gs.get("today"):
        return [str(x) for x in gs["today"]]
    return None


def _low(h: dict[str, Any]) -> int:
    return sum(1 for r in (h.get("recent") or [])[-5:] if (r or {}).get("band") == "Recover")


@router.get("")
async def overview(hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    doc = store.load()
    today = tasks.today()
    h = await _health(hub)
    changed = False
    w = h.get("weight_kg")
    if w and abs((doc.settings.bodyweight_kg or 0) - float(w)) > 0.05:  # 8.8: for bodyweight volume
        doc.settings.bodyweight_kg = round(float(w), 1)
        changed = True
    act = next((r for r in doc.routines if r.active), None)
    if act and not act.block_started:  # 8.8: the block runs from its first workout (or today)
        firsts = [service.day_of(s.started_at) for s in doc.sessions if s.routine_id == act.id]
        act.block_started = min(firsts) if firsts else today.isoformat()
        changed = True
    if changed:
        store.save(doc)
    active = next((r for r in doc.routines if r.active), None)
    return {
        "settings": {**doc.settings.model_dump(exclude={"voice_key_hash"}), "voice_key": bool(doc.settings.voice_key_hash)},
        # 9.7: whether each has a picture, for the thumbnails
        "exercises": sorted(({**e, "image": bool(images.choice(doc, k, e.get("name", k), e.get("equipment", "")))}
                             for k, e in service.exercises(doc).items()), key=lambda e: e["name"]),
        "routines": [r.model_dump() for r in doc.routines],
        "active": {"routine": active.id, "next_day": service.next_day(doc, active.id, today),
                   "schedule": service.schedule(doc, active.id, today)} if active else None,
        "recent": [service.summary(doc, s) for s in reversed(doc.sessions[-10:])],
        "week": service.week(doc, today),
        "streak_weeks": service.streak(doc, today),
        "total_sessions": len(store.counted(doc)),
        "held": [service.summary(doc, s) for s in reversed(doc.sessions) if store.held(s) and not s.review],
        "muscles": coach.muscles(doc, today),
        "deload": coach.deload(doc, today, _low(h)),
        "niggles": [n.model_dump() for n in coach.active_niggles(doc)],
        "note_actions": notes.open_actions(doc),  # 11.14: what session notes asked for
        "readiness": _ready(h.get("readiness")),
        "sick": h.get("sick"),  # 12.12: likely getting sick: a rest day is suggested
        "recent_max": service.recent_max(doc, today),  # 8.7: the typo check while logging
        "recovery": coach.recovery(doc, datetime.now(timezone.utc)),
        "links": len(tidy.history_links(doc)),
        "quarantined": len(doc.quarantined),
        "setstra": setstra.status(doc),  # 12.37: workouts are logged in SETSTRA, Brad's own build, and synced here
        "block": coach.block_status(doc, today),
        "ai_waiting": waiting(doc),  # 12.35: workouts SirisAI hasn't got yet
    }


class DeloadRequest(BaseModel):
    on: bool = True
    days: int = Field(default=7, ge=1, le=14)
    later: bool = False  # 8.7: "Not now": don't suggest one for four weeks


@router.post("/deload")
def set_deload(body: DeloadRequest) -> dict[str, Any]:
    """Start (or end) a deload week: half the sets, 10% lighter, no records."""
    from datetime import timedelta

    doc = store.load()
    if body.later:
        doc.settings.deload_snoozed_until = (tasks.today() + timedelta(days=27)).isoformat()
        store.save(doc)
        return coach.deload(doc, tasks.today())
    doc.settings.deload_until = (tasks.today() + timedelta(days=body.days - 1)).isoformat() if body.on else None
    store.save(doc)
    return coach.deload(doc, tasks.today())


@router.get("/strength")
async def strength(hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    h = await _health(hub)
    return coach.standards(store.load(), tasks.today(), h.get("weight_kg"))


@router.get("/year")
def year_review(year: int | None = Query(default=None, ge=2000, le=2100)) -> dict[str, Any]:
    return coach.year(store.load(), year or tasks.today().year)


@router.put("/settings")
def put_settings(body: store.Settings) -> dict[str, Any]:
    doc = store.load()
    # 8.8: kept on the server, never sent to the phone, so a save from the phone mustn't wipe them.
    body.voice_key_hash = doc.settings.voice_key_hash
    body.bodyweight_kg = body.bodyweight_kg or doc.settings.bodyweight_kg
    doc.settings = body
    store.save(doc)
    return {**body.model_dump(exclude={"voice_key_hash"}), "voice_key": bool(body.voice_key_hash)}


@router.get("/anatomy")
def anatomy_for(name: str = Query(default="", max_length=80)) -> dict[str, Any]:
    """The main muscle and helpers an exercise's name says (9.44), to fill the new-exercise form."""
    from app.gym import anatomy

    found = anatomy.muscles_for(name)
    return {"primary": found[0], "secondary": list(found[1])} if found else {"primary": None, "secondary": []}


@router.post("/exercises")
def add_exercise(body: store.CustomExercise) -> dict[str, Any]:
    from app.gym import library

    if body.primary not in library.MUSCLES or any(m not in library.MUSCLES for m in body.secondary):
        raise HTTPException(status_code=422, detail=f"Muscles are: {', '.join(library.MUSCLES)}.")
    doc = store.load()
    doc.exercises.append(body)
    store.save(doc)
    return body.model_dump()


class ExerciseChange(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    primary: str | None = Field(default=None, max_length=20)
    secondary: list[str] | None = Field(default=None, max_length=6)
    equipment: str | None = Field(default=None, max_length=20)
    kind: store.Kind | None = None


def _change_exercise(doc: store.GymDoc, exercise_id: str, changes: dict[str, Any]) -> store.CustomExercise:
    from app.gym import library

    found = next((e for e in doc.exercises if e.id == exercise_id), None)
    if found is None:
        raise _missing("exercise of yours")
    if changes.get("primary") and changes["primary"] not in library.MUSCLES or any(m not in library.MUSCLES for m in changes.get("secondary") or []):
        raise HTTPException(status_code=422, detail=f"Muscles are: {', '.join(library.MUSCLES)}.")
    if changes.get("equipment") and changes["equipment"] not in library.EQUIPMENT:
        raise HTTPException(status_code=422, detail=f"Equipment is one of: {', '.join(library.EQUIPMENT)}.")
    for k, v in changes.items():
        if v is not None:
            setattr(found, k, v)
    found.secondary = [m for m in found.secondary if m != found.primary]  # 9.44: a muscle doesn't help itself
    if changes.get("primary") and "secondary" not in changes and not found.secondary:
        from app.gym import anatomy

        said = anatomy.muscles_for(found.name)
        if said and said[0] == found.primary:
            found.secondary = [m for m in said[1] if m != found.primary]
    return found


@router.put("/exercises/{exercise_id}")
def change_exercise(exercise_id: str, body: ExerciseChange) -> dict[str, Any]:
    """Change one of your own exercises (8.7). Its sets stay as they are."""
    doc = store.load()
    found = _change_exercise(doc, exercise_id, body.model_dump(exclude_none=True))
    store.save(doc)
    return found.model_dump()


@router.get("/exercise-fixes")
def get_exercise_fixes() -> dict[str, Any]:
    return {"fixes": tidy.exercise_fixes(store.load())}


class FixesRequest(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=500)
    keep: bool = False  # True: they're right as they are, stop suggesting


@router.post("/exercise-fixes")
def apply_exercise_fixes(body: FixesRequest) -> dict[str, Any]:
    """Apply the suggested tidy-up to these exercises (a copy of the file first), or say they're right as they are."""
    doc = store.load()
    if body.keep:
        doc.settings.fixes_kept = [*doc.settings.fixes_kept, *[i for i in body.ids if i not in doc.settings.fixes_kept]][-500:]
        store.save(doc)
        return {"kept": len(body.ids), "fixes": tidy.exercise_fixes(doc)}
    wanted = {f["id"]: f["change"] for f in tidy.exercise_fixes(doc) if f["id"] in body.ids}
    store.backup("before-exercise-fixes")
    for i, change in wanted.items():
        _change_exercise(doc, i, change)
    store.save(doc)
    return {"changed": len(wanted), "fixes": tidy.exercise_fixes(doc)}


@router.get("/muscle-trends")
def get_muscle_trends(months: int = Query(default=24, ge=6, le=120)) -> dict[str, Any]:
    return service.muscle_trends(store.load(), tasks.today(), months)


@router.get("/next-block")
def get_next_block() -> dict[str, Any]:
    return {"block": coach.next_block(store.load(), tasks.today())}


class BlockRequest(BaseModel):
    accept: list[int] = Field(default_factory=list, max_length=200)


@router.post("/next-block")
def start_next_block(body: BlockRequest) -> dict[str, Any]:
    """Make the accepted changes and start the next block today. A copy of the file is kept first."""
    doc = store.load()
    store.backup("before-block")
    out = coach.apply_block(doc, tasks.today(), body.accept)
    store.save(doc)
    return out


class Cues(BaseModel):
    text: str = Field(default="", max_length=300)


@router.put("/exercises/{exercise_id}/cues")
def set_cues(exercise_id: str, body: Cues) -> dict[str, Any]:
    """Your form cues for an exercise (8.8); empty puts back the built-in ones, if it has any."""
    from app.gym import library

    doc = store.load()
    if exercise_id not in service.exercises(doc):
        raise _missing("exercise")
    if body.text.strip():
        doc.cues[exercise_id] = body.text.strip()
    else:
        doc.cues.pop(exercise_id, None)
    store.save(doc)
    return {"exercise": exercise_id, "cues": doc.cues.get(exercise_id) or library.CUES.get(exercise_id, ""), "yours": exercise_id in doc.cues}


@router.get("/exercises/{exercise_id}/image")
async def exercise_image(exercise_id: str, frame: int = 0) -> FileResponse:
    """9.7: the exercise's picture: your photo, or the library's start (frame 0) or end (frame 1) of the movement."""
    doc = store.load()
    ex = service.exercises(doc).get(exercise_id)
    pick = images.choice(doc, exercise_id, (ex or {}).get("name", exercise_id), (ex or {}).get("equipment", "")) if ex else None
    if pick is None:
        raise _missing("picture")
    if pick["source"] == "yours":
        path = _own_photo(doc, exercise_id)
        path = store.photo_file(path.name) if path else None
    else:
        path = await images.library_file(pick["id"], 1 if frame == 1 and pick["frames"] > 1 else 0)
    if path is None or not path.is_file():
        raise HTTPException(status_code=502, detail="Couldn't get the picture just now.")
    return FileResponse(path, headers={"Cache-Control": "private, max-age=604800"})


class ImageChoice(BaseModel):
    library_id: str | None = Field(default=None, max_length=120)
    none: bool = False


@router.put("/exercises/{exercise_id}/image")
def choose_image(exercise_id: str, body: ImageChoice) -> dict[str, Any]:
    """9.7: a different library picture, no picture, or (neither) back to the automatic one."""
    doc = store.load()
    ex = service.exercises(doc).get(exercise_id)
    if ex is None:
        raise _missing("exercise")
    if body.library_id and body.library_id not in images.library()["by_id"]:
        raise HTTPException(status_code=422, detail="That isn't in the picture library.")
    _drop_own_photo(doc, exercise_id)
    if body.none:
        doc.images[exercise_id] = images.NONE
    elif body.library_id:
        doc.images[exercise_id] = body.library_id
    else:
        doc.images.pop(exercise_id, None)
    store.save(doc)
    return {"image": images.choice(doc, exercise_id, ex.get("name", exercise_id), ex.get("equipment", ""))}


def _own_photo(doc: store.GymDoc, exercise_id: str) -> Path | None:
    """Your photo for an exercise, only ever a plain file name inside the photo folder."""
    kept = doc.images.get(exercise_id) or ""
    if not kept.startswith("photo:"):
        return None
    name = kept.split(":", 1)[1]
    if not re.fullmatch(r"exercise-[A-Za-z0-9]+\.(jpg|png|webp|heic)", name):
        return None
    return store.photo_dir() / name


def _drop_own_photo(doc: store.GymDoc, exercise_id: str) -> None:
    path = _own_photo(doc, exercise_id)
    if path is not None:
        store.set_photo_aside(doc, path.name)


@router.post("/exercises/{exercise_id}/photo")
async def exercise_photo(exercise_id: str, file: UploadFile = File(...)) -> dict[str, Any]:
    """9.7: your own picture for an exercise (the machine at your gym, say). Kept on your server, and in My SETSTRA (12.71)."""
    ext = PHOTO_TYPES.get((file.content_type or "").lower())
    if not ext:
        raise HTTPException(status_code=415, detail="Send a JPEG, PNG, WebP or HEIC photo.")
    raw = await file.read(MAX_PHOTO + 1)
    if len(raw) > MAX_PHOTO:
        raise HTTPException(status_code=413, detail="That photo is over 20 MB.")
    doc = store.load()
    ex = service.exercises(doc).get(exercise_id)
    if ex is None:
        raise _missing("exercise")
    _drop_own_photo(doc, exercise_id)
    name = f"exercise-{store.new_id()}.{ext}"  # nothing from the request in the file name
    (store.photo_dir() / name).write_bytes(raw)
    doc.images[exercise_id] = f"photo:{name}"
    store.save(doc)
    # 12.71: `photo` is this one's name, new each time: how My SETSTRA knows which it has.
    return {"image": images.choice(doc, exercise_id, ex.get("name", exercise_id), ex.get("equipment", "")), "photo": doc.images[exercise_id]}


@router.get("/image-search")
def image_search(q: str = "") -> dict[str, Any]:
    """9.7: pictures in the library to choose from."""
    return {"results": images.search(q[:80]), "source": images.library()["source"]}


class Loading(BaseModel):
    assisted: bool | None = None
    per_side: bool | None = None


@router.put("/exercises/{exercise_id}/loading")
def set_loading(exercise_id: str, body: Loading) -> dict[str, Any]:
    """9.6: say an exercise is assisted (the weight is help: less is harder) or done one side at a time
    (volume counts both sides). Works for built-in exercises too; it's worked out from the name until you do."""
    doc = store.load()
    ex = service.exercises(doc).get(exercise_id)
    if ex is None:
        raise _missing("exercise")
    doc.loading[exercise_id] = {**(doc.loading.get(exercise_id) or {}), **body.model_dump(exclude_none=True)}
    store.save(doc)
    return service.exercises(doc)[exercise_id]


class GymSwap(BaseModel):
    source: str = Field(max_length=60)
    into: str | None = Field(default=None, max_length=60)


@router.post("/gyms/{gym_id}/swaps")
def gym_swap(gym_id: str, body: GymSwap) -> dict[str, Any]:
    """Remember that this gym needs `into` instead of `source` (8.8), or forget it."""
    doc = store.load()
    g = next((x for x in doc.settings.gyms if x.id == gym_id), None)
    if g is None:
        raise _missing("gym")
    if body.into:
        if body.into not in service.exercises(doc):
            raise _missing("exercise")
        g.swaps[body.source] = body.into
    else:
        g.swaps.pop(body.source, None)
    store.save(doc)
    return {"gym": g.id, "swaps": g.swaps}


@router.post("/voice-key")
def make_voice_key() -> dict[str, Any]:
    """A new key for the Siri Shortcut (8.8), shown this once. Any old one stops working."""
    from app.gym import voice

    doc = store.load()
    key, digest = voice.new_key()
    doc.settings.voice_key_hash = digest
    store.save(doc)
    return {"key": key, "url": "/api/v1/gym-voice/log"}


@router.delete("/voice-key")
def drop_voice_key() -> dict[str, Any]:
    doc = store.load()
    doc.settings.voice_key_hash = ""
    store.save(doc)
    return {"key": None}


@router.get("/voice-log")
def voice_log() -> dict[str, Any]:
    from app.gym import voice

    return {"items": voice.queue()}


class Ack(BaseModel):
    ids: list[str] = Field(default_factory=list, max_length=100)


@router.post("/voice-log/ack")
def voice_ack(body: Ack) -> dict[str, Any]:
    from app.gym import voice

    return {"taken": voice.ack(body.ids)}


@router.get("/links")
def get_links() -> dict[str, Any]:
    return {"links": tidy.history_links(store.load())}


class LinkRequest(BaseModel):
    source: str = Field(max_length=60)
    into: str | None = Field(default=None, max_length=60)
    keep: bool = False  # True: it's its own exercise, stop asking


@router.post("/links")
def set_link(body: LinkRequest) -> dict[str, Any]:
    """Point the routine's exercise at the one your history is under (8.7), or say it's different."""
    doc = store.load()
    if body.keep or not body.into:
        if body.source not in doc.settings.links_kept:
            doc.settings.links_kept = [*doc.settings.links_kept, body.source][-200:]
        changed = 0
    else:
        try:
            changed = tidy.link(doc, body.source, body.into)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    store.save(doc)
    return {"changed": changed, "links": tidy.history_links(doc)}


@router.delete("/exercises/{exercise_id}")
def delete_exercise(exercise_id: str) -> dict[str, Any]:
    doc = store.load()
    before = len(doc.exercises)
    doc.exercises = [e for e in doc.exercises if e.id != exercise_id]
    if len(doc.exercises) == before:
        raise _missing("exercise of yours")
    store.save(doc)
    return {"deleted": exercise_id}


@router.get("/last")
def last_time(exercises: str = Query(default="", max_length=2000), exclude: str | None = Query(default=None, max_length=40)) -> dict[str, Any]:
    """What you lifted last time for each exercise (9.0): its working sets and the day. For an empty workout, an exercise
    added mid-workout or a swap, which have no plan to bring last time with them. `exclude` leaves out the workout being edited."""
    doc = store.load()
    out: dict[str, Any] = {}
    for ex in [x for x in exercises.split(",") if x][:40]:
        rows = [r for r in service.history(doc, ex) if r["session"] != exclude]
        if rows:
            out[ex] = {"date": rows[-1]["date"], "sets": rows[-1]["sets"]}
    return {"last": out}


@router.get("/exercises/{exercise_id}")
def exercise(exercise_id: str) -> dict[str, Any]:
    doc = store.load()
    ex = service.exercises(doc).get(exercise_id)
    if ex is None:
        raise _missing("exercise")
    rows = service.history(doc, exercise_id)
    return {"exercise": ex, "records": service.records(rows), "last": rows[-1] if rows else None,
            # 9.6: on an assisted exercise the chart's "best" is what you lifted (bodyweight less the help), so up is better
            "series": [{"date": r["date"], "e1rm": r["e1rm"], "best": r["best"].get("load") if ex.get("assisted") else r["best"].get("weight"),
                        "volume": r["volume"], "reps": r["reps"]} for r in rows[-60:]],
            "history": list(reversed(rows[-30:])), "fitness": watch.fitness(doc, exercise_id),
            "videos": [v.model_dump(exclude={"file"}) for v in sorted(doc.videos, key=lambda v: v.date, reverse=True) if v.exercise == exercise_id],
            "cues": doc.cues.get(exercise_id) or _library_cues(exercise_id), "cues_yours": exercise_id in doc.cues,
            "note": doc.exercise_notes.get(exercise_id, ""),  # 12.68: from My SETSTRA
            "percents": service.percent_chart(doc, exercise_id),
            "image": images.choice(doc, exercise_id, ex.get("name", exercise_id), ex.get("equipment", ""))}


def _library_cues(exercise_id: str) -> str:
    from app.gym import library

    return library.CUES.get(exercise_id, "")


@router.get("/templates")
def get_templates() -> dict[str, Any]:
    return {"templates": [t.model_dump() for t in templates.templates()]}


class NewRoutine(BaseModel):
    template: str | None = Field(default=None, max_length=40)
    routine: store.Routine | None = None


@router.post("/routines")
def add_routine(body: NewRoutine) -> dict[str, Any]:
    doc = store.load()
    if body.template:
        tpl = next((t for t in templates.templates() if t.id == body.template), None)
        if tpl is None:
            raise _missing("template")
        routine = tpl.model_copy(update={"id": store.new_id()})
    elif body.routine:
        routine = body.routine.model_copy(update={"id": store.new_id()})
    else:
        raise HTTPException(status_code=422, detail="Send a routine, or a template to copy.")
    if routine.active or not any(r.active for r in doc.routines):
        for r in doc.routines:
            r.active = False
        routine.active = True
    doc.routines.append(routine)
    store.save(doc)
    return routine.model_dump()


@router.put("/routines/{routine_id}")
def put_routine(routine_id: str, body: store.Routine) -> dict[str, Any]:
    doc = store.load()
    for i, r in enumerate(doc.routines):
        if r.id == routine_id:
            if body.active:
                for other in doc.routines:
                    other.active = False
            doc.routines[i] = body.model_copy(update={"id": routine_id})
            store.save(doc)
            return doc.routines[i].model_dump()
    raise _missing("routine")


@router.delete("/routines/{routine_id}")
def delete_routine(routine_id: str) -> dict[str, Any]:
    doc = store.load()
    kept = [r for r in doc.routines if r.id != routine_id]
    if len(kept) == len(doc.routines):
        raise _missing("routine")
    doc.routines = kept
    store.save(doc)
    return {"deleted": routine_id}


@router.get("/plan")
async def plan(routine: str, day: int | None = Query(default=None, ge=0, le=13), gym: str | None = Query(default=None, max_length=40),
               mode: Literal["normal", "tired", "short"] = "normal", hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    _refresh_effort_soon(hub)  # 12.35: behind the plan, not in front of it (each workout asked SirisAI for up to 6 s)
    doc = store.load()
    h = await _health(hub)
    deloading = coach.deload(doc, tasks.today())["active"]
    r = next((x for x in doc.routines if x.id == routine), None)
    if r is None or not r.days:
        raise _missing("routine")
    i = service.next_day(doc, r.id, tasks.today()) if day is None else min(day, len(r.days) - 1)
    d = r.days[i]
    names = service.exercises(doc)
    maxes = service.recent_max(doc, tasks.today())
    here = doc.settings.gym(gym)
    from app.gym import library

    out = []
    warmed: set[str] = set()
    todays = d.exercises[:coach.short_day(len(d.exercises))] if mode == "short" else d.exercises
    ask = smarter.ask_rir(doc, [x.exercise for x in todays], tasks.today())  # 12.15: "how many more could you have done?"
    smarter.drop_extra(doc)
    for p in todays:
        p, breaker = smarter.apply_breaker(doc, p)  # 12.15: a plateau change being tried
        spared = coach.spare(doc, p.exercise, gym)  # a sore spot (7.1): swap to something that spares it
        if spared and spared["swap"]:
            p = p.model_copy(update={"exercise": spared["swap"]})
        gym_swap = None
        if not spared and p.exercise in here.swaps and here.swaps[p.exercise] in names:  # this gym doesn't have it (8.8)
            gym_swap = {"from": p.exercise, "gym": here.name}
            p = p.model_copy(update={"exercise": here.swaps[p.exercise]})
        ready = {"band": "Recover", "score": "getting sick"} if h.get("sick") and mode != "tired" else h.get("readiness")  # 12.12
        sets, sug = coach.adjust(p, service.suggest(doc, p, gym), doc, ready, deloading, mode)
        nudge = doc.nudges.get(p.exercise)  # 11.14: a step up or down a session note asked for, used once
        if nudge and sug.get("weight"):
            fit = lambda w, x=p.exercise: service.loadable(doc, x, w)  # noqa: E731
            sug = {**sug, "weight": fit(max(0.0, sug["weight"] + nudge)), "per_set": [fit(max(0.0, w + nudge)) for w in sug.get("per_set") or []] or None,
                   "why": f"Your note said it felt {'easy' if nudge > 0 else 'too heavy'}: {'+' if nudge > 0 else '−'}{abs(nudge):g} {doc.settings.unit}. {sug['why']}"}
        ex = names.get(p.exercise, {})
        learned = watch.rest(doc, p.exercise, p.rest_s)  # the rest your heart rate needs (7.1)
        extra: dict[str, Any] = {}
        if spared:
            extra["niggle"] = {**spared, "from": d.exercises[len(out)].exercise if spared["swap"] else None}
        if learned:
            extra["rest_learned"] = learned
        if gym_swap:
            extra["gym_swap"] = gym_swap
        if breaker:
            extra["breaker"] = breaker
        if p.exercise in ask:
            extra["ask_rir"] = True
        extra["rep_records"] = smarter.rep_records(doc, p.exercise)  # 12.15: the best at each rep count, to celebrate a new one
        goal = smarter.goal_note(doc, p.exercise, tasks.today())
        if goal:
            sug = {**sug, "why": f"{sug['why']} {goal}"}
        cue = doc.cues.get(p.exercise) or library.CUES.get(p.exercise)
        if cue:
            extra["cues"] = cue
        # Warm up for the first exercise that works each main muscle (6.7).
        warm = service.warmups(doc, p.exercise, sug.get("weight"), gym) if ex.get("primary") not in warmed else []
        if warm:
            warmed.add(ex.get("primary", ""))
        out.append({**p.model_dump(), "sets": sets, "name": ex.get("name", p.exercise), "kind": ex.get("kind", "weight"), "equipment": ex.get("equipment"),
                    "last": service.last(doc, p.exercise), "suggest": sug, "warmups": warm, **extra,
                    "best_e1rm": service.best_e1rm(doc, p.exercise), "recent_max": maxes.get(p.exercise),
                    **({"rest_s": learned["seconds"]} if learned else {})})
    band = (h.get("readiness") or {}).get("band")
    note = (f"Short on time: the first {len(todays)} of {len(d.exercises)} exercises." if mode == "short" and len(todays) < len(d.exercises)
            else "Tired: a set fewer and 5% lighter on each." if mode == "tired" else None)
    if h.get("sick") and not note:  # 12.12
        note = f"You may be getting sick ({', '.join(h['sick'])}): a rest day is best. If you train, it's a set fewer and 5% lighter."
    return {"routine": r.id, "day": i, "title": f"{r.name}: {d.name}", "gym": doc.settings.gym(gym).id, "exercises": out, "deload": deloading, "mode": mode, "mode_note": note,
            "readiness": _ready(h.get("readiness")) if band else None, "sick": h.get("sick")}


@router.get("/warmups")
def get_warmups(exercise: str = Query(max_length=60), weight: float = Query(gt=0, le=2000), gym: str | None = Query(default=None, max_length=40)) -> dict[str, Any]:
    return {"warmups": service.warmups(store.load(), exercise, weight, gym)}


@router.get("/heatmap")
def get_heatmap(days: int = Query(default=371, ge=7, le=3700)) -> dict[str, Any]:
    return {"days": service.heatmap(store.load(), tasks.today(), days)}


async def _send_session(hub: Hub, doc: store.GymDoc, s: store.Session) -> bool:
    """The session with each set's time goes to SirisAI (6.96), which links it to the Watch workout and works out the effort.
    False when SirisAI couldn't be reached."""
    if not any(x.at for e in s.entries for x in e.sets):
        return True
    try:
        await sirisai_api.post(hub, "/siris/health/gym/session", json=coach.timeline(doc, s), timeout=8.0)
        return True
    except Exception as exc:  # noqa: BLE001
        log.info("Couldn't send the session to SirisAI: %s", exc)
        return False


async def _send_day(hub: Hub, doc: store.GymDoc, day: str) -> bool:
    """The day's gym sessions go to SirisAI as workouts (6.8), so strain and the training load count them,
    and a training summary (6.9) so chat and voice can answer about it. False when SirisAI couldn't be reached."""
    try:
        await sirisai_api.post(hub, "/siris/health/metrics", json=coach.as_workouts(doc, day), headers={"X-Health-Source": "sirisgym"}, timeout=8.0)
        await sirisai_api.post(hub, "/siris/health/gym", json=coach.for_sirisai(doc, tasks.today()), timeout=8.0)
        return True
    except Exception as exc:  # noqa: BLE001 - the workout is saved either way
        log.info("Couldn't send the gym day to SirisAI: %s", exc)
        return False


async def _send_body(hub: Hub) -> None:
    """12.78.1: a measurement or body goal changed: SirisAI has it now, not after the next workout. One it misses
    goes with that workout."""
    try:
        await sirisai_api.post(hub, "/siris/health/gym", json=coach.for_sirisai(store.load(), tasks.today()), timeout=8.0)
    except Exception as exc:  # noqa: BLE001 - it's saved here either way
        log.info("Couldn't send the measurements to SirisAI: %s", exc)


SEND_WAIT_S = 2.0  # 12.35: how long finishing a workout waits to say whether SirisAI got it


async def _send_saved(hub: Hub, session_id: str) -> bool:
    """12.35: a saved workout, and its day, to SirisAI; clears its waiting mark when both arrive. True when sent."""
    try:
        doc = store.load()
        s = next((x for x in doc.sessions if x.id == session_id), None)
        if s is None:
            return True
        if not (await _send_day(hub, doc, service.day_of(s.started_at)) and await _send_session(hub, doc, s)):
            return False
        fresh = store.load()  # it may have changed while SirisAI answered
        for x in fresh.sessions:
            if x.id == session_id and x.ai_pending:
                x.ai_pending = False
                store.save(fresh)
        return True
    except Exception:  # noqa: BLE001 - it stays waiting; the resend loop tries again
        logger.info("Couldn't send a workout to SirisAI", exc_info=True)
        return False


def waiting(doc: store.GymDoc) -> dict[str, Any]:
    """12.35: the workouts SirisAI hasn't got yet (it was down or slow), for a line on Today and in Settings."""
    w = sorted((s for s in doc.sessions if s.ai_pending), key=lambda s: s.started_at)
    return {"count": len(w), "oldest": service.day_of(w[0].started_at) if w else None, "every_minutes": RESEND_EVERY_S // 60}


@router.get("/sirisai")
def sirisai_waiting() -> dict[str, Any]:
    return waiting(store.load())


@router.post("/sirisai/send")
async def sirisai_send(hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    """12.35: send the waiting workouts now, rather than at the next five-minute try."""
    sent = await resend_pending(hub)
    return {"sent": sent, **waiting(store.load())}


async def resend_pending(hub: Hub) -> int:
    """Workouts saved while SirisAI was down go again (8.6), oldest first; stops at the first that still can't.
    Returns how many went."""
    doc = store.load()
    sent = 0
    for s in sorted((x for x in doc.sessions if x.ai_pending), key=lambda x: x.started_at):
        if not (await _send_day(hub, doc, service.day_of(s.started_at)) and await _send_session(hub, doc, s)):
            break
        fresh = store.load()  # it may have changed while we waited on SirisAI
        for x in fresh.sessions:
            if x.id == s.id:
                x.ai_pending = False
        store.save(fresh)
        sent += 1
    return sent


RESEND_EVERY_S = 300


async def resend_loop(get_hub: Any) -> None:
    """Every five minutes, send SirisAI what it missed while it was down (8.6)."""
    while True:
        try:
            from app import jobs

            with jobs.track("gym-resend"):  # 12.7
                jobs.check_on("gym-resend")
                if any(s.ai_pending for s in store.load().sessions):
                    await resend_pending(get_hub())
        except Exception as exc:  # noqa: BLE001 - keep trying
            log.warning("Couldn't resend workouts to SirisAI: %s", exc)
        await asyncio.sleep(RESEND_EVERY_S)


@router.get("/active")
async def active_workout() -> dict[str, Any]:
    """The workout in progress, if any (12.26): the same one on the phone, the PC and the Watch."""
    return active.load()


@router.put("/active")
async def put_active_workout(body: active.ActivePut) -> dict[str, Any]:
    try:
        return active.put(body)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except active.Conflict:
        raise HTTPException(status_code=409, detail=active.load())


@router.delete("/active")
async def end_active_workout(id: str | None = Query(default=None, max_length=40),
                             how: Literal["finished", "discarded"] = "finished",
                             by: str = Query(default="", max_length=40)) -> dict[str, Any]:
    return active.end(id, how, by)


@router.put("/active/vitals")
async def active_vitals(body: active.Vitals) -> dict[str, Any]:
    """Live heart rate and calories from the Watch, sent on by the iPhone every few seconds. Kept in memory only."""
    active.set_vitals(body)
    return {"ok": True}


@router.post("/sessions")
async def save_session(body: store.Session, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    if store.parse_when(body.started_at).replace(tzinfo=None) > datetime.now() + timedelta(days=1):
        raise HTTPException(status_code=422, detail="That workout starts in the future: check the phone's date.")
    doc = store.load()
    known = service.exercises(doc)
    for e in body.entries:  # 8.7: an exercise SirisGym doesn't know is kept as one of yours, to name later, not saved as a bare id
        if e.exercise not in known:
            doc.exercises.append(store.CustomExercise(id=e.exercise, name=e.exercise.replace("-", " ").replace("_", " ").strip().title()[:80] or "Exercise",
                                                      primary="full body"))
            known = service.exercises(doc)
    was = next((s for s in doc.sessions if s.id == body.id), None)
    if body.feel is None and was is not None:
        body.feel = was.feel
    if body.rating is None and was is not None:
        body.rating = was.rating  # 12.68: correcting a workout here keeps how hard it was
    if was and was.effort and not body.effort:
        body.effort = was.effort  # the Watch's verdict is kept on the server; the phone doesn't send it back
    doc.sessions = [s for s in doc.sessions if s.id != body.id]
    if not body.ended_at:
        body.ended_at = store.now()
    body.gym = body.gym or doc.settings.current_gym
    doc.sessions.append(body)
    if was is None:  # 11.14: a new workout uses up the step its exercises were waiting for
        for e in body.entries:
            doc.nudges.pop(e.exercise, None)
    found: list[dict[str, Any]] = []
    if body.note and body.note.strip() and (was is None or (was.note or "") != body.note):
        found = notes.add(doc, body, notes.rules(body.note, notes.entries_of(doc, body)))
    body.ai_pending = True  # 12.35: until SirisAI has it
    store.save(doc)
    if body.note and body.note.strip() and (was is None or (was.note or "") != body.note):
        asyncio.create_task(_read_note_with_model(body.id))
    # 12.35: the workout is saved as waiting for SirisAI, then sent behind the answer. Finishing used to wait for three
    # calls to SirisAI in a row (15 s when it was slow). If the send is quick the answer says how it went; if not,
    # it carries on, and the resend loop (8.6) picks up anything that never arrived, even after a restart.
    send = asyncio.create_task(_send_saved(hub, body.id))
    try:
        ai_pending = not await asyncio.wait_for(asyncio.shield(send), timeout=SEND_WAIT_S)
    except asyncio.TimeoutError:
        ai_pending = False  # still going: not known to have failed
    doc = store.load()
    body = next((x for x in doc.sessions if x.id == body.id), body)
    return {"summary": service.summary(doc, body), "records": service.new_records(doc, body), "ai_pending": ai_pending,
            "compare": service.compare(doc, body),
            "note_actions": [{**a, "text": notes.text_of(a, doc.settings.unit, doc.settings.increment)} for a in found]}


async def _read_note_with_model(session_id: str) -> None:
    """11.14: the local model reads the note too, after the workout's saved, for what the rules missed."""
    try:
        doc = store.load()
        s = next((x for x in doc.sessions if x.id == session_id), None)
        if s is None or not s.note:
            return
        extra = await notes.model(s.note, notes.entries_of(doc, s))
        if extra:
            doc = store.load()  # it may have changed while the model read
            s = next((x for x in doc.sessions if x.id == session_id), None)
            if s is not None and notes.add(doc, s, extra):
                store.save(doc)
    except Exception:  # noqa: BLE001 - never more than a missed suggestion
        logger.info("Reading a session note with the model failed", exc_info=True)


class NoteIn(BaseModel):
    note: str = Field(default="", max_length=2000)


@router.post("/setstra/sync")
async def setstra_sync(body: setstra.SetstraSync, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    """12.37: SETSTRA's workouts and your exercises, saved by id (app/gym/setstra.py), then sent to SirisAI."""
    doc = store.load()
    try:
        out = setstra.apply(doc, body)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    for sid in out.notes:  # the note rules, as for a workout finished here
        s = next((x for x in doc.sessions if x.id == sid), None)
        if s is not None:
            notes.add(doc, s, notes.rules(s.note, notes.entries_of(doc, s)))
    store.save(doc)
    for sid in out.notes:
        asyncio.create_task(_read_note_with_model(sid))
    for sid in out.created + out.updated + out.efforts:  # behind the answer; the resend loop picks up anything that doesn't arrive
        asyncio.create_task(_send_saved(hub, sid))
    if out.measurements or body.measurements_deleted:
        asyncio.create_task(_send_body(hub))
    return {**out.model_dump(exclude={"notes"}), "status": setstra.status(doc), "total_sessions": len(doc.sessions)}


@router.put("/setstra/recovery")
def setstra_recovery(body: setstra.SetstraRecovery) -> dict[str, Any]:
    """12.51: My SETSTRA's recovery for each muscle, so the SETSTRA page shows the same as the app."""
    doc = store.load()
    setstra.keep_recovery(doc, body)
    store.save(doc)
    return {"ok": True, "recovery": coach.recovery(doc, datetime.now(timezone.utc))}


@router.put("/sessions/{session_id}/note")
async def set_note(session_id: str, body: NoteIn) -> dict[str, Any]:
    """A note on a finished workout (11.14), read at once for what it asks; the local model reads it too, after."""
    doc = store.load()
    s = next((x for x in doc.sessions if x.id == session_id), None)
    if s is None:
        raise HTTPException(status_code=404, detail="No such workout.")
    changed = (s.note or "").strip() != body.note.strip()
    s.note = body.note.strip()
    found = notes.add(doc, s, notes.rules(s.note, notes.entries_of(doc, s))) if changed and s.note else []
    store.save(doc)
    if changed and s.note:
        asyncio.create_task(_read_note_with_model(session_id))
    return {"note": s.note, "note_actions": [{**a, "text": notes.text_of(a, doc.settings.unit, doc.settings.increment)} for a in found]}


class NoteAct(BaseModel):
    act: Literal["apply", "dismiss"]


@router.post("/note-actions/{action_id}")
def note_action(action_id: str, body: NoteAct) -> dict[str, Any]:
    """Do what a session note suggested, or leave it (11.14)."""
    doc = store.load()
    try:
        out = notes.apply(doc, action_id, tasks.today().isoformat()) if body.act == "apply" else {"done": "", "actions": notes.dismiss(doc, action_id)}
    except KeyError:
        raise HTTPException(status_code=404, detail="That suggestion has been answered already.") from None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    store.save(doc)
    return out


class Feel(BaseModel):
    feel: int = Field(ge=1, le=5)


@router.post("/sessions/{session_id}/feel")
def session_feel(session_id: str, body: Feel) -> dict[str, Any]:
    doc = store.load()
    s = next((x for x in doc.sessions if x.id == session_id), None)
    if s is None:
        raise _missing("session")
    s.feel = body.feel
    store.save(doc)
    return {"id": session_id, "feel": s.feel}


class FixedSet(BaseModel):
    weight: float | None = Field(default=None, ge=0, le=2000)
    reps: int | None = Field(default=None, ge=0, le=1000)
    seconds: int | None = Field(default=None, ge=0, le=86400)
    km: float | None = Field(default=None, ge=0, le=1000)


class FixSets(BaseModel):
    exercise: str = Field(max_length=60)
    sets: list[FixedSet] = Field(min_length=1, max_length=200)


@router.put("/sessions/{session_id}/sets")
async def fix_sets(session_id: str, body: FixSets, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    """Correct one exercise's working sets in a saved workout (8.7), in order, e.g. a 210 kg squat that was 21 or 70.
    Warm-ups and the rest of the workout stay as they were."""
    doc = store.load()
    s = next((x for x in doc.sessions if x.id == session_id), None)
    if s is None:
        raise _missing("session")
    entry = next((e for e in s.entries if e.exercise == body.exercise and service.working(e.sets)), None)
    if entry is None:
        raise _missing("exercise in that workout")
    work = [x for x in entry.sets if x.done and x.type != "warmup"]
    if len(work) != len(body.sets):
        raise HTTPException(status_code=422, detail=f"That workout has {len(work)} working sets of it, not {len(body.sets)}.")
    for x, fixed in zip(work, body.sets):
        for k, v in fixed.model_dump().items():
            setattr(x, k, v)
    s._held = None
    store.save(doc)
    await _send_day(hub, doc, service.day_of(s.started_at))
    return {"summary": service.summary(doc, s), "records": service.new_records(doc, s)}


@router.get("/sessions")
def sessions(month: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$")) -> dict[str, Any]:
    doc = store.load()
    picked = [s for s in doc.sessions if not month or service.day_of(s.started_at).startswith(month)]
    known = service.exercises(doc)
    return {"sessions": [service.summary(doc, s, known) for s in reversed(picked)]}


@router.get("/sessions/{session_id}")
async def session(session_id: str, hub: Hub = Depends(get_hub), watch: bool = True) -> dict[str, Any]:
    """One workout in full. `watch=false` skips finding its Watch workout (SirisAI asks
    that way: it has the heart rate itself, and the lookup would call back into it)."""
    from app.health import service as health

    doc = store.load()
    s = next((x for x in doc.sessions if x.id == session_id), None)
    if s is None:
        raise _missing("session")
    names = service.exercises(doc)
    found = None
    if watch:
        try:
            found = coach.watch_for(s, await asyncio.wait_for(health.workouts(hub, 400), timeout=6))
        except Exception:  # noqa: BLE001
            quiet.note()
            found = None
    return {**s.model_dump(), "summary": service.summary(doc, s), "records": service.new_records(doc, s), "watch": found,
            "entries": [{**e.model_dump(), "name": names.get(e.exercise, {}).get("name", e.exercise),
                         "assisted": bool(names.get(e.exercise, {}).get("assisted")), "per_side": bool(names.get(e.exercise, {}).get("per_side"))}
                        for e in s.entries]}


class ReviewRequest(BaseModel):
    verdict: Literal["", "real", "wrong"]


@router.post("/sessions/{session_id}/review")
async def review_session(session_id: str, body: ReviewRequest, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    """Your call on an imported day too big to be one workout. It's never deleted: "real" counts it, "wrong" keeps it out."""
    doc = store.load()
    s = next((x for x in doc.sessions if x.id == session_id), None)
    if s is None:
        raise _missing("session")
    s.review = body.verdict
    store.save(doc)
    doc = store.load()  # worked out afresh, with the new verdict
    await _send_day(hub, doc, service.day_of(s.started_at))  # what SirisAI goes by follows your call
    return {"id": session_id, "review": body.verdict, "left": sum(1 for x in doc.sessions if store.held(x) and not x.review)}


@router.get("/duplicates")
def duplicates() -> dict[str, Any]:
    return {"duplicates": tidy.duplicates(store.load())}


class MergeRequest(BaseModel):
    source: str = Field(max_length=60)
    into: str = Field(max_length=60)


@router.post("/merge")
def merge(body: MergeRequest) -> dict[str, Any]:
    """Merge one of your exercises into another; a copy of the file is kept first."""
    doc = store.load()
    try:
        out = tidy.merge(doc, body.source, body.into)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    store.backup("before-merge")
    store.save(doc)
    return out


@router.post("/duplicates/dismiss")
def dismiss_duplicate(body: MergeRequest) -> dict[str, Any]:
    """These two aren't the same (8.6): they won't be suggested as a pair again."""
    doc = store.load()
    tidy.not_same(doc, body.source, body.into)
    store.save(doc)
    return {"duplicates": tidy.duplicates(doc)}


@router.get("/merges")
def list_merges() -> dict[str, Any]:
    return {"merges": tidy.merges(store.load())}


@router.post("/merges/{merge_id}/undo")
def undo_merge(merge_id: str) -> dict[str, Any]:
    """Unmerge (8.6): the exercise and its sets come back. A copy of the file is kept first."""
    doc = store.load()
    try:
        out = tidy.unmerge(doc, merge_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    store.backup("before-unmerge")
    store.save(doc)
    return out


@router.get("/coach")
async def weekly_coach(hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    """The week's one or two changes, from SirisAI (training, sleep, recovery, protein). Nothing when it isn't connected."""
    return await sirisai_api.get(hub, "/siris/health/gym/coach", timeout=15.0) or {"changes": [], "enough": False, "text": ""}


@router.get("/morning")
async def morning(hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    """The morning card: today's workout and readiness, and what it takes to start it."""
    doc = store.load()
    today = tasks.today()
    h = await _health(hub)
    readiness = h.get("readiness")
    plan = coach.today_for_brief(doc, today, readiness)
    active = next((r for r in doc.routines if r.active), None)
    if not plan or not active:
        return {"plan": None}
    return {"plan": plan, "routine": active.id, "day": service.next_day(doc, active.id, today), "gym": doc.settings.current_gym,
            "shortcut": doc.settings.shortcut_start, "readiness": _ready(readiness)}


@router.delete("/sessions/{session_id}")
def delete_session(session_id: str) -> dict[str, Any]:
    doc = store.load()
    kept = [s for s in doc.sessions if s.id != session_id]
    if len(kept) == len(doc.sessions):
        raise _missing("session")
    doc.sessions = kept
    store.save(doc)
    return {"deleted": session_id}


@router.get("/plates")
def get_plates(weight: float = Query(ge=0, le=2000)) -> dict[str, Any]:
    s = store.load().settings
    return service.plates(weight, s.bar, s.plates)


@router.post("/import")
async def import_file(file: UploadFile = File(...), unit: str = Form("auto"), dry_run: bool = Form(True), choices: str = Form("{}"),
                      skip_logged: bool = Form(True)) -> dict[str, Any]:
    raw = await file.read()
    if len(raw) > 100_000_000:
        raise HTTPException(status_code=413, detail="That file is over 100 MB.")
    try:
        rows = importer.read_upload(raw, file.filename or "", unit if unit in ("kg", "lb") else None)
    except Exception as exc:  # a broken zip, a binary file
        raise HTTPException(status_code=422, detail=f"Couldn't read that file ({exc.__class__.__name__}).") from exc
    if not rows:
        raise HTTPException(status_code=422, detail="No workouts found. The file needs columns for a date and an exercise, "
                                                    "and either weight and reps, or sets written like 60x10,62.5x8.")
    doc = store.load()
    if dry_run:
        return {"preview": importer.preview(doc, rows)}
    try:
        picked = json.loads(choices or "{}")
    except ValueError:
        picked = {}
    return {"imported": importer.commit(doc, rows, {str(k): str(v) for k, v in picked.items()} if isinstance(picked, dict) else {}, skip_logged)}


@router.post("/cleanup")
def cleanup(dry_run: bool = Query(default=False)) -> dict[str, Any]:
    """Take out exercises with nothing logged (6.95): empty entries in workouts, and your own exercises with no data
    that no routine uses. Workouts themselves are kept; a copy of gym.json is saved first."""
    doc = store.load()
    out = store.clean_empty(doc)
    if not dry_run and (out["entries_removed"] or out["exercises_removed"]):
        store.backup("before-cleanup")
        store.save(doc)
    return {**out, "dry_run": dry_run}



# -- 6.9: the programme builder, body measurements, progress photos, the rest timer on the lock screen --

@router.post("/builder")
def build_programme(body: builder.BuildRequest) -> dict[str, Any]:
    """A routine drafted from a goal, to edit and save (it isn't saved here)."""
    return builder.build(body)


@router.get("/body")
async def body(hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    doc = store.load()
    h = await _health(hub)
    return {"measurements": [m.model_dump() for m in sorted(doc.measurements, key=lambda m: m.date)],
            "photos": [p.model_dump(exclude={"file"}) for p in sorted(doc.photos, key=lambda p: p.date)],
            "weight": coach.weights(doc, h.get("weight_series") or []),
            "goals": {k: g.model_dump() for k in store.BODY_PARTS if (g := doc.body_goals.get(k))}}


@router.get("/setstra/app")
def app_settings() -> dict[str, Any]:
    """12.71: how My SETSTRA looks and works on the iPhone, as it last sent it. Empty until it has."""
    return {"settings": store.load().app_settings}


@router.put("/setstra/app")
def put_app_settings(body: dict[str, Any]) -> dict[str, Any]:
    """12.71: change some of them here; My SETSTRA takes them when it next comes forward."""
    doc = store.load()
    if not doc.app_settings:
        raise HTTPException(status_code=409, detail="My SETSTRA hasn't sent its settings yet. Open it on the iPhone first.")
    bad = setstra.take_app(doc, body)
    if bad:
        raise HTTPException(status_code=422, detail=f"SirisOS can't use that for {', '.join(bad)}.")
    store.save(doc)
    return {"settings": doc.app_settings}


@router.post("/measurements")
def add_measurement(m: store.Measurement, behind: BackgroundTasks, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    doc = store.load()
    doc.measurements = [x for x in doc.measurements if x.id != m.id]
    doc.measurements.append(m)
    store.save(doc)
    behind.add_task(_send_body, hub)
    return m.model_dump()


@router.delete("/measurements/{measurement_id}")
def delete_measurement(measurement_id: str, behind: BackgroundTasks, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    doc = store.load()
    kept = [x for x in doc.measurements if x.id != measurement_id]
    if len(kept) == len(doc.measurements):
        raise _missing("measurement")
    doc.measurements = kept
    store.save(doc)
    behind.add_task(_send_body, hub)
    return {"deleted": measurement_id}


PHOTO_TYPES = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "image/heic": "heic", "image/heif": "heic"}
MAX_PHOTO = 20 * 1024 * 1024


@router.post("/photos")
async def add_photo(date: Annotated[IsoDay, Form(pattern=r"^\d{4}-\d{2}-\d{2}$")], file: UploadFile = File(...), pose: str = Form("front"),
                    note: str = Form("", max_length=200),
                    id: str | None = Form(default=None, pattern=r"^[A-Za-z0-9-]{1,40}$")) -> dict[str, Any]:
    """12.71: `id` is My SETSTRA's own for the photo, so sending one again never doubles it."""
    if id and (had := next((p for p in store.load().photos if p.id == id), None)):
        return had.model_dump(exclude={"file"})
    ext = PHOTO_TYPES.get((file.content_type or "").lower())
    if not ext:
        raise HTTPException(status_code=415, detail="Send a JPEG, PNG, WebP or HEIC photo.")
    raw = await file.read(MAX_PHOTO + 1)
    if len(raw) > MAX_PHOTO:
        raise HTTPException(status_code=413, detail="That photo is over 20 MB.")
    photo = store.Photo(date=date, pose=pose if pose in ("front", "side", "back") else "other", note=note, file="",
                        **({"id": id} if id else {}))
    photo.file = f"{photo.id}.{ext}"
    (store.photo_dir() / photo.file).write_bytes(raw)
    doc = store.load()
    doc.photos = [p for p in doc.photos if p.id != photo.id]
    doc.photos.append(photo)
    doc.photos_removed = [n for n in doc.photos_removed if n != photo.file]
    store.save(doc)
    return photo.model_dump(exclude={"file"})


@router.get("/photos/{photo_id}")
def get_photo(photo_id: str) -> FileResponse:
    p = next((x for x in store.load().photos if x.id == photo_id), None)
    path = store.photo_file(p.file) if p else None
    if p is None or path is None or not path.is_file():
        raise _missing("photo")
    return FileResponse(path, headers={"Cache-Control": "private, max-age=86400"})


@router.delete("/photos/{photo_id}")
def delete_photo(photo_id: str) -> dict[str, Any]:
    doc = store.load()
    p = next((x for x in doc.photos if x.id == photo_id), None)
    if p is None:
        raise _missing("photo")
    store.set_photo_aside(doc, p.file)
    doc.photos = [x for x in doc.photos if x.id != photo_id]
    store.save(doc)
    return {"deleted": photo_id}


class RestRequest(BaseModel):
    seconds: int = Field(ge=5, le=900)
    next: str = Field(default="", max_length=120)


_rest: dict[str, asyncio.Task] = {}
rest_info: dict[str, Any] = {}  # the rest running now: until (epoch seconds) and the next set


async def _ring(seconds: int, text: str) -> None:
    from app.push import notifier

    await asyncio.sleep(seconds)
    await notifier.deliver([notifier.message(f"gym-rest-{store.new_id()}", "gym", "Rest's over", text or "Next set.", url="/gym/workout", urgency="high")])


@router.post("/rest")
async def start_rest(body: RestRequest) -> dict[str, Any]:
    """A push when the rest is over (6.9), so the phone can be locked between sets. A new rest replaces the last."""
    if (old := _rest.pop("current", None)) is not None:
        old.cancel()
    _rest["current"] = asyncio.create_task(_ring(body.seconds, body.next))
    rest_info.update(until=time.time() + body.seconds, next=body.next)  # for the iPhone widget (9.4)
    return {"ringing_in": body.seconds}


@router.delete("/rest")
async def stop_rest() -> dict[str, Any]:
    rest_info.clear()
    if (old := _rest.pop("current", None)) is not None:
        old.cancel()
        return {"stopped": True}
    return {"stopped": False}



# -- 6.93: swap an exercise, protein, a gym slot in the calendar --

@router.get("/swap")
def swap(exercise: str = Query(max_length=60), gym: str | None = Query(default=None, max_length=40)) -> dict[str, Any]:
    return {"options": coach.swaps(store.load(), exercise, gym)}


async def year_of_health(hub: Hub) -> list[dict[str, Any]] | None:
    """A year of Apple Health days from SirisAI, or None when it isn't there (or is in guest mode)."""
    try:
        body = await asyncio.wait_for(sirisai_api.get(hub, "/siris/hub/v1/health/days", params={"days": 370}), timeout=10)
    except Exception:  # noqa: BLE001
        quiet.note()
        return None
    return None if not body or body.get("guest_mode") else list(body.get("days") or [])


@router.get("/good-sessions")
async def good_sessions(hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    """9.6: what goes with your best and worst sessions: sleep, resting heart rate, time of day, caffeine."""
    return good.findings(store.load(), await year_of_health(hub), tasks.today())


@router.get("/protein")
async def protein(hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    """Today's protein against a target from your bodyweight (Apple Health, via SirisAI) and whether you trained."""
    h = await _health(hub)
    eaten = None
    try:
        body = await asyncio.wait_for(sirisai_api.get(hub, "/siris/hub/v1/health/days", params={"days": 1}), timeout=6)
        today = tasks.today().isoformat()
        for d in (body or {}).get("days") or []:
            if str(d.get("date")) == today:
                m = d.get("metrics") or {}
                vals = [m.get("protein_g"), m.get("meal_protein_g_estimate")]
                eaten = max((float(v) for v in vals if v is not None), default=None)
    except Exception:  # noqa: BLE001
        quiet.note()
        pass
    return coach.protein(store.load(), tasks.today(), h.get("weight_kg"), eaten)


class ScheduleRequest(BaseModel):
    day: IsoDay | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    minutes: int = Field(default=60, ge=15, le=180)
    title: str = Field(default="", max_length=80)
    dry_run: bool = True


@router.post("/schedule")
async def schedule(body: ScheduleRequest, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    """A gym slot in the calendar (6.93): the first free gap that day (early, lunch, after work, then any time),
    shown first (dry_run) and added on a second tap, through SirisAI's calendar."""
    from datetime import date as date_type, timedelta as td

    from app.calendar import service as calendar
    from app.health import service as health

    doc = store.load()
    day = date_type.fromisoformat(body.day) if body.day else tasks.today()
    got = await calendar.events(hub, day, day + td(days=1))
    if got.get("events") is None:
        raise HTTPException(status_code=502, detail="Couldn't read the calendar from SirisAI.")
    slot = coach.free_slot(got["events"], day, body.minutes)
    if slot is None:
        return {"slot": None, "detail": f"No free {body.minutes} minutes on {day.isoformat()} between 6am and 9pm."}
    active = next((r for r in doc.routines if r.active), None)
    title = body.title or (f"Gym: {active.days[service.next_day(doc, active.id, day)].name}" if active and active.days else "Gym")
    out = {"slot": {"start": slot[0].isoformat(timespec="minutes"), "end": slot[1].isoformat(timespec="minutes")}, "title": title}
    if body.dry_run:
        return out
    result = await health.tool(hub, "calendar_create_event", {"summary": title, "start": slot[0].isoformat(), "end": slot[1].isoformat()})
    return {**out, "added": True, "result": result}



@router.get("/sessions/{session_id}/effort")
async def session_effort(session_id: str, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    """The Watch's heart rate lined up with each set, and the effort per exercise, from SirisAI (6.96, SirisAI 4.28)."""
    doc = store.load()
    s = next((x for x in doc.sessions if x.id == session_id), None)
    if s is None:
        raise _missing("session")
    if not any(x.at for e in s.entries for x in e.sets):
        return {"linked": False, "why": "This workout has no set times (it was imported, or logged before 6.96), so it can't be lined up with the Watch."}
    body = await sirisai_api.get(hub, f"/siris/health/gym/session/{session_id}/analysis", timeout=15.0)
    if body is None:
        return {"linked": False, "why": "SirisAI didn't answer (it needs 4.28 or later)."}
    if not body.get("linked") and "hasn't had this workout" in str(body.get("why")):
        await _send_session(hub, doc, s)  # sent again (it may have been saved offline, or before SirisAI was updated)
        body = await sirisai_api.get(hub, f"/siris/health/gym/session/{session_id}/analysis", timeout=15.0) or body
    if watch.keep(s, body):
        store.save(doc)
    return _with_setstra_effort(s, body)


def _with_setstra_effort(s: store.Session, body: dict[str, Any]) -> dict[str, Any]:
    """12.61: the workout's heart rate from SirisAI, with SETSTRA's effort per exercise where SETSTRA scored it, so the
    page shows the same number as the app."""
    if not setstra.scored_by_setstra(s.effort) or not body.get("linked"):
        return body
    exercises = []
    for e in body.get("exercises") or []:
        mine = s.effort.get(e.get("id") or "")
        exercises.append({**e, "effort": mine.get("effort"), "effort_basis": "setstra", "usual_top": mine.get("usual_top", e.get("usual_top"))}
                         if mine else e)
    return {**body, "exercises": exercises}


_TRIED: dict[str, float] = {}


async def _refresh_effort(hub: Hub, doc: store.GymDoc) -> store.GymDoc:
    """Ask SirisAI about recent workouts it hasn't given a verdict on (7.1), at most
    every half hour each, so what to lift and the rest timer use the Watch."""
    found: dict[str, Any] = {}
    for s in watch.pending(doc, tasks.today().isoformat()):
        if time.monotonic() - _TRIED.get(s.id, -1e9) < 1800:
            continue
        _TRIED[s.id] = time.monotonic()
        try:
            body = await sirisai_api.get(hub, f"/siris/health/gym/session/{s.id}/analysis", timeout=6.0)
        except Exception:  # noqa: BLE001
            quiet.note()
            body = None
        if body:
            found[s.id] = body
    if not found:
        return doc
    fresh = store.load()  # 12.35: a workout may have been saved while SirisAI answered; don't write over it
    changed = False
    for s in fresh.sessions:
        if s.id in found and watch.keep(s, found[s.id]):
            changed = True
    if changed:
        store.save(fresh)
    return fresh


_effort_task: asyncio.Task | None = None


def _refresh_effort_soon(hub: Hub) -> None:
    """12.35: _refresh_effort, started behind a page rather than awaited; one at a time."""
    global _effort_task
    if _effort_task is None or _effort_task.done():
        _effort_task = asyncio.create_task(_refresh_effort_quietly(hub))


async def _refresh_effort_quietly(hub: Hub) -> None:
    try:
        await _refresh_effort(hub, store.load())
    except Exception:  # noqa: BLE001 - only a verdict missed until next time
        logger.info("Couldn't refresh the Watch's effort", exc_info=True)


@router.post("/effort/refresh")
async def refresh_effort(hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    doc = await _refresh_effort(hub, store.load())
    return {"waiting": len(watch.pending(doc, tasks.today().isoformat()))}


# -- 7.1: niggles, form videos, backups and export --

class NiggleRequest(BaseModel):
    area: Literal["shoulder", "elbow", "wrist", "lower back", "knee"]
    note: str = Field(default="", max_length=200)


@router.get("/niggles")
def niggles() -> dict[str, Any]:
    doc = store.load()
    return {"niggles": [n.model_dump() for n in reversed(doc.niggles)], "areas": store.AREAS}


@router.post("/niggles")
def add_niggle(body: NiggleRequest) -> dict[str, Any]:
    doc = store.load()
    n = next((x for x in doc.niggles if x.area == body.area and not x.healed), None)
    if n:
        n.note = body.note or n.note
    else:
        n = store.Niggle(area=body.area, note=body.note, started=tasks.today().isoformat())
        doc.niggles.append(n)
    store.save(doc)
    return n.model_dump()


@router.post("/niggles/{niggle_id}/healed")
def heal_niggle(niggle_id: str) -> dict[str, Any]:
    doc = store.load()
    n = next((x for x in doc.niggles if x.id == niggle_id), None)
    if n is None:
        raise _missing("niggle")
    n.healed = tasks.today().isoformat()
    store.save(doc)
    return n.model_dump()


VIDEO_TYPES = {"video/mp4": "mp4", "video/quicktime": "mov", "video/webm": "webm", "video/x-m4v": "m4v"}
VIDEO_MAX = 300 * 1024 * 1024


@router.post("/videos")
async def add_video(file: UploadFile = File(...), exercise: str = Form(..., max_length=60), session: str | None = Form(None),
                    set: int | None = Form(None), weight: float | None = Form(None), reps: int | None = Form(None),
                    note: str = Form("", max_length=200), date: str | None = Form(None)) -> dict[str, Any]:
    ext = VIDEO_TYPES.get((file.content_type or "").lower())
    if not ext:
        raise HTTPException(status_code=415, detail="Send an MP4, MOV or WebM video.")
    v = store.Video(date=date or tasks.today().isoformat(), exercise=exercise, session=session, set=set, weight=weight, reps=reps,
                    note=note, file="", type=file.content_type or "video/mp4")
    v.file = f"{v.id}.{ext}"
    path = store.video_dir() / v.file
    size = 0
    with path.open("wb") as out:
        while chunk := await file.read(1024 * 1024):
            size += len(chunk)
            if size > VIDEO_MAX:
                out.close()
                path.unlink(missing_ok=True)
                raise HTTPException(status_code=413, detail="That video is over 300 MB: trim it to the set.")
            out.write(chunk)
    doc = store.load()
    doc.videos.append(v)
    store.save(doc)
    return v.model_dump(exclude={"file"})


@router.get("/videos")
def videos(exercise: str | None = Query(default=None, max_length=60)) -> dict[str, Any]:
    doc = store.load()
    return {"videos": [v.model_dump(exclude={"file"}) for v in sorted(doc.videos, key=lambda v: v.date, reverse=True)
                       if exercise is None or v.exercise == exercise]}


@router.get("/videos/{video_id}")
def get_video(video_id: str) -> FileResponse:
    v = next((x for x in store.load().videos if x.id == video_id), None)
    path = store.video_dir() / v.file if v else None
    if path is None or not path.exists():
        raise _missing("video")
    return FileResponse(path, media_type=v.type)


@router.delete("/videos/{video_id}")
def delete_video(video_id: str) -> dict[str, Any]:
    doc = store.load()
    v = next((x for x in doc.videos if x.id == video_id), None)
    if v is None:
        raise _missing("video")
    (store.video_dir() / v.file).unlink(missing_ok=True)
    doc.videos = [x for x in doc.videos if x.id != video_id]
    store.save(doc)
    return {"deleted": video_id}


@router.get("/backups")
def list_backups() -> dict[str, Any]:
    return {"backups": store.backups()}


class RestoreRequest(BaseModel):
    name: str = Field(max_length=80)


@router.post("/backups/restore")
def restore_backup(body: RestoreRequest) -> dict[str, Any]:
    if body.name not in {b["name"] for b in store.backups()}:
        raise _missing("backup")
    try:
        return store.restore(body.name)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/export.csv")
def export_csv() -> Response:
    """Every set ever logged, one row each, in kg, km and seconds (7.1)."""
    return Response(service.to_csv(store.load()), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="setstra-{tasks.today().isoformat()}.csv"'})


@router.get("/export.json")
def export_json() -> Response:
    from app.goals import service as year_goals

    doc = store.load()
    if year_goals.adopt_setstra(doc, tasks.today()):
        store.save(doc)
    # 12.68: which of My SETSTRA's lists this SirisOS keeps, so the app never reads one it doesn't know as emptied.
    body = {"setstra_sync": setstra.SYNC_LEVEL, **doc.model_dump(mode="json")}
    return Response(json.dumps(body, indent=1, ensure_ascii=False), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="setstra-{tasks.today().isoformat()}.json"'})



# The Siri Shortcut's route (8.8): no sign-in, just the SirisGym key, and all it can do is add a set to the queue.
voice_router = APIRouter(prefix="/api/v1/gym-voice", tags=["gym"])


class Spoken(BaseModel):
    text: str = Field(min_length=1, max_length=200)


@voice_router.post("/log")
def voice_log_from_siri(body: Spoken, x_sirisgym_key: str | None = Header(default=None)) -> dict[str, Any]:
    from app.gym import voice

    if not voice.matches(x_sirisgym_key, store.load().settings.voice_key_hash):
        raise HTTPException(status_code=401, detail="That's not your SETSTRA key. Make a new one in SETSTRA's settings.")
    parsed = voice.parse(body.text)
    if parsed is None:
        raise HTTPException(status_code=422, detail=f"I didn't catch a set in \"{body.text}\". Try \"100 by 5\".")
    voice.add(body.text, parsed)
    return {"say": f"Got it: {voice.said(parsed)}. It goes into your workout when SETSTRA's open.", "parsed": parsed}


# -- 12.15: SirisGym gets smarter (app/gym/smarter.py) --

class BreakerRequest(BaseModel):
    decline: bool = False


class LiftGoal(BaseModel):
    exercise: str = Field(min_length=1, max_length=60)
    target: float = Field(gt=0, le=1000)
    by: IsoDay = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    reps: int | None = Field(default=None, ge=1, le=100)  # 12.68: as in My SETSTRA; none is an estimated 1RM


class MissedRequest(BaseModel):
    action: Literal["today", "shift", "skip"]


class SorenessRequest(BaseModel):
    levels: dict[str, Literal["none", "bit", "very"]]


class MoveRequest(BaseModel):
    date: IsoDay = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    to: IsoDay = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    day_index: int = Field(ge=0, le=13)


@router.get("/smart")
def smart_overview() -> dict[str, Any]:
    """Plateaus, weak spots, lift goals, the week with running, a missed workout and yesterday's soreness."""
    from app.goals import service as year_goals

    doc = store.load()
    year_goals.adopt_setstra(doc, tasks.today())  # 12.68: My SETSTRA's goals show here (saved below)
    out = smarter.overview(doc, tasks.today())
    store.save(doc)  # a finished plateau change gets its outcome
    return out


@router.post("/plateaus/{exercise_id}")
def plateau_breaker(exercise_id: str, body: BreakerRequest) -> dict[str, Any]:
    doc = store.load()
    try:
        p = smarter.start_breaker(doc, exercise_id, tasks.today(), body.decline)
    except KeyError:
        raise _missing("stalled lift") from None
    store.save(doc)
    return p


@router.put("/lift-goals")
def lift_goals(goals: list[LiftGoal]) -> dict[str, Any]:
    from app.goals import service as year_goals

    doc = store.load()
    year_goals.adopt_setstra(doc, tasks.today())
    names = set(service.exercises(doc)) | {g.get("exercise") for g in doc.lift_goals}
    if any(g.exercise not in names for g in goals):
        raise HTTPException(status_code=422, detail="An exercise in a goal isn't one SETSTRA knows.")
    liftgoals.put(doc, [g.model_dump(exclude_unset=True) for g in goals])
    store.save(doc)

    year_goals.sync_gym(tasks.today())  # 12.39.2: onto Your year too
    return {"goals": smarter.goal_view(doc, tasks.today())}


@router.post("/missed")
def missed_workout(body: MissedRequest) -> dict[str, Any]:
    doc = store.load()
    try:
        out = smarter.decide_missed(doc, tasks.today(), body.action)
    except KeyError:
        raise _missing("missed workout") from None
    store.save(doc)
    return out


@router.post("/soreness")
def soreness(body: SorenessRequest) -> dict[str, Any]:
    doc = store.load()
    try:
        smarter.rate_soreness(doc, tasks.today(), body.levels)
    except KeyError:
        raise _missing("workout to rate") from None
    store.save(doc)
    return {"prone": smarter.prone(doc)}


@router.post("/running/move")
def move_for_running(body: MoveRequest) -> dict[str, Any]:
    doc = store.load()
    smarter.move_day(doc, body.date, body.to, body.day_index)
    store.save(doc)
    return {"ok": True}
