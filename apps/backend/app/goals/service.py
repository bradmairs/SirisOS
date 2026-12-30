"""Yearly goals (4.4), on the Your year page: set in January, tracked all year.

A goal is one of:

- **measured**: running km, CPD hours, journal days, tasks done, or how
  ready the Chartered application is (Career → Application, 4.6). SirisOS
  counts it from what it already knows for that calendar year (SirisAI's
  health by day, career records, the wrap-up and the daily log), e.g.
  "Run 1,000 km", "40 CPD hours".
- **counted by hand**: a number you move up yourself, e.g. "Read 12 books".
- **done or not**: e.g. "Get chartered".

Each one says whether it's on track: how far along it is against how far
through the year it is.

8.3: SirisAI asks on Home all through January to set the year's goals, until you
say they're set; and all through December to review them, until you finish the
review, where what isn't done carries into the next year. A December review
missed is asked for first thing in January. Each also sends one notification.

12.36: each goal has a category (health, fitness, career, development, finance, relationships, personal), and Your
year groups them, so it shows how each part of life is going. A new goal's category is guessed from how it's tracked
and its words, and can be changed. Toward the end of the year it runs on: once December's review is done, SirisAI
asks for next year's goals straight away, instead of waiting for January.

12.48: SirisAI suggests how a goal is tracked, its target and its category from its words, and can make up a new way
to track it (`measures.py`): "Meditate at least 5 days a week on average" becomes days a week, a running average over
the year, counted from Apple Health's mindful minutes. A new way is saved and offered for every goal after.
"""

from __future__ import annotations

import os
import re
import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app import quiet
from app.career import store as career_store
from app.goals import measures as m_
from app.hub import sirisai_api
from app.hub.service import Hub
from app.mind import service as mind
from app.services import json_store
from app.services.inputs import IsoDay
from app.tasks import service as tasks
from app.tasks import store as task_store
from app.trends import log

Category = Literal["health", "fitness", "career", "development", "finance", "relationships", "personal"]
# The order Your year shows them in, and their names.
CATEGORIES: dict[str, str] = {
    "health": "Health", "fitness": "Fitness", "career": "Career", "development": "Development",
    "finance": "Finance", "relationships": "Relationships", "personal": "Personal",
}
_BY_KIND = {"sleep_avg_h": "health", "rested_avg": "health", "mood_avg": "health", "running_km": "fitness", "lift": "fitness", "cpd_hours": "career", "chartered_ready": "career",
            "journal_days": "personal", "tasks_done": "personal"}
_WORDS: tuple[tuple[str, tuple[str, ...]], ...] = (  # first match wins: money words first, so "Save $10k" isn't a run
    ("finance", ("save", "saving", "invest", "debt", "mortgage", "$", "money", "budget", "super", "spend", "loan")),
    ("fitness", ("run", "km", "gym", "bench", "squat", "deadlift", "press", "swim", "ride", "cycl", "marathon", "lift",
                 "fitness", "pull-up", "push-up", "5k", "10k", "triathlon", "workout", "train")),
    ("health", ("weight", "lose", "kg lost", "sleep", "drink", "alcohol", "doctor", "health", "steps", "eat", "diet", "meditat",
                "blood", "check-up", "dentist", "teeth", "tooth", "smok", "sugar", "water", "mood", "state of mind")),
    ("career", ("chartered", "cpd", "promotion", "job", "work", "career", "salary", "client", "engineer", "rpeq")),
    ("development", ("read", "book", "learn", "course", "study", "language", "spanish", "skill", "certif", "degree",
                     "write", "practis", "practic")),
    ("relationships", ("family", "friend", "dom", "wife", "partner", "date night", "mum", "dad", "brother", "sister",
                       "kids", "call ", "visit")),
)


def guess_category(title: str, kind: str = "done") -> str:
    """The category a goal most likely belongs to: from how it's tracked, else its words, else Personal."""
    if kind in _BY_KIND:
        return _BY_KIND[kind]
    text = f" {title.casefold()} "
    for category, words in _WORDS:
        # From the start of a word, so "eat" isn't found in "great", but "cycl" finds "cycling".
        if any((w in text) if not w[0].isalnum() else re.search(r"\b" + re.escape(w), text) for w in words):
            return category
    return "personal"


Kind = Literal["running_km", "cpd_hours", "journal_days", "tasks_done", "chartered_ready", "count", "done", "lift",
               "sleep_avg_h", "rested_avg", "mood_avg", "measure"]
MEASURED: dict[str, tuple[str, str]] = {
    "sleep_avg_h": ("h", "Sleep, average a night"),  # 12.44: from Apple Health, through SirisAI
    "rested_avg": ("%", "Well rested, average"),  # 12.44: the morning "how rested?" tap, 1-5 as 20-100%
    "mood_avg": ("", "Mood, average"),  # NEXT_VERSION: Apple Health's State of Mind, -1 to 1, shown in Apple's words
    "running_km": ("km", "Running"),
    "cpd_hours": ("h", "CPD hours"),
    "journal_days": ("days", "Journal days"),
    "tasks_done": ("tasks", "Tasks done"),
    "chartered_ready": ("%", "Chartered application"),
}


