"""SETSTRA, Brad's own edition (12.37): the gym app on the iPhone and Watch that took over from SirisGym's logging.

SirisGym is now called SETSTRA here too. The workouts are logged in Brad's own build of SETSTRA (the
`bradmairs/setstra-siris` repo, which tracks the App Store app), and SirisOS is its overview: history, progress,
records, and everything SirisAI and the rest of SirisOS read from the gym, exactly as before.

**Nothing is lost.** The gym store (gym.json) is the same file, with every SirisGym workout in it. SETSTRA brings them
all in once, from `GET /api/v1/gym/export.json` (workouts, routines, your exercises, gyms and settings), so the two hold
the same history, matched by each workout's id.

**The sync** (`POST /api/v1/gym/setstra/sync`): the app sends the workouts it finished or changed, and the exercises of
yours they use. Each workout is saved by its id, so sending one again replaces it instead of doubling it. A new or
changed workout goes to SirisAI the same way as one finished in SirisGym (waiting, then sent, and sent again until it
arrives). A workout deleted in SETSTRA is moved aside to `removed` (kept, never thrown away), and only a few at a time,
so a store that comes up empty on the phone can never empty this one.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from pydantic import BaseModel, Field

from app.gym import library, service, store

MAX_DELETES = 5  # a sync that wants to delete more than this is refused: it's far more likely a phone lost its store
REMOVED_KEPT = 500


class SetstraExercise(BaseModel):
    """One of your exercises, as SETSTRA has it. Its id is kept, so workouts and routines still point at it."""
    id: str = Field(min_length=1, max_length=60)
    name: str = Field(min_length=1, max_length=80)
    primary: str = Field(default="full body", max_length=20)
    secondary: list[str] = Field(default_factory=list, max_length=6)
    equipment: str = Field(default="other", max_length=20)
    kind: store.Kind = "weight"


class SetstraSync(BaseModel):
    app_version: str | None = Field(default=None, max_length=20)
    exercises: list[SetstraExercise] = Field(default_factory=list, max_length=1000)
    sessions: list[store.Session] = Field(default_factory=list, max_length=100)
    deleted: list[str] = Field(default_factory=list, max_length=100)


class Applied(BaseModel):
    created: list[str] = Field(default_factory=list)
    updated: list[str] = Field(default_factory=list)
    unchanged: list[str] = Field(default_factory=list)
    deleted: list[str] = Field(default_factory=list)
    exercises: int = 0
    notes: list[str] = Field(default_factory=list)  # workouts whose note is new or changed: read by the note rules and model


def _muscle(m: str) -> str | None:
    m = (m or "").strip().lower()
    return m if m in library.MUSCLES else None


def _exercise(e: SetstraExercise) -> store.CustomExercise:
    return store.CustomExercise(id=e.id, name=e.name.strip()[:80] or e.id, primary=_muscle(e.primary) or "full body",
                                secondary=[m for m in (_muscle(x) for x in e.secondary) if m][:6],
                                equipment=e.equipment if e.equipment in library.EQUIPMENT else "other", kind=e.kind)


def _same(a: store.Session, b: store.Session) -> bool:
    """What SETSTRA sends, compared: SirisOS's own marks (SirisAI's effort, waiting, review) aren't part of it."""
    skip = {"effort", "ai_pending", "review", "gym"}
    return a.model_dump(exclude=skip) == b.model_dump(exclude=skip)


def apply(doc: store.GymDoc, body: SetstraSync, now: datetime | None = None) -> Applied:
    """Apply a sync to the gym store (not saved: the route saves). Raises ValueError for a sync that's refused."""
    now = now or datetime.now()
    if len(body.deleted) > MAX_DELETES:
        raise ValueError(f"That's {len(body.deleted)} workouts to delete at once. SETSTRA deletes at most {MAX_DELETES} a time, "
                         "so nothing was changed. If you meant it, delete them on the web.")
    for s in body.sessions:
        if store.parse_when(s.started_at).replace(tzinfo=None) > now + timedelta(days=1):
            raise ValueError(f"The workout {s.id} starts in the future: check the phone's date.")
    out = Applied()

    # Your exercises first, so a workout's exercises are known by name. A built-in id is never made yours.
    mine = {e.id: i for i, e in enumerate(doc.exercises)}
    for e in body.exercises:
        if e.id in library.BUILTIN:
            continue
        new = _exercise(e)
        if e.id in mine:
            old = doc.exercises[mine[e.id]]
            if old.model_dump() != new.model_dump():
                doc.exercises[mine[e.id]] = new
                out.exercises += 1
        else:
            doc.exercises.append(new)
            mine[e.id] = len(doc.exercises) - 1
            out.exercises += 1
    known = service.exercises(doc)
    for s in body.sessions:
        for e in s.entries:  # one SETSTRA didn't send: kept as yours, to name later (as POST /sessions does)
            if e.exercise not in known:
                doc.exercises.append(store.CustomExercise(id=e.exercise, name=e.exercise.replace("-", " ").replace("_", " ").strip().title()[:80] or "Exercise",
                                                          primary="full body"))
                known = service.exercises(doc)
                out.exercises += 1

    by_id = {s.id: s for s in doc.sessions}
    for s in body.sessions:
        was = by_id.get(s.id)
        if was is not None and _same(was, s):
            out.unchanged.append(s.id)
            continue
        if not s.ended_at:
            s.ended_at = s.started_at
        s.gym = s.gym or (was.gym if was else None) or doc.settings.current_gym
        if was is not None:
            if s.feel is None:
                s.feel = was.feel
            if was.effort and not s.effort:
                s.effort = was.effort  # SirisAI's verdict stays with the workout
            s.review = was.review
        else:
            for e in s.entries:  # a new workout uses up the step its exercises were waiting for (as POST /sessions)
                doc.nudges.pop(e.exercise, None)
        if s.note and s.note.strip() and (was is None or (was.note or "") != s.note):
            out.notes.append(s.id)
        s.ai_pending = True  # until SirisAI has it
        by_id[s.id] = s
        (out.updated if was is not None else out.created).append(s.id)
    gone = set(body.deleted) - {s.id for s in body.sessions}
    removed = [s for s in by_id.values() if s.id in gone]
    out.deleted = sorted(s.id for s in removed)
    doc.sessions = sorted((s for s in by_id.values() if s.id not in gone), key=lambda s: store.parse_when(s.started_at).replace(tzinfo=None))
    doc.removed = (doc.removed + removed)[-REMOVED_KEPT:]

    doc.setstra = {
        "last_sync": now.isoformat(timespec="seconds"),
        "app_version": body.app_version or doc.setstra.get("app_version"),
        "last_received": len(out.created) + len(out.updated),
        "synced_total": int(doc.setstra.get("synced_total", 0)) + len(out.created) + len(out.updated),
    }
    return out


def status(doc: store.GymDoc) -> dict[str, Any]:
    """For the overview: when SETSTRA last sent its workouts, and from which version."""
    return {"last_sync": doc.setstra.get("last_sync"), "app_version": doc.setstra.get("app_version"), "removed": len(doc.removed)}
