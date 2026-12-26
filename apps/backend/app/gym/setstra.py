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

**Everything else, both ways (12.43).** The same sync carries what changed in SETSTRA beyond workouts: merges of your
exercises (applied here as a merge made here is, kept to undo, by SETSTRA's id so neither side does it twice), your
exercises (added, changed, or removed when nothing here uses them any more), routines, body measurements, niggles,
form cues, and assisted and per-side. SETSTRA brings SirisOS's changes to all of these in from
`GET /api/v1/gym/export.json`, compared three ways against what the two last agreed on, as workouts are. A workout
that arrives still using an exercise merged away here is moved onto the one it went into, so a merge on either side
never brings the old exercise back.

**And the rest (12.68).** Lift goals are one list (app/gym/liftgoals.py), and the sync also carries gyms, the settings
that change the training, exercise notes, plateau changes, soreness, missed workouts, moved days, and what you've said
isn't a duplicate or needs no fix. `setstra_sync` in the export says this SirisOS keeps them.

**And what was left (12.71).** A weight and body fat typed in (with the measurements), how the app looks and works
(`AppSettings`), and progress and exercise photos: the export lists them (`photos`, `images`), and the app sends and
fetches each through the photo routes.

**And the Body tab (12.77.0).** Left and right arms, thighs and calves (with the measurements), body goals
(`body_goals`, by the measurement's name), and centimetres or inches (`AppSettings.length`). Shoulders and forearms since NEXT_VERSION.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field

from app.gym import library, service, smarter, store
from app.services.inputs import IsoDay

ISO = r"^\d{4}-\d{2}-\d{2}$"

# 12.68: which of My SETSTRA's lists are kept here, in the export. 2: everything in 12.43, and lift goals, gyms, training
# settings, exercise notes, plateau changes, soreness, missed workouts, moved days, and "not the same" and "keep as it is".
# 3 (12.71): a typed weight and body fat, the app's own settings, and photos.
# 4 (12.77.0): left and right measurements, body goals, and what measurements are shown in.
# 5 (NEXT_VERSION): shoulders and forearms.
SYNC_LEVEL = 5
MAX_ROUTINE_DELETES = 3  # 12.43: routines deleted in SETSTRA at once; more is refused, as for workouts
MAX_DELETES = 5  # a sync that wants to delete more than this is refused: it's far more likely a phone lost its store
REMOVED_KEPT = 500
# What an app that knows a measurement can have always says, null when there's none.
SAID = ("weight", "body_fat", "left_arm", "right_arm", "left_thigh", "right_thigh", "left_calf", "right_calf",
        "shoulders", "forearm", "left_forearm", "right_forearm")


class SetstraExercise(BaseModel):
    """One of your exercises, as SETSTRA has it. Its id is kept, so workouts and routines still point at it."""
    id: str = Field(min_length=1, max_length=60)
    name: str = Field(min_length=1, max_length=80)
    primary: str = Field(default="full body", max_length=20)
    secondary: list[str] = Field(default_factory=list, max_length=6)
    equipment: str = Field(default="other", max_length=20)
    kind: store.Kind = "weight"


class SetstraMerge(BaseModel):
    """A merge made in SETSTRA (12.43): every set of `source` became `into`'s."""
    id: str = Field(min_length=1, max_length=40)
    source: str = Field(min_length=1, max_length=60)
    into: str = Field(min_length=1, max_length=60)


class SetstraSync(BaseModel):
    app_version: str | None = Field(default=None, max_length=20)
    exercises: list[SetstraExercise] = Field(default_factory=list, max_length=1000)
    sessions: list[store.Session] = Field(default_factory=list, max_length=100)
    deleted: list[str] = Field(default_factory=list, max_length=100)
    # 12.43: the rest of SETSTRA's changes. Routines, measurements and niggles come as they're kept here, each checked
    # on its own, so one that can't be read is skipped (and named in the answer) rather than refusing the sync.
    merges: list[SetstraMerge] = Field(default_factory=list, max_length=50)
    exercises_deleted: list[str] = Field(default_factory=list, max_length=50)
    routines: list[dict[str, Any]] = Field(default_factory=list, max_length=50)
    routines_deleted: list[str] = Field(default_factory=list, max_length=MAX_ROUTINE_DELETES + 10)
    measurements: list[dict[str, Any]] = Field(default_factory=list, max_length=500)
    measurements_deleted: list[str] = Field(default_factory=list, max_length=50)
    niggles: list[dict[str, Any]] = Field(default_factory=list, max_length=100)
    niggles_deleted: list[str] = Field(default_factory=list, max_length=50)
    cues: dict[str, str] = Field(default_factory=dict, max_length=1000)  # "" takes a cue away
    loading: dict[str, dict[str, bool | None]] = Field(default_factory=dict, max_length=1000)
    # 12.68: the rest, each item checked on its own in the same way. A null takes one away.
    gyms: list[dict[str, Any]] = Field(default_factory=list, max_length=20)
    gyms_deleted: list[str] = Field(default_factory=list, max_length=20)
    training: dict[str, Any] = Field(default_factory=dict, max_length=40)  # settings, by TRAINING's names
    exercise_notes: dict[str, str] = Field(default_factory=dict, max_length=1000)  # "" takes a note away
    plateaus: list[dict[str, Any]] = Field(default_factory=list, max_length=200)
    soreness: list[dict[str, Any]] = Field(default_factory=list, max_length=2000)
    missed: dict[str, str | None] = Field(default_factory=dict, max_length=400)
    day_moves: dict[str, int | None] = Field(default_factory=dict, max_length=400)
    not_duplicates: list[list[str]] = Field(default_factory=list, max_length=500)
    fixes_kept: list[str] = Field(default_factory=list, max_length=500)
    app: dict[str, Any] = Field(default_factory=dict, max_length=40)  # 12.71: by AppSettings' names
    body_goals: dict[str, dict[str, Any] | None] = Field(default_factory=dict, max_length=40)  # 12.77.0: a null takes one away


class Applied(BaseModel):
    created: list[str] = Field(default_factory=list)
    updated: list[str] = Field(default_factory=list)
    unchanged: list[str] = Field(default_factory=list)
    deleted: list[str] = Field(default_factory=list)
    exercises: int = 0
    # 12.43
    merged: list[str] = Field(default_factory=list)
    exercises_removed: list[str] = Field(default_factory=list)
    routines: int = 0
    routines_deleted: list[str] = Field(default_factory=list)
    measurements: int = 0
    niggles: int = 0
    cues: int = 0
    training: int = 0  # 12.68: gyms, training settings, notes, plateaus, soreness, missed and moved days
    skipped: list[str] = Field(default_factory=list)  # what couldn't be read, by id: the rest still went in
    notes: list[str] = Field(default_factory=list)  # workouts whose note is new or changed: read by the note rules and model
    efforts: list[str] = Field(default_factory=list)  # 12.61: workouts whose effort SETSTRA scored again, nothing else changed


def _muscle(m: str) -> str | None:
    m = (m or "").strip().lower()
    return m if m in library.MUSCLES else None


def _exercise(e: SetstraExercise) -> store.CustomExercise:
    return store.CustomExercise(id=e.id, name=e.name.strip()[:80] or e.id, primary=_muscle(e.primary) or "full body",
                                secondary=[m for m in (_muscle(x) for x in e.secondary) if m][:6],
                                equipment=e.equipment if e.equipment in library.EQUIPMENT else "other", kind=e.kind)


def scored_by_setstra(effort: dict[str, Any] | None) -> bool:
    """12.61: effort My SETSTRA worked out (`EffortScore` in SETSTRA, method "setstra-2"): heart rate, weight and how it
    felt, each against the exercise's own history. SirisOS keeps it, and SirisAI reports it, instead of its own."""
    return bool(effort) and all(str((v or {}).get("method") or "").startswith("setstra") for v in (effort or {}).values())


def _same(a: store.Session, b: store.Session) -> bool:
    """What SETSTRA sends, compared: SirisOS's own marks (SirisAI's effort, waiting, review) aren't part of it."""
    skip = {"effort", "ai_pending", "review", "gym"}
    return a.model_dump(exclude=skip) == b.model_dump(exclude=skip)


def merged_into(doc: store.GymDoc) -> dict[str, str]:
    """Each exercise merged away here, and the one it now lives on (following a merge of a merge)."""
    direct = {m.source.id: m.into for m in doc.merges}
    out: dict[str, str] = {}
    for src, first in direct.items():
        to, seen = first, {src}
        while to in direct and to not in seen:
            seen.add(to)
            to = direct[to]
        out[src] = to
    return out


def follow_merges(s: store.Session, moved: dict[str, str]) -> None:
    """A workout still using an exercise merged away here: its sets go onto the one it went into, as `tidy.merge` does
    (the first entry for the kept one takes them, or the first for the one going, renamed; the pair become one)."""
    for source in sorted({e.exercise for e in s.entries if e.exercise in moved}):
        into = moved[source]
        target = next((e for e in s.entries if e.exercise == into), None)
        kept: list[store.EntryLog] = []
        for e in s.entries:
            if e.exercise != source:
                kept.append(e)
                continue
            if target is None:
                e.exercise = into
                target = e
                kept.append(e)
            else:
                target.sets = target.sets + e.sets
                if e.note:
                    target.note = f"{target.note} {e.note}".strip()[:500]
        s.entries = kept


def _routine(raw: dict[str, Any], known: dict[str, Any]) -> store.Routine:
    r = store.Routine.model_validate(raw)
    for d in r.days:
        for p in d.exercises:
            if p.exercise not in known:
                raise ValueError(f"uses an exercise SirisOS doesn't know ({p.exercise})")
    return r


def _niggle(raw: dict[str, Any], was: store.Niggle | None, today: str) -> store.Niggle:
    """SETSTRA keeps whether a niggle has healed, not when: the day is kept from here, or today when it's new."""
    raw = dict(raw)
    healed = raw.pop("healed", None)
    if isinstance(healed, bool):
        raw["healed"] = ((was.healed if was and was.healed else today) if healed else None)
    elif healed is not None:
        raw["healed"] = healed
    return store.Niggle.model_validate(raw)


def _merges_and_removals(doc: store.GymDoc, body: SetstraSync, out: Applied) -> None:
    """12.43: SETSTRA's merges, then the exercises it took away (before its exercises and workouts are read)."""
    from app.gym import tidy

    done = set(doc.setstra.get("merges_applied") or []) | {m.id for m in doc.merges}
    for m in body.merges:
        if m.id in done:
            continue
        if any(e.id == m.source for e in doc.exercises) and m.into in service.exercises(doc):
            try:
                tidy.merge(doc, m.source, m.into, merge_id=m.id)
                out.merged.append(m.id)
            except ValueError:
                out.skipped.append(m.id)
        done.add(m.id)
    doc.setstra["merges_applied"] = sorted(done)[-300:]

    known = service.exercises(doc)
    used = {e.exercise for s in doc.sessions for e in s.entries} | {p.exercise for r in doc.routines for d in r.days for p in d.exercises}
    for ex in body.exercises_deleted:
        if ex in used or ex in library.BUILTIN:
            continue  # still used here (or a workout SETSTRA hasn't sent yet uses it): kept
        gone = [e for e in doc.exercises if e.id == ex]
        if gone:
            doc.exercises = [e for e in doc.exercises if e.id != ex]
            doc.setstra["exercises_removed"] = ([*(doc.setstra.get("exercises_removed") or []), *(g.model_dump() for g in gone)])[-100:]
            out.exercises_removed.append(ex)


def _everything_else(doc: store.GymDoc, body: SetstraSync, out: Applied) -> None:
    """12.43: SETSTRA's routines, measurements, niggles, cues and loading (after its exercises, so a routine can use
    one that's new)."""
    known = service.exercises(doc)
    moved = merged_into(doc)
    by_id = {r.id: i for i, r in enumerate(doc.routines)}
    for raw in body.routines:
        rid = str(raw.get("id") or "")[:40]
        try:
            for d in raw.get("days") or []:
                for p in d.get("exercises") or []:
                    p["exercise"] = moved.get(p.get("exercise"), p.get("exercise"))
            r = _routine(raw, known)
        except (ValueError, TypeError, AttributeError) as exc:
            out.skipped.append(f"routine {rid or '?'}: {str(exc).splitlines()[0][:120]}")
            continue
        if r.id in by_id:
            if doc.routines[by_id[r.id]].model_dump() == r.model_dump():
                continue
            doc.routines[by_id[r.id]] = r
        else:
            doc.routines.append(r)
            by_id[r.id] = len(doc.routines) - 1
        out.routines += 1
    if any(r.active for r in body_routines(body)):  # one routine on at a time: SETSTRA's choice stands
        on = next(r for r in reversed(body_routines(body)) if r.active)
        for r in doc.routines:
            r.active = r.id == on.id
    gone_routines = [r for r in body.routines_deleted if r in by_id]
    if len(gone_routines) > MAX_ROUTINE_DELETES:
        out.skipped.append(f"{len(gone_routines)} routines to delete at once: kept")
    else:
        removed = [r for r in doc.routines if r.id in gone_routines]
        doc.routines = [r for r in doc.routines if r.id not in gone_routines]
        doc.setstra["routines_removed"] = ([*(doc.setstra.get("routines_removed") or []), *(r.model_dump() for r in removed)])[-50:]
        out.routines_deleted = sorted(r.id for r in removed)

    mine = {m.id: i for i, m in enumerate(doc.measurements)}
    for raw in body.measurements:
        try:
            was = doc.measurements[mine[raw["id"]]] if raw.get("id") in mine else None
            # An app from before 12.71 (12.77.0, NEXT_VERSION) doesn't say these, so what's here stays (a null takes it away).
            m = store.Measurement.model_validate({**({k: getattr(was, k) for k in SAID} if was else {}), **raw})
        except ValueError:
            out.skipped.append(f"measurement {str(raw.get('id'))[:40]}")
            continue
        if m.id in mine:
            if doc.measurements[mine[m.id]].model_dump() == m.model_dump():
                continue
            doc.measurements[mine[m.id]] = m
        else:
            doc.measurements.append(m)
            mine[m.id] = len(doc.measurements) - 1
        out.measurements += 1
    doc.measurements = [m for m in doc.measurements if m.id not in set(body.measurements_deleted[:MAX_DELETES])]
    doc.measurements.sort(key=lambda m: m.date)
    for part, goal in body.body_goals.items():
        try:
            if part not in store.BODY_PARTS:
                raise ValueError(part)
            new = store.BodyGoal.model_validate(goal) if goal is not None else None
        except ValueError:
            out.skipped.append(f"bodygoal {part[:40]}")
            continue
        if doc.body_goals.get(part) != new:
            if new is None:
                doc.body_goals.pop(part, None)
            else:
                doc.body_goals[part] = new
            out.measurements += 1

    from app.tasks import service as tasks

    today = tasks.today().isoformat()  # SirisOS's own day, as everywhere else
    sore = {n.id: i for i, n in enumerate(doc.niggles)}
    for raw in body.niggles:
        nid = str(raw.get("id") or "")
        try:
            n = _niggle(raw, doc.niggles[sore[nid]] if nid in sore else None, today)
        except ValueError:
            out.skipped.append(f"niggle {nid[:40]}")
            continue
        if n.id in sore:
            if doc.niggles[sore[n.id]].model_dump() == n.model_dump():
                continue
            doc.niggles[sore[n.id]] = n
        else:
            doc.niggles.append(n)
            sore[n.id] = len(doc.niggles) - 1
        out.niggles += 1
    drop = set(body.niggles_deleted[:MAX_DELETES])
    doc.niggles = [n for n in doc.niggles if n.id not in drop]

    for ex, text in body.cues.items():
        ex = moved.get(ex, ex)[:60]
        text = (text or "").strip()[:300]
        if (doc.cues.get(ex) or "") != text:
            if text:
                doc.cues[ex] = text
            else:
                doc.cues.pop(ex, None)
            out.cues += 1
    for ex, flags in body.loading.items():
        ex = moved.get(ex, ex)[:60]
        now_flags = {k: v for k, v in flags.items() if k in ("assisted", "per_side") and isinstance(v, bool)}
        if doc.loading.get(ex, {}) != now_flags:
            if now_flags:
                doc.loading[ex] = now_flags
            else:
                doc.loading.pop(ex, None)
            out.cues += 1


# My SETSTRA's settings that change the training, not how the app looks.
TRAINING = ("increment", "rest_s", "rest_between_s", "warmups", "warmup_steps", "deload_until", "deload_snoozed_until",
            "weekly_goal", "current_gym")


class AppSettings(BaseModel):
    """12.71: how My SETSTRA looks and works on the iPhone. SirisOS keeps them, and some can be changed here. Its own
    weights stay in kilograms (SI only, 6.62)."""
    unit: Literal["kg", "lb"] = "kg"
    distance: Literal["km", "mi"] | None = None  # None goes by the weights
    length: Literal["cm", "in"] | None = None  # 12.77.0: body measurements; None goes by the weights
    today: list[Annotated[str, Field(min_length=1, max_length=40)]] = Field(default_factory=list, max_length=40)  # the cards on Today, in order
    pictures: dict[Annotated[str, Field(max_length=60)], Annotated[str, Field(max_length=120)]] = Field(default_factory=dict, max_length=1000)
    rest_mode: Literal["time", "heartTarget", "heartAuto"] = "time"
    rest_heart_target: int = Field(default=120, ge=40, le=220)
    warmup_sets: int | None = Field(default=None, ge=1, le=5)  # None works it out from the weight
    suggest_deloads: bool = True
    readiness_shapes: bool = True
    ask_reps_left: bool = True
    outside_recovery: bool = True
    free_step: float = Field(default=2.5, gt=0, le=20)
    free_switch: float = Field(default=0, ge=0, le=150)


def take_app(doc: store.GymDoc, changes: dict[str, Any]) -> list[str]:
    """Each setting checked on its own and kept; the names of those that couldn't be."""
    bad = []
    for name, value in changes.items():
        try:
            if name not in AppSettings.model_fields:
                raise ValueError(name)
            doc.app_settings[name] = getattr(AppSettings.model_validate({name: value}), name)
        except ValueError:
            bad.append(name[:40])
    return bad


class _Change(BaseModel):
    kind: Literal["reps", "set", "variation"]
    reps: str | None = Field(default=None, max_length=12, pattern=r"^\d{1,3}(-\d{1,3})?$")
    exercise: str | None = Field(default=None, max_length=60)
    text: str = Field(max_length=200)


class _Plateau(BaseModel):
    exercise: str = Field(min_length=1, max_length=60)
    change: _Change
    start: IsoDay = Field(pattern=ISO)
    until: IsoDay = Field(pattern=ISO)
    base: float = Field(ge=0, le=2000)
    status: Literal["trying", "declined", "done"]
    outcome: Literal["worked", "didn't"] | None = None
    result: float | None = Field(default=None, ge=0, le=2000)


class _Sore(BaseModel):
    date: IsoDay = Field(pattern=ISO)
    session: str = Field(max_length=60)
    muscle: str = Field(min_length=1, max_length=30)
    level: int = Field(ge=0, le=2)


def _is_day(v: str) -> bool:
    try:
        return len(v) == 10 and date.fromisoformat(v).isoformat() == v
    except ValueError:
        return False


def _upsert(kept: list[dict[str, Any]], new: list[dict[str, Any]], keys: tuple[str, ...]) -> tuple[list[dict[str, Any]], int]:
    """`kept` with each of `new` in place of the one with the same `keys`, or added."""
    at = {tuple(x.get(k) for k in keys): i for i, x in enumerate(kept)}
    out, n = list(kept), 0
    for x in new:
        key = tuple(x.get(k) for k in keys)
        if key in at:
            if out[at[key]] == x:
                continue
            out[at[key]] = x
        else:
            at[key] = len(out)
            out.append(x)
        n += 1
    return out, n


def _settings_with(doc: store.GymDoc, changes: dict[str, Any]) -> store.Settings:
    """The settings with `changes`, checked. The bar and plates follow the current gym's."""
    return store.Settings.model_validate({**doc.settings.model_dump(), **changes})


def _training(doc: store.GymDoc, body: SetstraSync, out: Applied) -> None:
    """12.68: what else My SETSTRA keeps that SirisOS has a place for."""
    moved = merged_into(doc)

    def take(changes: dict[str, Any], what: str) -> None:
        try:
            new = _settings_with(doc, changes)
        except ValueError:
            out.skipped.append(what)
            return
        if new.model_dump() != doc.settings.model_dump():
            doc.settings = new
            out.training += 1

    for raw in body.gyms:
        gid = str(raw.get("id") or "")[:40]
        gyms = [g.model_dump() for g in doc.settings.gyms]
        i = next((i for i, g in enumerate(gyms) if g["id"] == gid), None)
        gyms = [*gyms, raw] if i is None else [*gyms[:i], {**gyms[i], **raw}, *gyms[i + 1:]]
        take({"gyms": gyms}, f"gym {gid or '?'}")
    left = [g.model_dump() for g in doc.settings.gyms if g.id not in set(body.gyms_deleted)]
    if left and len(left) < len(doc.settings.gyms):  # there's always one
        take({"gyms": left}, "gyms_deleted ?")
    for name, value in body.training.items():
        if name not in TRAINING:
            continue
        if name == "current_gym" and value not in {g.id for g in doc.settings.gyms}:
            out.skipped.append("training current_gym")
            continue
        if name in ("deload_until", "deload_snoozed_until") and value is not None and not _is_day(str(value)):
            out.skipped.append(f"training {name}")
            continue
        take({name: value}, f"training {name}")

    for ex, text in body.exercise_notes.items():
        ex, text = moved.get(ex, ex)[:60], (text or "").strip()[:1000]
        if (doc.exercise_notes.get(ex) or "") != text:
            if text:
                doc.exercise_notes[ex] = text
            else:
                doc.exercise_notes.pop(ex, None)
            out.training += 1

    def read(kind: type[BaseModel], items: list[dict[str, Any]], what: str, name: Callable[[dict[str, Any]], str]) -> list[dict[str, Any]]:
        good = []
        for raw in items:
            try:
                good.append(kind.model_validate(raw).model_dump(exclude_none=True))
            except ValueError:
                out.skipped.append(f"{what} {name(raw)}"[:120])
        return good

    tried = read(_Plateau, body.plateaus, "plateau", lambda r: f"{r.get('exercise')}|{r.get('start')}")
    for p in tried:
        p["exercise"] = moved.get(p["exercise"], p["exercise"])
    doc.plateaus, n = _upsert(doc.plateaus, tried, ("exercise", "start"))
    doc.plateaus = sorted(doc.plateaus, key=lambda p: str(p.get("start") or ""))[-200:]
    smarter.drop_extra(doc)  # 12.72.3: however many the phone holds, only a few are being tried
    sore = read(_Sore, body.soreness, "sore", lambda r: f"{r.get('date')}|{r.get('session')}|{r.get('muscle')}")
    doc.soreness, m = _upsert(doc.soreness, sore, ("date", "session", "muscle"))
    doc.soreness = sorted(doc.soreness, key=lambda r: str(r.get("date") or ""))[-2000:]
    out.training += n + m

    for day, choice in body.missed.items():
        if not _is_day(day) or choice not in (None, "today", "shift", "skip"):
            out.skipped.append(f"missed {day[:20]}")
        elif doc.missed.get(day) != choice:
            if choice is None:
                doc.missed.pop(day, None)
            else:
                doc.missed[day] = choice
            out.training += 1
    for day, to in body.day_moves.items():
        if not _is_day(day) or (to is not None and not -1 <= to <= 13):
            out.skipped.append(f"move {day[:20]}")
        elif doc.day_moves.get(day) != to:
            if to is None:
                doc.day_moves.pop(day, None)
            else:
                doc.day_moves[day] = to
            out.training += 1

    pairs = {tuple(sorted(p)) for p in doc.not_duplicates}
    for pair in body.not_duplicates:  # only ever added to, on both sides
        if len(pair) == 2 and tuple(sorted(pair)) not in pairs and len(doc.not_duplicates) < 500:
            doc.not_duplicates.append([x[:60] for x in pair])
            pairs.add(tuple(sorted(pair)))
            out.training += 1
    fixes = [x[:60] for x in body.fixes_kept if x[:60] not in doc.settings.fixes_kept]
    if fixes:
        take({"fixes_kept": [*doc.settings.fixes_kept, *dict.fromkeys(fixes)][:500]}, "fixes_kept ?")


def _app(doc: store.GymDoc, body: SetstraSync, out: Applied) -> None:
    before = dict(doc.app_settings)
    out.skipped += [f"app {name}" for name in take_app(doc, body.app)]
    out.training += sum(before.get(k, ...) != v for k, v in doc.app_settings.items())


def body_routines(body: SetstraSync) -> list[store.Routine]:
    """The routines in a sync that can be read (for which one's on)."""
    out = []
    for raw in body.routines:
        try:
            out.append(store.Routine.model_validate(raw))
        except ValueError:
            pass
    return out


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
    if len(body.routines_deleted) > MAX_ROUTINE_DELETES + 10:
        raise ValueError("Too many routines to delete at once.")
    _merges_and_removals(doc, body, out)
    moved = merged_into(doc)

    # Your exercises first, so a workout's exercises are known by name. A built-in id is never made yours.
    mine = {e.id: i for i, e in enumerate(doc.exercises)}
    for e in body.exercises:
        if e.id in library.BUILTIN or e.id in moved:  # 12.43: one merged away here stays merged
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
    _everything_else(doc, body, out)
    _training(doc, body, out)
    _app(doc, body, out)
    known = service.exercises(doc)
    for s in body.sessions:
        follow_merges(s, moved)  # 12.43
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
            if scored_by_setstra(s.effort) and s.effort != was.effort:  # 12.61: only its effort, scored again on the phone
                was.effort = s.effort
                was.ai_pending = True  # SirisAI hears the new score too
                out.efforts.append(s.id)
            else:
                out.unchanged.append(s.id)
            continue
        if not s.ended_at:
            s.ended_at = s.started_at
        s.gym = s.gym or (was.gym if was else None) or doc.settings.current_gym
        if was is not None:
            if s.feel is None:
                s.feel = was.feel
            if s.rating is None:  # 12.68
                s.rating = was.rating
            if was.effort and not scored_by_setstra(s.effort):
                s.effort = was.effort  # SirisAI's verdict stays with the workout, unless SETSTRA scored it (12.61)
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
        **doc.setstra,  # 12.43: what else it keeps (merges applied, exercises and routines taken away)
        "last_sync": now.isoformat(timespec="seconds"),
        "app_version": body.app_version or doc.setstra.get("app_version"),
        "last_received": len(out.created) + len(out.updated),
        "synced_total": int(doc.setstra.get("synced_total", 0)) + len(out.created) + len(out.updated),
    }
    return out


class RecoveryMuscle(BaseModel):
    muscle: str = Field(min_length=1, max_length=30)
    last: str | None = Field(default=None, max_length=40)
    needs_h: float | None = Field(default=None, gt=0, le=24 * 30)
    # 12.90.0: how recovered it was straight after (My SETSTRA 0.98). An older app doesn't say, and it's 0.
    start: float | None = Field(default=None, ge=0, le=100)
    via: Literal["main", "helper"] | None = None
    outside: str | None = Field(default=None, max_length=120)


class SetstraRecovery(BaseModel):
    """12.51: how recovered each muscle is, as My SETSTRA works it out (app/gym/coach.py: from_setstra)."""
    at: str = Field(min_length=10, max_length=40)
    app_version: str | None = Field(default=None, max_length=20)
    muscles: list[RecoveryMuscle] = Field(default_factory=list, max_length=20)


def keep_recovery(doc: store.GymDoc, body: SetstraRecovery) -> None:
    """Keep My SETSTRA's latest report in place of the last one."""
    doc.setstra["recovery"] = {"at": body.at, "app_version": body.app_version,
                               "muscles": [m.model_dump(exclude_none=True) for m in body.muscles if m.muscle in coach_muscles()]}


def coach_muscles() -> set[str]:
    from app.gym.coach import RECOVERY_HOURS

    return set(RECOVERY_HOURS)


def status(doc: store.GymDoc) -> dict[str, Any]:
    """For the overview: when SETSTRA last sent its workouts, and from which version."""
    return {"last_sync": doc.setstra.get("last_sync"), "app_version": doc.setstra.get("app_version"), "removed": len(doc.removed)}