class Goal(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:10])
    title: str = Field(min_length=1, max_length=200)
    kind: Kind = "done"
    target: float | None = Field(default=None, gt=0, le=1_000_000)
    unit: str = Field(default="", max_length=20)
    progress: float = Field(default=0, ge=0, le=1_000_000)  # "count" goals only
    done: bool = False  # "done" goals only
    notes: str = Field(default="", max_length=1000)
    exercise: str | None = Field(default=None, max_length=60)  # "lift" goals (8.7): a SirisGym exercise's best estimated 1RM this year
    category: Category | None = None  # 12.36; goals from before it are guessed when shown
    # 12.39: lift goals from SETSTRA. `reps`: none for an estimated 1RM, 1 for a true single, else the weight for that
    # many reps in one set. `by`: the day to reach it by (on track is then judged against that day, not the year's end).
    # `from_app` "setstra": kept in step with My SETSTRA's lift goals (sync_setstra), one per exercise.
    reps: int | None = Field(default=None, ge=1, le=100)
    by: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    from_app: Literal["setstra", "gym"] | None = None  # 12.39.2: "gym", the lift goals set on SirisOS's own gym page
    # 12.48: a goal tracked a way SirisAI made up (`measure`, a saved measure's id), with its days or amounts by date.
    measure: str | None = Field(default=None, max_length=60)
    log: dict[str, float] = Field(default_factory=dict)
    created: str | None = Field(default=None, max_length=10)  # set when added; older goals count from 1 January


def category_of(goal: Goal) -> str:
    return goal.category or guess_category(goal.title, goal.kind)


def _path():
    return json_store.data_path("SIRISOS_GOALS_PATH", "goals.json")


def _load() -> dict[str, list[dict[str, Any]]]:
    value = json_store.read(_path(), {})
    return value if isinstance(value, dict) else {}


def goals(year: int) -> list[Goal]:
    return [Goal.model_validate(g) for g in _load().get(str(year), [])]


def _save(year: int, items: list[Goal]) -> None:
    doc = _load()
    doc[str(year)] = [g.model_dump() for g in items]
    json_store.write(_path(), doc)


MEASURES = "_measures"  # 12.48: in goals.json beside the years: the ways of tracking SirisAI made up


def saved_measures() -> list[m_.Measure]:
    out = []
    for raw in _load().get(MEASURES) or []:
        try:
            out.append(m_.Measure.model_validate(raw))
        except ValueError:
            continue
    return out


def measure_of(goal: Goal) -> m_.Measure | None:
    return next((x for x in saved_measures() if x.id == goal.measure), None) if goal.kind == "measure" else None


def save_measure(spec: m_.MeasureSpec, by: str = "sirisai") -> m_.Measure:
    """A new way of tracking, kept for every goal after; one the same as a saved one is that one."""
    spec = m_.finish(spec)
    have = saved_measures()
    if found := next((x for x in have if m_.same(x, spec)), None):
        return found
    new = m_.Measure(**spec.model_dump(), id=m_.measure_id(spec), by=by)  # type: ignore[arg-type]
    doc = _load()
    doc[MEASURES] = [x.model_dump() for x in [*have, new]][-50:]
    json_store.write(_path(), doc)
    return new


def log_entry(year: int, goal_id: str, day: str, amount: float) -> Goal:
    """12.48: a day ticked (1) or unticked (0), or the amount for a day, on a goal tracked a way SirisAI made up."""
    if day < date(year, 1, 1).isoformat() or day > tasks.today().isoformat():
        raise ValueError(f"Progress on your {year} goals is only for days from 1 January to today.")
    items = goals(year)
    for i, g in enumerate(items):
        if g.id == goal_id:
            log = {**g.log}
            if amount > 0:
                log[day] = amount
            else:
                log.pop(day, None)
            items[i] = g.model_copy(update={"log": dict(sorted(log.items())[-800:])})
            _save(year, items)
            return items[i]
    raise LookupError(goal_id)


def add(year: int, goal: Goal) -> Goal:
    if not_started(year):  # 12.53: nothing counts before 1 January
        goal = goal.model_copy(update={"progress": 0, "done": False, "log": {}})
    if goal.created is None:
        goal.created = tasks.today().isoformat()
    if goal.category is None:
        goal.category = guess_category(goal.title, goal.kind)  # type: ignore[assignment]
    if goal.kind in MEASURED and not goal.unit:
        goal.unit = MEASURED[goal.kind][0]
    if goal.kind == "lift" and not goal.unit:
        goal.unit = "kg"
    if goal.kind == "measure" and not goal.unit and (found := measure_of(goal)):
        goal.unit = found.unit
    _save(year, [*goals(year), goal])
    return goal


