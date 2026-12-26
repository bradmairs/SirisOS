"""Gym data (6.5): your own exercises, routines, finished sessions and settings,
in one JSON file (SIRISOS_GYM_PATH, gym.json in the data folder).

A session in progress lives on the phone (gyms are often out of signal) and
is sent when it's finished; sending the same one again replaces it, so a
retry from the offline outbox never doubles it.
"""

from __future__ import annotations

import copy
import os
import re
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field, PrivateAttr, field_validator, model_validator

from app.services import json_store, row_store

Kind = Literal["weight", "bodyweight", "time", "cardio"]


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class CustomExercise(BaseModel):
    id: str = Field(default_factory=lambda: "my-" + new_id(), max_length=60)
    name: str = Field(min_length=1, max_length=80)
    primary: str = Field(max_length=20)
    secondary: list[str] = Field(default_factory=list, max_length=6)
    equipment: str = Field(default="other", max_length=20)
    kind: Kind = "weight"
    custom: bool = True


class SetLog(BaseModel):
    reps: int | None = Field(default=None, ge=0, le=1000)
    weight: float | None = Field(default=None, ge=0, le=2000)
    seconds: int | None = Field(default=None, ge=0, le=86400)
    km: float | None = Field(default=None, ge=0, le=1000)
    done: bool = True
    # 8.8: "amrap" (as many reps as possible) and "restpause" (a set taken past failure with short breaks).
    type: Literal["normal", "warmup", "drop", "failure", "amrap", "restpause"] = "normal"
    rpe: float | None = Field(default=None, ge=1, le=10)
    rir: int | None = Field(default=None, ge=0, le=5)  # 12.15: reps left in the tank, from "How many more could you have done?"
    at: str | None = Field(default=None, max_length=40)  # when it was ticked done (6.96), to line it up with the Watch's heart rate


class EntryLog(BaseModel):
    exercise: str = Field(max_length=60)
    sets: list[SetLog] = Field(default_factory=list, max_length=2000)
    note: str = Field(default="", max_length=500)
    group: str | None = Field(default=None, max_length=2)  # superset letter (6.7): rest comes after the group


def parse_when(value: str) -> datetime:
    """A session time as saved: ISO 8601, with "Z" for UTC from the phone."""
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


class Session(BaseModel):
    id: str = Field(default_factory=new_id, max_length=40)
    title: str = Field(default="Workout", max_length=80)
    started_at: str = Field(max_length=40)
    ended_at: str | None = Field(default=None, max_length=40)
    routine_id: str | None = Field(default=None, max_length=40)
    day: int | None = Field(default=None, ge=0, le=13)
    entries: list[EntryLog] = Field(default_factory=list, max_length=500)
    note: str = Field(default="", max_length=2000)
    bodyweight: float | None = Field(default=None, ge=0, le=500)
    gym: str | None = Field(default=None, max_length=40)  # which gym profile (6.7)
    deload: bool = False  # a lighter session on purpose (6.8): no records, not a stall
    # An imported day too big to be one workout (7.0): "" until you've looked, "real" counts it, "wrong" keeps it out for good.
    review: Literal["", "real", "wrong"] = ""
    # The Watch's verdict per exercise id (7.1), kept from SirisAI's analysis: effort 0-10, peak and average heart
    # rate, recovery between sets and how long heart rate took to settle. Read by what to lift and the rest timer.
    # 12.15.1: effort_basis is a word ("personal" or "expected": whether effort is against your own usual top or an
    # estimate), so the values are numbers or short text. A number-only type made every load of gym.json fail.
    effort: dict[str, dict[str, float | str | None]] = Field(default_factory=dict)
    # Saved while SirisAI couldn't be reached (8.6): sent again, and analysed, once it answers.
    ai_pending: bool = False
    feel: int | None = Field(default=None, ge=1, le=5)  # how it felt, 1 (awful) to 5 (great), tapped after finishing (8.7)
    rating: int | None = Field(default=None, ge=1, le=10)  # 12.68: "How hard was it?" in My SETSTRA, 1 (easy) to 10 (all out)
    _held: bool | None = PrivateAttr(default=None)

    @field_validator("started_at")
    @classmethod
    def _started(cls, v: str) -> str:
        # 8.7: a start that isn't a time used to be saved, and then every gym page failed to load.
        try:
            parse_when(v)
        except ValueError as exc:
            raise ValueError("started_at must be a date and time, like 2026-11-11T07:00:00+11:00") from exc
        return v

    @model_validator(mode="after")
    def _ended(self) -> "Session":
        # An end that isn't a time, or is before the start, is dropped rather than giving a negative length.
        if self.ended_at:
            try:
                start, end = parse_when(self.started_at), parse_when(self.ended_at)
                if (end.tzinfo is None) != (start.tzinfo is None) or end < start:
                    self.ended_at = None
            except (ValueError, TypeError):
                self.ended_at = None
        return self