# 12.52: what can be edited on a goal another app keeps in step. SETSTRA's are its own (change the weight there); the
# gym page's target is changed on the gym page's lift goals too, so it stays changed.
SYNCED_EDITS = {"setstra": {"category", "notes"}, "gym": {"category", "notes", "target"}}


def update(year: int, goal_id: str, changes: dict[str, Any]) -> Goal:
    if not_started(year) and ({"progress", "done"} & set(changes)):
        raise ValueError(f"Progress on your {year} goals starts on 1 January.")
    items = goals(year)
    for i, g in enumerate(items):
        if g.id == goal_id:
            if g.from_app:
                if set(changes) - SYNCED_EDITS[g.from_app]:
                    where = "My SETSTRA" if g.from_app == "setstra" else "the gym page's lift goals"
                    raise ValueError(f"This goal comes from {where}: change it there.")
                if g.from_app == "gym" and "target" in changes:
                    _gym_goal(g, year, target=float(changes["target"]))
                    items = goals(year)  # sync_gym rewrote its title and target
                    g = next(x for x in items if x.id == goal_id)
            items[i] = Goal.model_validate({**g.model_dump(), **changes, "id": g.id})
            _save(year, items)
            return items[i]
    raise LookupError(goal_id)


def delete(year: int, goal_id: str) -> None:
    """12.52: a goal from the gym page is taken off its lift goals too, and one from SETSTRA is remembered as removed,
    so neither comes back with the next sync (a SETSTRA goal does if its weight or day is changed there)."""
    items = goals(year)
    goal = next((g for g in items if g.id == goal_id), None)
    if goal is None:
        raise LookupError(goal_id)
    if goal.from_app == "gym":
        _gym_goal(goal, year, target=None)
    elif goal.from_app == "setstra":
        doc = _load()
        gone = [d for d in doc.get(DISMISSED) or [] if isinstance(d, dict)]
        gone.append(_dismissal("setstra", year, goal.exercise, goal.target, goal.by, goal.reps))
        doc[DISMISSED] = gone[-100:]
        json_store.write(_path(), doc)
    _save(year, [g for g in goals(year) if g.id != goal_id])


DISMISSED = "_dismissed"  # 12.52: in goals.json beside the years: SETSTRA goals removed here, kept off until changed there


def _dismissal(app: str, year: int, exercise: str | None, target: float | None, by: str | None, reps: int | None) -> dict[str, Any]:
    return {"app": app, "year": year, "exercise": exercise, "target": target, "by": by, "reps": reps}


def _gym_goal(goal: Goal, year: int, target: float | None) -> None:
    """The gym page's lift goal behind `goal`: its target changed, or (None) taken off. Your year then follows it."""
    from app.gym import store as gym_store

    doc = gym_store.load()
    kept = []
    for raw in doc.lift_goals or []:
        if raw.get("exercise") == goal.exercise and str(raw.get("by", ""))[:4] == str(year):
            if target is None:
                continue
            raw = {**raw, "target": target}
        kept.append(raw)
    doc.lift_goals = kept
    gym_store.save(doc)
    sync_gym(tasks.today())


async def _health_days(hub: Hub, year: int, today: date) -> list[dict[str, Any]] | None:
    """SirisAI's health by day for `year` so far (12.48: for mindful and running days), or None."""
    days_back = (today - date(year, 1, 1)).days + 1
    if days_back < 1 or days_back > 400:
        return None
    health = await sirisai_api.get(hub, "/siris/hub/v1/health/days", params={"days": days_back})
    return (health or {}).get("days") or None


def year_averages(days: list[dict[str, Any]], year: int) -> dict[str, tuple[float | None, int]]:
    """Each averaged goal's figure for `year` from the health days, and how many days it's an average of. The one place
    it's worked out, so a goal and the How rested card can't differ (NEXT_VERSION). A day with nothing logged is left out."""
    this_year = [d.get("metrics") or {} for d in days if str(d.get("date"))[:4] == str(year)]
    number = lambda m, k: float(m[k]) if isinstance(m.get(k), (int, float)) else None  # noqa: E731
    slept = [v for m in this_year if (v := number(m, "sleep_hours")) is not None and v > 0]
    rated = [v * 20 for m in this_year if (v := number(m, "rested")) is not None and 1 <= v <= 5]
    moods = [v for m in this_year if (v := number(m, "mood_valence")) is not None and -1 <= v <= 1]
    avg = lambda xs, places: (round(sum(xs) / len(xs), places) if xs else None, len(xs))  # noqa: E731
    return {"sleep_avg_h": avg(slept, 2), "rested_avg": avg(rated, 1), "mood_avg": avg(moods, 3)}


async def rested_year(hub: Hub, today: date) -> dict[str, Any]:
    """NEXT_VERSION: this year's running average of How rested you feel, from 1 January to 31 December, and its goal."""
    # This year's rested goal, or next year's when there's none this year (December 2026, before the 2027 one starts).
    years = (today.year, today.year + 1)
    for y in years:
        seed_built_in(y)
    goal = next((g.target for y in years for g in goals(y) if g.kind == "rested_avg" and g.target), RESTED_GOAL)
    days = await _health_days(hub, today.year, today)
    value, count = year_averages(days or [], today.year)["rested_avg"]
    return {"year": today.year, "available": days is not None, "average_pct": value, "mornings": count, "goal_pct": goal}


async def measured(hub: Hub, year: int, today: date) -> dict[str, Any]:
    """This calendar year so far, for each measured kind (None: no source answered). `days`: how many each average is of."""
    start = date(year, 1, 1)
    end = min(today, date(year, 12, 31))
    if end < start:
        return {k: (None if k in AVERAGES else 0.0) for k in MEASURED}
    first, last = start.isoformat(), end.isoformat()
    within = lambda iso: first <= iso[:10] <= last  # noqa: E731

    days_back = (today - start).days + 1
    health = await sirisai_api.get(hub, "/siris/hub/v1/health/days", params={"days": min(400, days_back)}) if days_back <= 400 else None
    running = None if health is None else round(sum(float((d.get("metrics") or {}).get("running_km") or 0)
                                                    for d in health.get("days") or [] if within(str(d.get("date")))), 1)
    averages = year_averages((health or {}).get("days") or [], year)

    cpd = round(sum(r.hours for r in career_store.load().cpd.records if r.date and within(r.date)), 1)

    daily = log.days()
    log_from = min(daily) if daily else None
    journal = {iso for iso, e in daily.items() if e.get("journal") and within(iso)}
    from app.wrapup import service as wrapup

    journal |= {iso for iso, e in wrapup._load().items() if e.get("journal") and within(iso)}
    done = sum(int(e.get("tasks_done") or 0) for iso, e in daily.items() if within(iso))
    done += sum(1 for t in task_store.load().tasks if t.done_at and within(t.done_at) and (log_from is None or t.done_at[:10] < log_from))
    from app.career import application

    ready = float(application.readiness(career_store.load())["percent"])
    return {"running_km": running, "cpd_hours": cpd, "journal_days": float(len(journal)), "tasks_done": float(done),
            "chartered_ready": ready,
            **{k: v for k, (v, _) in averages.items()}, "days": {k: n for k, (_, n) in averages.items()}}


# 12.44: goals measured as an average, not a running total: on track while the average is at or above the target, and
# only done once the year is over with it there.
AVERAGES = {"sleep_avg_h", "rested_avg", "mood_avg"}


def average_percent(kind: str, value: float, target: float) -> int:
    """How close an average is to its target. 100 only when it's really there, never by rounding. Mood runs from -1 to 1,
    so it's how far up from the bottom of that scale: Neutral is most of the way to Slightly pleasant."""
    if value >= target:
        return 100
    part = (value + 1) / (target + 1) if kind == "mood_avg" else value / target
    return max(0, min(99, round(part * 100)))


def words(kind: str, value: float | None, target: float | None) -> dict[str, str | None]:
    """A mood goal's figures in Apple's words; nothing for the rest."""
    return {"value_word": mind.word(value), "target_word": mind.word(target)} if kind == "mood_avg" else {}

RESTED_GOAL = 70  # %: Brad's, since NEXT_VERSION (80 before)

# 12.44: Brad's 2027 sleep goals, added once (SIRISOS_BUILT_IN_GOALS=0 leaves them out, for tests).
BUILT_IN: dict[int, list[dict[str, Any]]] = {
    2027: [
        {"title": "Sleep 8 hours a night on average", "kind": "sleep_avg_h", "target": 8, "category": "health",
         "notes": "Tracked from Apple Health. The 8-hour plan on Health → Sleep moves lights-out earlier to get there."},
        {"title": "Feel 70% well rested on average", "kind": "rested_avg", "target": RESTED_GOAL, "category": "health",
         "notes": "From the morning \"How rested do you feel?\" tap on Home (1-5, each step 20%)."},
    ],
}


# 12.79.0: goals Brad asked for after a year's first ones were added. Each has a mark of its own, so it's added once
# where those already are, and stays away once deleted. `measure` is how it's tracked.
BUILT_IN_LATER: dict[int, dict[str, dict[str, Any]]] = {
    2027: {
        "toothbrush": {"title": "Use my electric toothbrush at least 80% of nights", "kind": "measure", "target": 80, "category": "health",
                       "measure": m_.MeasureSpec(entry="day", per="share", source="brushing"),
                       "notes": "From toothbrushing in Apple Health. The electric toothbrush is for the night brush, so a brush from 5pm "
                                "(or before 4am) counts for that night. Tick a night yourself if it didn't sync."},
        # NEXT_VERSION: 0.143 is where Apple's Slightly Pleasant starts; anything better counts too.
        "mood": {"title": "Average mood of Slightly Pleasant", "kind": "mood_avg", "target": 0.143, "category": "health",
                 "notes": "From State of Mind in Apple Health, 1 January to 31 December. Each day you log counts once; days you don't are left out."},
    },
}