Progression = Literal["double", "linear", "percent"]


class PlanExercise(BaseModel):
    exercise: str = Field(max_length=60)
    sets: int = Field(default=3, ge=1, le=20)
    reps: str = Field(default="8-12", max_length=12, pattern=r"^\d{1,3}(-\d{1,3})?$")
    rest_s: int = Field(default=90, ge=0, le=900)
    note: str = Field(default="", max_length=200)
    group: str | None = Field(default=None, max_length=2)  # superset or circuit letter (6.7)
    # 6.7: double = reach the top of the range, then add; linear = add every
    # session you hit the reps (two misses: back off 10%); percent = a share of
    # your training max (90% of your best recent estimated 1RM), one per set.
    progression: Progression = "double"
    percents: list[float] = Field(default_factory=list, max_length=20)


class RoutineDay(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    exercises: list[PlanExercise] = Field(default_factory=list, max_length=20)
    # Days of the week this is done on (6.94): 0 = Monday ... 6 = Sunday. Empty: in turn, after the last one done.
    weekdays: list[int] = Field(default_factory=list, max_length=7)

    @field_validator("weekdays")
    @classmethod
    def _weekdays(cls, v: list[int]) -> list[int]:
        return sorted({d for d in v if 0 <= d <= 6})


class Routine(BaseModel):
    id: str = Field(default_factory=new_id, max_length=40)
    name: str = Field(min_length=1, max_length=80)
    days: list[RoutineDay] = Field(default_factory=list, max_length=14)
    note: str = Field(default="", max_length=500)
    active: bool = False
    # 8.8: a lighter week built in every `deload_every` weeks (counted from block_started), instead of being nagged for one.
    deload_every: int | None = Field(default=None, ge=3, le=12)
    # 8.8: a block of `block_weeks`, after which SirisGym proposes the next one (what to keep, swap or change).
    block_weeks: int = Field(default=6, ge=3, le=16)
    block_started: str | None = Field(default=None, max_length=10)

    @field_validator("block_started")
    @classmethod
    def _real_start(cls, v: str | None) -> str | None:
        """12.63: a start that isn't a date counts as not started (SirisGym starts the block again), not an error."""
        try:
            return date.fromisoformat(v).isoformat() if v else None
        except ValueError:
            return None


PLATES = [25, 20, 15, 10, 5, 2.5, 1.25]


class GymProfile(BaseModel):
    """A gym and what it has (6.7): the bar, the plates (pairs), the dumbbells
    on the rack (empty: any weight), and the machine stack step."""
    id: str = Field(default_factory=new_id, max_length=40)
    name: str = Field(default="Home", min_length=1, max_length=40)
    bar: float = Field(default=20, ge=0, le=60)
    plates: list[float] = Field(default_factory=lambda: list(PLATES), max_length=16)
    dumbbells: list[float] = Field(default_factory=list, max_length=80)
    stack_step: float | None = Field(default=None, gt=0, le=20)
    # 8.8: swaps this gym always needs (exercise id -> the one it has), remembered from a swap mid-workout.
    swaps: dict[str, str] = Field(default_factory=dict)
    equipment: list[str] | None = Field(default=None, max_length=30)  # 12.68: what it has, from My SETSTRA; none: everything


class WarmupStep(BaseModel):
    percent: float = Field(ge=0, le=1)
    reps: int = Field(ge=1, le=20)


class Settings(BaseModel):
    """`bar` and `plates` are the current gym's (kept for everything that reads them)."""
    unit: Literal["kg"] = "kg"  # SI only (6.62): a gym.json kept in lb is converted on load
    bar: float = Field(default=20, ge=0, le=60)
    plates: list[float] = Field(default_factory=lambda: list(PLATES), max_length=16)
    increment: float = Field(default=2.5, gt=0, le=20)
    rest_s: int = Field(default=90, ge=0, le=900)
    rest_between_s: int = Field(default=120, ge=0, le=900)  # after an exercise's last set, before the next exercise (8.6)
    gyms: list[GymProfile] = Field(default_factory=list, max_length=10)
    current_gym: str | None = Field(default=None, max_length=40)
    warmups: bool = True
    warmup_steps: list[WarmupStep] = Field(default_factory=lambda: [WarmupStep(percent=0.4, reps=5), WarmupStep(percent=0.6, reps=3),
                                                                     WarmupStep(percent=0.8, reps=2)], max_length=8)
    muscle_targets: dict[str, list[float]] = Field(default_factory=dict)  # muscle -> [low, high] sets a week (6.8)
    deload_until: str | None = Field(default=None, max_length=10)  # a deload week runs to this day (6.8)
    # iPhone Shortcuts to run when a workout starts and finishes (6.92), e.g. one that starts the Watch workout.
    shortcut_start: str = Field(default="", max_length=80)
    shortcut_finish: str = Field(default="", max_length=80)
    shortcut_rest: str = Field(default="", max_length=80)  # gets the rest in seconds, e.g. to start a Clock timer: a Live Activity (8.6)
    # Protein (6.93): grams per kg of bodyweight, on rest days and training days.
    learn_rest: bool = True  # rest timer set from how long your heart rate takes to settle (7.1)
    deload_snoozed_until: str | None = Field(default=None, max_length=10)  # "Not now" on the deload card (8.7)
    weekly_goal: int | None = Field(default=None, ge=1, le=7)  # 12.68: workouts a week aimed for, set in My SETSTRA
    keep_awake: bool = True  # 8.8: keep the phone's screen on while a workout is open
    # 11.14: RPE, set types and "how it felt" on the workout screen; off, they're behind More (effort comes from the Watch)
    show_extras: bool = False
    bodyweight_kg: float | None = Field(default=None, gt=0, le=400)  # 8.8: the latest from Apple Health, for bodyweight volume
    voice_key_hash: str = Field(default="", max_length=64)  # 8.8: Siri's key for logging sets (sha256; the key itself is shown once)
    links_kept: list[str] = Field(default_factory=list, max_length=200)  # routine exercises you said aren't the same as an old one (8.7)
    fixes_kept: list[str] = Field(default_factory=list, max_length=500)  # your exercises whose suggested tidy-up you turned down (8.7)
    protein_rest: float = Field(default=1.6, ge=0.5, le=3.5)
    protein_training: float = Field(default=2.0, ge=0.5, le=3.5)

    @model_validator(mode="after")
    def _current(self) -> "Settings":
        if not self.gyms:  # before 6.7: one gym, from the bar and plates
            self.gyms = [GymProfile(id="home", name="Home", bar=self.bar, plates=list(self.plates))]
        gym = next((g for g in self.gyms if g.id == self.current_gym), None) or self.gyms[0]
        self.current_gym, self.bar, self.plates = gym.id, gym.bar, list(gym.plates)
        return self

    def gym(self, gym_id: str | None = None) -> GymProfile:
        return next((g for g in self.gyms if g.id == (gym_id or self.current_gym)), self.gyms[0])


class Measurement(BaseModel):
    """Body measurements in cm (6.9), and a weight (kg) and body fat (%) typed in (12.71); any can be left out."""
    id: str = Field(default_factory=new_id, max_length=40)
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    weight: float | None = Field(default=None, gt=0, le=400)
    body_fat: float | None = Field(default=None, gt=0, le=75)
    waist: float | None = Field(default=None, gt=0, le=300)
    chest: float | None = Field(default=None, gt=0, le=300)
    hips: float | None = Field(default=None, gt=0, le=300)
    neck: float | None = Field(default=None, gt=0, le=100)
    arm: float | None = Field(default=None, gt=0, le=100)
    thigh: float | None = Field(default=None, gt=0, le=150)
    calf: float | None = Field(default=None, gt=0, le=100)
    # 12.77.0: each side on its own, from My SETSTRA. One logged without a side is kept as it was, and shown in both (`by_side`).
    left_arm: float | None = Field(default=None, gt=0, le=100)
    right_arm: float | None = Field(default=None, gt=0, le=100)
    left_thigh: float | None = Field(default=None, gt=0, le=150)
    right_thigh: float | None = Field(default=None, gt=0, le=150)
    left_calf: float | None = Field(default=None, gt=0, le=100)
    right_calf: float | None = Field(default=None, gt=0, le=100)
    # 12.93.0: from My SETSTRA too. A file can have one figure for both forearms.
    shoulders: float | None = Field(default=None, gt=0, le=300)
    forearm: float | None = Field(default=None, gt=0, le=100)
    left_forearm: float | None = Field(default=None, gt=0, le=100)
    right_forearm: float | None = Field(default=None, gt=0, le=100)
    note: str = Field(default="", max_length=200)

    def by_side(self) -> "Measurement":
        """As it's shown (NEXT_VERSION): one figure for both arms, forearms, thighs or calves is the left's and the right's,
        wherever that side wasn't measured itself. With both sides measured too, it stays. What's kept doesn't change."""
        change: dict[str, float | None] = {}
        for part in ("arm", "forearm", "thigh", "calf"):
            empty = [side for side in (f"left_{part}", f"right_{part}") if getattr(self, side) is None]
            if (value := getattr(self, part)) is not None and empty:
                change |= {part: None, **dict.fromkeys(empty, value)}
        return self.model_copy(update=change) if change else self


# What a measurement can hold (12.77.0), in the order it's shown, with its unit.
BODY_PARTS = {"weight": "kg", "body_fat": "%", "neck": "cm", "shoulders": "cm", "chest": "cm", "waist": "cm", "hips": "cm", "arm": "cm",
              "left_arm": "cm", "right_arm": "cm", "forearm": "cm", "left_forearm": "cm", "right_forearm": "cm",
              "thigh": "cm", "left_thigh": "cm", "right_thigh": "cm", "calf": "cm", "left_calf": "cm", "right_calf": "cm"}


class BodyGoal(BaseModel):
    """A weight (kg), body fat (%) or measurement (cm) to get to (12.77.0), and the day it was set. Set in My SETSTRA."""
    target: float = Field(gt=0, le=400)
    set: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")


class Photo(BaseModel):
    """A progress photo (6.9): kept as a file next to gym.json, never sent anywhere."""
    id: str = Field(default_factory=new_id, max_length=40)
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    pose: Literal["front", "side", "back", "other"] = "front"
    note: str = Field(default="", max_length=200)
    file: str = Field(max_length=80)


AREAS = ["shoulder", "elbow", "wrist", "lower back", "knee"]


class Niggle(BaseModel):
    """A sore spot (7.1): exercises that load it are swapped out of plans until it's healed."""
    id: str = Field(default_factory=new_id, max_length=40)
    area: Literal["shoulder", "elbow", "wrist", "lower back", "knee"]
    note: str = Field(default="", max_length=200)
    started: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    healed: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")


class Video(BaseModel):
    """A form-check video (7.1), kept with the set it was filmed on."""
    id: str = Field(default_factory=new_id, max_length=40)
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    exercise: str = Field(max_length=60)
    session: str | None = Field(default=None, max_length=40)
    set: int | None = Field(default=None, ge=1, le=100)
    weight: float | None = Field(default=None, ge=0, le=2000)
    reps: int | None = Field(default=None, ge=0, le=1000)
    note: str = Field(default="", max_length=200)
    file: str = Field(max_length=80)
    type: str = Field(default="video/mp4", max_length=40)


class MergeRecord(BaseModel):
    """A merge, kept so it can be undone (8.6): the exercise that went, and each touched workout's entries for the two as they were."""
    id: str = Field(default_factory=new_id, max_length=40)
    at: str = Field(max_length=40)
    source: CustomExercise
    into: str = Field(max_length=60)
    into_name: str = Field(default="", max_length=80)
    # session id -> [(position in the workout, the entry as it was)] for the two exercises
    before: dict[str, list[tuple[int, EntryLog]]] = Field(default_factory=dict)
    routines: list[tuple[str, int, int]] = Field(default_factory=list)  # (routine id, day, position) that pointed at the source
    sets_moved: int = 0


class GymDoc(BaseModel):
    exercises: list[CustomExercise] = Field(default_factory=list)
    routines: list[Routine] = Field(default_factory=list)
    sessions: list[Session] = Field(default_factory=list)
    settings: Settings = Field(default_factory=Settings)
    measurements: list[Measurement] = Field(default_factory=list)
    body_goals: dict[str, BodyGoal] = Field(default_factory=dict)  # 12.77.0: by BODY_PARTS' names
    photos: list[Photo] = Field(default_factory=list)
    niggles: list[Niggle] = Field(default_factory=list)
    videos: list[Video] = Field(default_factory=list)
    merges: list[MergeRecord] = Field(default_factory=list, max_length=200)  # undoable merges (8.6), newest last
    not_duplicates: list[list[str]] = Field(default_factory=list, max_length=500)  # pairs you've said aren't the same (8.6)
    cleaned_empty: bool = True  # the one-time tidy of exercises with no data (6.95); False only in files from before it
    import_times_local: bool = True  # imported start times moved from UTC to local (6.96); False only in files from before it
    import_titles: bool = True  # "Imported workout" renamed from what was trained (7.0); False only in files from before it
    muscles_filled: bool = True  # your exercises' helper muscles filled in from their names (9.44); False only in files from before it
    # 9.6: assisted (the weight is help: less is harder) and per-side (one arm or leg at a time: volume counts both)
    # per exercise, when you've set them; otherwise worked out from the name (app/gym/service.py: loading()).
    loading: dict[str, dict[str, bool]] = Field(default_factory=dict)
    # 9.7: each exercise's picture when you've chosen one: a library id, "none", or "photo:<file>" (app/gym/images.py).
    images: dict[str, str] = Field(default_factory=dict)
    exercise_notes: dict[str, str] = Field(default_factory=dict)  # 12.68: your note kept with an exercise, from My SETSTRA
    cues: dict[str, str] = Field(default_factory=dict)  # 8.8: your form cues per exercise (built-ins have defaults)
    # 11.14: what session notes asked for (app/gym/notes.py), and a step up or down an exercise takes once, next time.
    note_actions: list[dict[str, Any]] = Field(default_factory=list, max_length=200)
    nudges: dict[str, float] = Field(default_factory=dict)
    # Sessions whose start wasn't a time (8.7), kept as they were rather than breaking every page or being deleted.
    quarantined: list[dict[str, Any]] = Field(default_factory=list, max_length=200)
    # 12.15 (app/gym/smarter.py): plateau changes tried, lift goals, next-day soreness, missed-day decisions, and
    # days moved ("move the week back a day": date -> routine day index).
    plateaus: list[dict[str, Any]] = Field(default_factory=list, max_length=200)
    # 12.68: one list with My SETSTRA (app/gym/liftgoals.py), so as many as it can send. `reps` as there: none is an estimated 1RM.
    lift_goals: list[dict[str, Any]] = Field(default_factory=list, max_length=100)
    soreness: list[dict[str, Any]] = Field(default_factory=list, max_length=2000)
    missed: dict[str, str] = Field(default_factory=dict)
    day_moves: dict[str, int] = Field(default_factory=dict)
    # 12.37: SETSTRA (app/gym/setstra.py). Workouts deleted in SETSTRA are moved here, never thrown away; and when it last synced.
    removed: list[Session] = Field(default_factory=list, max_length=500)
    setstra: dict[str, Any] = Field(default_factory=dict)
    # 12.71: how My SETSTRA looks and works on the iPhone (app/gym/setstra.py: AppSettings), the same in both.
    app_settings: dict[str, Any] = Field(default_factory=dict)
    # 12.71: the files of photos deleted or replaced here, newest last. My SETSTRA deletes its copy only when it's named
    # here: one that's just missing (an older backup put back, say) is sent again instead.
    photos_removed: list[str] = Field(default_factory=list, max_length=1000)


HELD_SETS = 60
HELD_VOLUME = 40_000


def held(s: Session) -> bool:
    """An imported day that can't be one workout (7.0): more than 60 working sets
    or 40 tonnes, usually an export that put months of logs on one date. It stays
    in the file and in History, but counts for nothing until you say it's real."""
    if s._held is None:
        if s.review:
            s._held = s.review == "wrong"
        elif not s.id.startswith("import-"):
            s._held = False
        else:
            sets = [x for e in s.entries for x in e.sets if x.done and x.type != "warmup"]
            s._held = len(sets) > HELD_SETS or sum((x.weight or 0) * (x.reps or 0) for x in sets) > HELD_VOLUME
    return s._held


def counted(doc: "GymDoc") -> list[Session]:
    """The workouts stats, records and the coach go by."""
    return [s for s in doc.sessions if not held(s)]


def _path():
    return json_store.data_path("SIRISOS_GYM_PATH", "gym.json")


def photo_dir():
    d = _path().parent / "gym-photos"
    d.mkdir(parents=True, exist_ok=True)
    return d


REMOVED_DAYS = 30


def removed_photo_dir():
    d = _path().parent / "gym-photos-removed"
    d.mkdir(parents=True, exist_ok=True)
    return d


def set_photo_aside(doc: "GymDoc", name: str) -> None:
    """12.71: a photo deleted here or in My SETSTRA is kept for 30 days, so a delete that came across from the other
    one, or one undone on Server > Changes, never loses it."""
    path = photo_dir() / name
    if path.is_file():
        aside = removed_photo_dir() / name
        path.replace(aside)
        os.utime(aside)
    doc.photos_removed = [*(n for n in doc.photos_removed if n != name), name][-1000:]
    old = time.time() - REMOVED_DAYS * 86_400
    for p in removed_photo_dir().iterdir():
        if p.is_file() and p.stat().st_mtime < old:
            p.unlink(missing_ok=True)


def photo_file(name: str):
    """A photo still on a list: its file, brought back if its delete was undone."""
    path = photo_dir() / name
    aside = removed_photo_dir() / name
    if not path.is_file() and aside.is_file():
        aside.replace(path)
    return path


LB = 0.45359237
IMPORTED = "Imported workout"


def to_si(raw: dict) -> dict:
    """A gym kept in pounds (6.5-6.61 allowed it) becomes kilograms: every
    logged weight, the bar, the plates and the increment."""
    settings = raw.get("settings") or {}
    if settings.get("unit") != "lb":
        return raw
    kg = lambda v: round(v * LB, 2) if isinstance(v, (int, float)) else v  # noqa: E731
    settings.update(unit="kg", bar=kg(settings.get("bar", 45)), increment=kg(settings.get("increment", 5)),
                    plates=[kg(p) for p in settings.get("plates") or []])
    for s in raw.get("sessions") or []:
        for e in s.get("entries") or []:
            for x in e.get("sets") or []:
                x["weight"] = kg(x.get("weight"))
        s["bodyweight"] = kg(s.get("bodyweight"))
    return raw


def _has_data(x: "SetLog") -> bool:
    return bool(x.weight or x.reps or x.seconds or x.km)


def clean_empty(doc: "GymDoc") -> dict[str, Any]:
    """Exercises with nothing logged (6.95). An early JEFIT import read the
    export's table of workout sessions as exercises: each session's name
    became an exercise of yours with empty sets. This takes out sets with no
    data, entries left with none, and your own exercises that have no data
    anywhere and aren't in a routine. Workouts are never removed."""
    entries = 0
    for s in doc.sessions:
        kept = []
        for e in s.entries:
            e.sets = [x for x in e.sets if _has_data(x)]
            if e.sets:
                kept.append(e)
            else:
                entries += 1
        s.entries = kept
    used = {e.exercise for s in doc.sessions for e in s.entries}
    in_routines = {p.exercise for r in doc.routines for d in r.days for p in d.exercises}
    gone = [e for e in doc.exercises if e.id not in used and e.id not in in_routines]
    doc.exercises = [e for e in doc.exercises if e not in gone]
    return {"entries_removed": entries, "exercises_removed": len(gone), "names": [e.name for e in gone][:50], "sessions_kept": len(doc.sessions)}


def local_import_times(doc: "GymDoc") -> dict[str, Any]:
    """Imported workouts filed by UTC (6.96). JEFIT's timestamps are UTC, and
    the importer before 6.96 kept them as if local, so a morning workout in
    Melbourne was filed under the day before. When most imported start times
    fall between 6pm and 4am (the sign they're UTC), each one with a time
    (07:00 is the importer's stand-in for "no time") moves to local time and
    its local day; its id becomes import-<that day>, joining a workout already
    there. Nothing is lost."""
    from app.tasks.service import zone

    imported = [s for s in doc.sessions if s.id.startswith("import-") and "+" not in s.started_at[10:] and not s.started_at.endswith("Z")
                and s.started_at[11:19] not in ("", "07:00:00")]
    if not imported:
        return {"moved": 0, "utc": False}
    night = sum(1 for s in imported if int(s.started_at[11:13] or 0) >= 18 or int(s.started_at[11:13] or 0) < 4)
    if night < 0.7 * len(imported):
        return {"moved": 0, "utc": False}
    tz = zone()
    moving = {id(s) for s in imported}
    placed: dict[str, Session] = {s.id: s for s in doc.sessions if id(s) not in moving}  # sessions that stay where they are
    keep: list[Session] = [s for s in doc.sessions if id(s) not in moving]
    for s in imported:
        local = datetime.fromisoformat(s.started_at).replace(tzinfo=timezone.utc).astimezone(tz).replace(tzinfo=None)
        s.started_at = local.isoformat(timespec="seconds")
        s.id = f"import-{local.date().isoformat().replace('-', '')}"
        if s.id in placed:  # another workout already on that day: join it
            target = placed[s.id]
            target.entries = target.entries + s.entries
            target.started_at = min(target.started_at, s.started_at)
        else:
            placed[s.id] = s
            keep.append(s)
    doc.sessions = keep
    moved = len(imported)
    return {"moved": moved, "utc": True}


def video_dir():
    d = _path().parent / "gym-videos"
    d.mkdir(parents=True, exist_ok=True)
    return d


def backup(tag: str) -> str | None:
    p = _path()
    row_store.settle_all()
    if p.exists():
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        name = f"gym.{tag}.{stamp}.json"
        (p.parent / name).write_text(p.read_text(encoding="utf-8"), encoding="utf-8")
        prune_backups()
        return name
    return None


KEEP_BACKUPS = 10
KEEP_BACKUP_DAYS = 30


def prune_backups(now: datetime | None = None) -> list[str]:
    """8.8: the newest ten copies are kept, and any from the last 30 days; older ones go."""
    now = now or datetime.now(timezone.utc)
    found = []
    for f in _path().parent.glob("gym.*.json"):
        m = BACKUP_NAME.match(f.name)
        if m:
            found.append((datetime.strptime(m.group(2), "%Y%m%d-%H%M%S").replace(tzinfo=timezone.utc), f))
    found.sort(key=lambda t: t[0], reverse=True)
    gone = []
    for i, (when, f) in enumerate(found):
        if i >= KEEP_BACKUPS and (now - when).days > KEEP_BACKUP_DAYS:
            f.unlink(missing_ok=True)
            gone.append(f.name)
    return gone


BACKUP_NAME = re.compile(r"^gym\.([a-z0-9-]+)\.(\d{8}-\d{6})\.json$")


def backups() -> list[dict[str, Any]]:
    """The copies of the gym file saved before each one-off change (7.1), newest first."""
    out = []
    for f in _path().parent.glob("gym.*.json"):
        m = BACKUP_NAME.match(f.name)
        if not m:
            continue
        raw = json_store.read(f, None)
        sessions = len(raw.get("sessions") or []) if isinstance(raw, dict) else None
        when = datetime.strptime(m.group(2), "%Y%m%d-%H%M%S").replace(tzinfo=timezone.utc).isoformat()
        out.append({"name": f.name, "tag": m.group(1), "saved_at": when, "bytes": f.stat().st_size, "sessions": sessions})
    return sorted(out, key=lambda b: b["saved_at"], reverse=True)


def restore(name: str) -> dict[str, Any]:
    """Put a saved copy back (7.1). The file as it is now is saved first, so a restore can itself be undone."""
    if not BACKUP_NAME.match(name):
        raise ValueError("Not a gym backup.")
    # Picked from the copies there are, so the name asked for never makes a path (12.63).
    src = next((f for f in _path().parent.glob("gym.*.json") if f.name == name), None)
    raw = json_store.read(src, None) if src else None
    if not isinstance(raw, dict):
        raise ValueError("That backup can't be read.")
    GymDoc.model_validate(to_si(raw))  # refuse one that wouldn't load
    kept = backup("before-restore")
    json_store.write(_path(), raw, merge=False)  # the copy replaces what's there, whole
    return {"restored": name, "sessions": len(raw.get("sessions") or []), "saved_current_as": kept}


def _valid_start(s: Any) -> bool:
    try:
        parse_when(str((s or {}).get("started_at") or ""))
        return True
    except ValueError:
        return False


_shared: tuple[Any, GymDoc] | None = None  # 12.65: the newest version, read once for every GET


def load() -> GymDoc:
    """Your training. GETs share the workouts (most of it), so those are only for looking at; the rest is their own.
    Anything that saves gets a copy of everything."""
    global _shared
    if json_store.only_looking():
        state = json_store.snapshot(_path())
        have = _shared
        if state is not None and have is not None and have[0] is state:
            return _own(have[1])
        doc = _load()  # may save, the first time after an upgrade
        if state is not None and json_store.snapshot(_path()) is state:
            _shared = (state, doc)
            return _own(doc)
        return doc
    return _load()


def _own(doc: GymDoc) -> GymDoc:
    out = doc.model_copy()
    for name in GymDoc.model_fields:
        if name != "sessions":
            setattr(out, name, copy.deepcopy(getattr(doc, name)))
    out.sessions = list(doc.sessions)
    return out


def _load() -> GymDoc:
    raw = json_store.read(_path(), None)
    if not isinstance(raw, dict):
        return GymDoc()
    raw = to_si(raw)
    bad = [s for s in raw.get("sessions") or [] if not _valid_start(s)]
    if bad:  # 8.7: set aside, never lost
        raw["sessions"] = [s for s in raw.get("sessions") or [] if _valid_start(s)]
        raw["quarantined"] = [*(raw.get("quarantined") or []), *bad][-200:]
    doc = GymDoc.model_validate({"cleaned_empty": False, "import_times_local": False, "import_titles": False, "muscles_filled": False, **raw})
    if bad:
        backup("before-quarantine")
        save(doc)
    if not doc.import_times_local:
        moved = local_import_times(doc)
        doc.import_times_local = True
        if moved["moved"]:
            backup("before-local-times")
        save(doc)
    if not doc.cleaned_empty:
        # Once (6.95): take out the exercises an early import made from workout names. A copy is kept first.
        out = clean_empty(doc)
        doc.cleaned_empty = True
        if out["entries_removed"] or out["exercises_removed"]:
            backup("before-cleanup")
        save(doc)
    if not doc.import_titles:
        # Once (7.0): imported workouts named from what was trained. A copy is kept first.
        from app.gym import service

        old = [s for s in doc.sessions if s.title == IMPORTED]
        if old:
            backup("before-titles")
        for s in old:
            s.title = service.trained_title(doc, s.entries)
        doc.import_titles = True
        save(doc)
    if not doc.muscles_filled:
        # Once (9.44): your exercises get the helper muscles their names say (and a main one when it was only guessed as
        # "full body"), so sets per muscle and recovery count all of a lift. A copy is kept first, and the last week's
        # workouts go to SirisAI again so its picture of your training follows.
        from app.gym import anatomy

        changed = anatomy.fill(doc)
        if changed:
            backup("before-muscles")
            cutoff = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
            for s in doc.sessions:
                if (s.started_at or "") >= cutoff[:10]:
                    s.ai_pending = True
        doc.muscles_filled = True
        save(doc)
    return doc


def save(doc: GymDoc) -> GymDoc:
    doc.sessions.sort(key=lambda s: s.started_at)
    json_store.write(_path(), doc.model_dump())
    return doc