def _rested_to_70() -> None:
    """NEXT_VERSION: the 2027 rested goal saved at 80% moves to 70%, once. One Brad had set to something else stays his."""
    done = "moved:2027:rested70"
    if done in _marks():
        return
    items = goals(2027)
    moved = [g.model_copy(update={"target": RESTED_GOAL, "title": g.title.replace("80%", "70%")}) if g.kind == "rested_avg" and g.target == 80 else g
             for g in items]
    if moved != items:
        _save(2027, moved)
    doc = _load()
    doc[MARKS] = {**_marks(), done: datetime.now().isoformat(timespec="seconds")}
    json_store.write(_path(), doc)


def seed_built_in(year: int) -> None:
    if os.environ.get("SIRISOS_BUILT_IN_GOALS", "1") == "0":
        return
    if year == 2027:
        _rested_to_70()
    if year in BUILT_IN:
        _seed(year, f"seed:{year}", BUILT_IN[year])
    for key, spec in BUILT_IN_LATER.get(year, {}).items():
        _seed(year, f"seed:{year}:{key}", [spec])


def _seed(year: int, mark_: str, specs: list[dict[str, Any]]) -> None:
    if mark_ in _marks():
        return
    have = {g.title.casefold() for g in goals(year)}
    for spec in specs:
        if spec["title"].casefold() not in have:
            measure = save_measure(spec["measure"], by="you").id if "measure" in spec else None
            add(year, Goal(**{**spec, "measure": measure}))
    doc = _load()
    doc[MARKS] = {**_marks(), mark_: datetime.now().isoformat(timespec="seconds")}
    json_store.write(_path(), doc)


def _through(g: Goal, year: int, today: date, through: float) -> float:
    """How far along a goal should be by now (12.39): toward its own day when it has one, else through the year."""
    try:
        by = date.fromisoformat(g.by) if g.by else None
    except ValueError:
        by = None
    if by is None or by.year != year:
        return through
    start = date(year, 1, 1)
    if today >= by:
        return 1.0
    return max(0.0, ((today - start).days + 1) / ((by - start).days + 1))


def _fraction_of_year(year: int, today: date) -> float:
    start, end = date(year, 1, 1), date(year, 12, 31)
    if today < start:
        return 0.0
    if today > end:
        return 1.0
    return ((today - start).days + 1) / ((end - start).days + 1)


async def overview(hub: Hub, year: int | None = None, today: date | None = None) -> dict[str, Any]:
    today = today or tasks.today()
    year = year or today.year
    try:
        sync_gym(today)
    except Exception:  # noqa: BLE001 - the gym page's goals are a bonus; Your year still opens without them
        quiet.note()
        pass
    seed_built_in(year)
    items = goals(year)
    if today < date(year, 1, 1):
        return _not_started(year, today, items)
    counts = await measured(hub, year, today) if any(g.kind in MEASURED for g in items) else {}
    through = _fraction_of_year(year, today)
    saved = {x.id: x for x in saved_measures()}
    needs_health = any(g.kind == "measure" and (saved.get(g.measure or "") or m_.MeasureSpec()).source in m_.HEALTH_SOURCES for g in items)
    health_days = await _health_days(hub, year, today) if needs_health else None
    out = []
    for g in items:
        if g.kind == "measure":
            spec = saved.get(g.measure or "")
            if spec is None:
                out.append({**g.model_dump(), "category": category_of(g), "value": None, "percent": None, "state": "unknown",
                            "source": None, "total": None})
                continue
            got = m_.progress(spec, g.log, year, today, m_.start_of(g.created), health_days)
            pct, state = m_.state(spec, got["value"], g.target, year, today, _through(g, year, today, through))
            out.append({**g.model_dump(), "category": category_of(g), "value": got["value"], "percent": pct, "state": state,
                        "source": spec.label, "total": got["total"], "days_gone": got["days"],
                        "entry": spec.entry, "per": spec.per, "each": m_.each(spec), "today_logged": g.log.get(today.isoformat(), 0)})
            continue
        if g.kind == "done":
            value, pct = (1.0 if g.done else 0.0), (100 if g.done else 0)
        else:
            value = (lift_best(g.exercise, year, g.reps) if g.kind == "lift" else counts.get(g.kind) if g.kind in MEASURED else g.progress)
            pct = (None if value is None or not g.target else average_percent(g.kind, value, g.target) if g.kind in AVERAGES
                   else min(100, round(value / g.target * 100)))
        if g.kind == "done":
            state = "done" if g.done else "open"
        elif pct is None:
            state = "unknown"
        elif g.kind in AVERAGES:
            state = ("done" if today > date(year, 12, 31) else "on_track") if pct >= 100 else "behind"
        elif pct >= 100:
            state = "done"
        else:
            state = "on_track" if pct >= _through(g, year, today, through) * 100 - 5 else "behind"
        out.append({**g.model_dump(), "category": category_of(g), "value": value, "percent": pct, "state": state,
                    **words(g.kind, value, g.target), **({"days_logged": (counts.get("days") or {}).get(g.kind, 0)} if g.kind in AVERAGES else {}),
                    "source": MEASURED[g.kind][1] if g.kind in MEASURED else "SETSTRA" if g.kind == "lift" else None})
    asked = prompt(today)
    setting_next = today.month == 12 and year == today.year + 1  # 12.36: next year's goals, set in December
    return {"year": year, "today": today.isoformat(), "through_year": round(through * 100), "goals": out,
            "measures": [x.model_dump() for x in saved.values()],
            "categories": categories(out),
            "set_them": not items and ((today.year == year and today.month == 1) or (setting_next and f"review:{today.year}" in _marks())),
            "setting_due": bool(asked and asked["kind"] == "set" and asked["year"] == year),
            "review_due": bool(asked and asked["kind"] == "review" and asked["year"] == year),
            "reviewed": f"review:{year}" in _marks(), "later": later_from_setstra(year)}


def _not_started(year: int, today: date, items: list[Goal]) -> dict[str, Any]:
    """12.53: a year that hasn't started (next year's goals, set in December) records no progress: every goal is "not
    yet", with no figure, until 1 January. A count, tick or logged day put on one early is cleared."""
    first = date(year, 1, 1).isoformat()
    clean = [g.model_copy(update={"progress": 0, "done": False, "log": {d: v for d, v in g.log.items() if d >= first}}) for g in items]
    if clean != items:
        _save(year, clean)
    out = [{**g.model_dump(), "category": category_of(g), "value": None, "percent": None, "state": "open", "starts": first,
            **words(g.kind, None, g.target),
            "source": MEASURED[g.kind][1] if g.kind in MEASURED else "SETSTRA" if g.kind == "lift" else None,
            "total": None, "today_logged": 0} for g in clean]
    asked = prompt(today)
    setting_next = today.month == 12 and year == today.year + 1
    return {"year": year, "today": today.isoformat(), "through_year": 0, "goals": out, "starts": first,
            "measures": [x.model_dump() for x in saved_measures()], "categories": categories(out),
            "set_them": not items and setting_next and f"review:{today.year}" in _marks(),
            "setting_due": bool(asked and asked["kind"] == "set" and asked["year"] == year),
            "review_due": False, "reviewed": f"review:{year}" in _marks(), "later": later_from_setstra(year)}


def not_started(year: int) -> bool:
    return tasks.today() < date(year, 1, 1)


def later_from_setstra(year: int) -> list[dict[str, Any]]:
    """12.39.1: lift goals from SETSTRA due in a later year than the one shown. A goal lands in the year of its day, so
    in December nearly every new one is next year's (or later), and Your year, which opens on this year, didn't show
    them. They're listed under this year's goals, each with its year to open."""
    out: list[dict[str, Any]] = []
    for y, items in sorted(_load().items()):
        if not y.isdigit() or int(y) <= year:
            continue
        for raw in items or []:
            if isinstance(raw, dict) and raw.get("from_app") in APPS:
                out.append({"year": int(y), "id": raw.get("id"), "title": raw.get("title"), "by": raw.get("by")})
    return sorted(out, key=lambda g: (g["by"] or "", g["title"] or ""))[:20]


def categories(shown: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each category with goals in it, in order: how many, how many done, and how many behind."""
    out = []
    for cid, label in CATEGORIES.items():
        mine = [g for g in shown if g["category"] == cid]
        if mine:
            out.append({"id": cid, "label": label, "goals": len(mine), "done": sum(1 for g in mine if g["state"] == "done"),
                        "behind": sum(1 for g in mine if g["state"] == "behind")})
    return out


MARKS = "_marks"  # in goals.json beside the years: "set:2027" / "review:2026" -> when you said so


def _marks() -> dict[str, str]:
    found = _load().get(MARKS)
    return found if isinstance(found, dict) else {}


def mark(kind: Literal["set", "review"], year: int) -> dict[str, str]:
    doc = _load()
    marks = dict(_marks())
    marks[f"{kind}:{year}"] = datetime.now().isoformat(timespec="seconds")
    doc[MARKS] = marks
    json_store.write(_path(), doc)
    return marks


def prompt(today: date) -> dict[str, Any] | None:
    """What SirisAI asks on Home about goals today: review a year (December, or a missed one in January), else set the new one.

    The new year's goals are asked for in January, and in December once that year's review is done (12.36)."""
    marks = _marks()
    if today.month == 12:
        if f"review:{today.year}" not in marks:
            return {"kind": "review", "year": today.year, "goals": len(goals(today.year))}
        if f"set:{today.year + 1}" not in marks:
            return {"kind": "set", "year": today.year + 1, "goals": len(goals(today.year + 1)), "ahead": True}
        return None
    if today.month == 1:
        last = today.year - 1
        if goals(last) and f"review:{last}" not in marks:
            return {"kind": "review", "year": last, "goals": len(goals(last))}
        if f"set:{today.year}" not in marks:
            return {"kind": "set", "year": today.year, "goals": len(goals(today.year))}
    return None


def carry(year: int, ids: list[str]) -> list[Goal]:
    """The goals picked from `year`, started afresh in the next one. One already there by name isn't doubled."""
    nxt = goals(year + 1)
    have = {g.title.casefold() for g in nxt}
    moved = []
    for g in goals(year):
        if g.id in ids and g.title.casefold() not in have:
            fresh = Goal(title=g.title, kind=g.kind, target=g.target, unit=g.unit, exercise=g.exercise, reps=g.reps, category=category_of(g),  # type: ignore[arg-type]
                         measure=g.measure,
                         notes=(f"Carried from {year}. " + g.notes).strip()[:1000])
            nxt.append(fresh)
            moved.append(fresh)
    _save(year + 1, nxt)
    return moved


def lift_best(exercise: str | None, year: int, reps: int | None = None) -> float | None:
    """A lift goal's progress in `year`: the best estimated 1RM of the exercise (8.7, "Bench 120 kg"), or with `reps`
    (12.39, as SETSTRA measures it) the heaviest working set lifted for at least that many reps (1: a true single)."""
    if not exercise:
        return None
    from app.gym import service as gym, store as gym_store

    rows = [r for r in gym.history(gym_store.load(), exercise) if r["date"].startswith(str(year))]
    if reps is None:
        best = [r["e1rm"] for r in rows if r["e1rm"]]
    else:
        best = [w for r in rows for x in r["sets"] if (x.get("reps") or 0) >= reps
                and (w := (x.get("load") if x.get("assisted") else x.get("weight")))]
    return max(best) if best else 0.0


class SetstraGoal(BaseModel):
    """A lift goal as My SETSTRA has it (SetstraCore's LiftGoal), with the exercise's name."""
    exercise: str = Field(min_length=1, max_length=60)
    name: str = Field(default="", max_length=80)
    target: float = Field(gt=0, le=2000)  # kg
    by: IsoDay = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    reps: int | None = Field(default=None, ge=1, le=100)


def setstra_title(g: SetstraGoal) -> str:
    """"Bench Press 110 kg", "Squat 140 kg × 1", "Deadlift 180 kg × 5"."""
    weight = f"{g.target:g}"
    return f"{g.name or g.exercise.replace('-', ' ').title()} {weight} kg" + (f" × {g.reps}" if g.reps else "")


APPS = ("setstra", "gym")
NOTES = {"setstra": "From SETSTRA.", "gym": "From your lift goals on the gym page."}


def sync_setstra(incoming: list[SetstraGoal], today: date) -> dict[str, list[str]]:
    """12.39: make the yearly goals match My SETSTRA's lift goals. Each goes into the year of its day (`by`): added,
    or changed in place (keeping its id, category and notes). One taken off in SETSTRA is taken off here too, unless
    it was reached: then it stays for the year's review. Goals added by hand on Your year are never touched."""
    # 12.68: onto the SETSTRA page's list first (app/gym/liftgoals.py), then the year follows the list.
    from app.gym import liftgoals, store as gym_store

    doc = gym_store.load()
    liftgoals.adopt(doc, _from_setstra(today))
    liftgoals.take(doc, [g.model_dump() for g in incoming])
    gym_store.save(doc)
    _now_setstras(set(liftgoals.sent(doc)))
    return _follow(doc, today)["setstra"]


def _from_setstra(today: date) -> list[dict[str, Any]]:
    """The yearly goals My SETSTRA sent (12.68: to put them on the SETSTRA page's list, once). One already reached may
    have been taken off in the app and kept here for the review, so it isn't brought back."""
    out = []
    for y, items in _load().items():
        if not y.isdigit():
            continue
        for g in goals(int(y)):
            if g.from_app == "setstra" and g.by and g.target and (lift_best(g.exercise, int(y), g.reps) or 0) < g.target:
                name = re.sub(r" [\d.]+ kg( × \d+)?$", "", g.title)
                out.append({"exercise": g.exercise, "name": name, "target": g.target, "by": g.by, "reps": g.reps})
    return out


def _now_setstras(exercises: set[str]) -> None:
    """A goal set on the SETSTRA page that My SETSTRA has taken: the same yearly goal, keeping its id, category and
    notes, now the app's."""
    for y in [k for k in _load() if k.isdigit()]:
        items = goals(int(y))
        theirs = {g.exercise for g in items if g.from_app == "setstra"}
        moved = [g for g in items if g.from_app == "gym" and g.exercise in exercises - theirs]
        for g in moved:
            g.from_app = "setstra"
            if g.notes == NOTES["gym"]:
                g.notes = NOTES["setstra"]
        if moved:
            _save(int(y), items)


def adopt_setstra(doc: Any, today: date) -> bool:
    """12.68: `doc`'s lift goals with those My SETSTRA sent before they were one list. True when it needs saving."""
    from app.gym import liftgoals

    return "goals" not in doc.setstra and liftgoals.adopt(doc, _from_setstra(today))


def sync_gym(today: date) -> dict[str, list[str]]:
    """12.39.2: the same for the lift goals set on the gym page ("Barbell Squat 100 kg by 19 Dec"), which 12.39 left
    out: only the iPhone app's were sent. Run when they're saved and whenever Your year is opened (it writes only when
    something changed). An exercise SETSTRA already has a goal for in that year isn't doubled."""
    from app.gym import store as gym_store

    doc = gym_store.load()
    if adopt_setstra(doc, today):
        gym_store.save(doc)
    return _follow(doc, today)["gym"]


def _follow(doc: Any, today: date) -> dict[str, dict[str, list[str]]]:
    """12.68: Your year made to match the one list of lift goals: those My SETSTRA has as "setstra", the rest "gym"."""
    from app.gym import liftgoals, service as gym

    names = gym.exercises(doc)
    sent = liftgoals.sent(doc)
    mine, page = [], []
    for raw in doc.lift_goals or []:
        ex = raw.get("exercise") or ""
        try:
            name = (sent.get(ex) or {}).get("name") or (names.get(ex) or {}).get("name", "")
            g = SetstraGoal(exercise=ex, name=name[:80], target=raw["target"], by=raw["by"], reps=raw.get("reps"))
        except (KeyError, TypeError, ValueError):
            continue
        (mine if ex in sent else page).append(g)
    nothing: dict[str, list[str]] = {"added": [], "changed": [], "removed": [], "kept": []}
    out = {"setstra": _sync("setstra", mine, today) if "goals" in doc.setstra else nothing}
    setstra = {(int(y), (x or {}).get("exercise")) for y, v in _load().items() if y.isdigit()
               for x in v or [] if (x or {}).get("from_app") == "setstra"}
    out["gym"] = _sync("gym", [g for g in page if (int(g.by[:4]), g.exercise) not in setstra], today)
    return out


def _sync(app: str, incoming: list[SetstraGoal], today: date) -> dict[str, list[str]]:
    by_year: dict[int, list[SetstraGoal]] = {}
    for g in incoming:
        by_year.setdefault(int(g.by[:4]), []).append(g)
    doc = _load()
    years = {int(y) for y, v in doc.items() if y.isdigit() and any((x or {}).get("from_app") == app for x in v)} | set(by_year)
    out: dict[str, list[str]] = {"added": [], "changed": [], "removed": [], "kept": []}
    dismissed = [d for d in doc.get(DISMISSED) or [] if isinstance(d, dict)]
    for year in sorted(years):
        items = goals(year)
        wanted = {g.exercise: g for g in by_year.get(year, [])}
        kept: list[Goal] = []
        for g in items:
            if g.from_app != app:
                kept.append(g)
                continue
            new = wanted.pop(g.exercise or "", None)
            if new is None:
                value = lift_best(g.exercise, year, g.reps)
                if g.target and value is not None and value >= g.target:
                    kept.append(g)  # reached: kept for the review
                    out["kept"].append(g.id)
                else:
                    out["removed"].append(g.id)
                continue
            fresh = g.model_copy(update={"title": setstra_title(new), "target": new.target, "reps": new.reps, "by": new.by, "unit": "kg"})
            if fresh != g:
                out["changed"].append(g.id)
            kept.append(fresh)
        for new in wanted.values():
            if _dismissal(app, year, new.exercise, new.target, new.by, new.reps) in dismissed:
                continue  # 12.52: removed on Your year
            g = Goal(title=setstra_title(new), kind="lift", target=new.target, unit="kg", exercise=new.exercise, reps=new.reps,
                     by=new.by, from_app=app, category="fitness", notes=NOTES[app])  # type: ignore[arg-type]
            kept.append(g)
            out["added"].append(g.id)
        if kept != items:
            _save(year, kept)
    return out


def push_message(now: datetime) -> list[dict[str, Any]]:
    """One notification for each prompt: setting the year's goals, and reviewing them."""
    asked = prompt(now.date())
    if asked is None:
        return []
    if asked["kind"] == "review":
        return [{"key": f"goals:review:{asked['year']}", "topic": "brief", "title": f"Review your {asked['year']} goals",
                 "body": "See how the year went, and carry what you didn't finish into the next one.", "url": f"/year?review={asked['year']}", "urgency": "normal"}]
    ahead = bool(asked.get("ahead"))  # December, after the review: next year's goals
    return [{"key": f"goals:set:{asked['year']}", "topic": "brief", "title": f"Set your goals for {asked['year']}",
             "body": ("Your review's done. What do you want from next year? Health, fitness, career, development and the rest."
                      if ahead else "A few things to aim for this year. SirisOS tracks the running, CPD and journal ones for you."),
             "url": f"/year?goals={asked['year']}" if ahead else "/year", "urgency": "normal"}]
