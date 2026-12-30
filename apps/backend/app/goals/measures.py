"""Ways to track a goal that SirisAI makes up (12.48), beside the fixed ones (running km, CPD hours, sleep...).

A measure is built from a few pieces, so SirisAI can describe a new one and SirisOS can count it:

- `entry`: "day" (a day it happened: you tick it, or it's found in Apple Health or the gym) or "amount" (a number you
  add, e.g. pages, dollars);
- `per`: "year" (a running total for the year) or "week" / "month" (a running average: the total so far over the weeks
  or months gone, so a short week is made up by a long one and nothing fails on one bad week);
  12.79.0: or "share", the percentage of days (or nights) gone that it happened;
- `direction`: "at_least" (meditate at least 5 days a week) or "at_most" (no more than 2 drinking days a week);
- `source` for days: "manual" (ticked on Your year), "mindful" (mindful minutes in Apple Health, or SirisOS's breathing
  tools), "gym" (a SirisGym workout), "run" (a run in Apple Health). Ticks by hand count on top of any source.

A new measure is saved once (`_measures` in goals.json) and offered in "How it's tracked" from then on.

`suggest(title)` says how a goal could be tracked: the measure (one of the fixed kinds, a saved measure, or a new one),
a target and a category. It reads the goal's own words first ("at least 5 days per week on average", "run 1000 km",
"read 12 books"); anything else goes to SirisAI's model, whose answer is checked before it's offered.
"""

from __future__ import annotations

import json
import re
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError, model_validator

from app import quiet

Entry = Literal["day", "amount"]
Per = Literal["year", "week", "month", "share"]
Direction = Literal["at_least", "at_most"]
Source = Literal["manual", "mindful", "gym", "run", "brushing"]
HEALTH_SOURCES = ("mindful", "run", "brushing")  # found in SirisAI's health by day

SOURCE_LABEL = {"manual": "you tick the days", "mindful": "mindful minutes from Apple Health, or a breathing session",
                "gym": "days with a SETSTRA workout", "run": "days with a run in Apple Health",
                "brushing": "an electric toothbrush at night, from Apple Health"}


class MeasureSpec(BaseModel):
    """A way of tracking, as SirisAI (or you) describes it."""
    entry: Entry = "day"
    per: Per = "week"
    direction: Direction = "at_least"
    source: Source = "manual"
    unit: str = Field(default="", max_length=30)  # "days a week"; filled in when empty
    label: str = Field(default="", max_length=90)  # what "How it's tracked" says; filled in when empty


    @model_validator(mode="after")
    def _share_is_of_days(self) -> MeasureSpec:
        if self.per == "share" and self.entry != "day":
            raise ValueError("A share is of days, not amounts.")
        return self


def each(spec: MeasureSpec) -> str:
    """What's counted, one at a time: a night for something done at night."""
    return "night" if spec.source == "brushing" else "day"


class Measure(MeasureSpec):
    id: str = Field(min_length=1, max_length=60)
    by: Literal["sirisai", "you"] = "sirisai"


def _per_word(per: str) -> str:
    return {"week": "a week", "month": "a month", "year": "this year"}[per]


def finish(spec: MeasureSpec) -> MeasureSpec:
    """Fill in its unit and label from its pieces."""
    unit = "%" if spec.per == "share" else spec.unit.strip() or (f"days {_per_word(spec.per)}" if spec.entry == "day" and spec.per != "year"
                                 else "days" if spec.entry == "day" else "")
    if spec.label.strip():
        label = spec.label.strip()
    else:
        what = f"{each(spec).capitalize()}s" if spec.entry == "day" else (spec.unit.strip().capitalize() or "An amount")
        how = {"week": f"{_per_word('week')}, on average", "month": f"{_per_word('month')}, on average", "year": "in the year", "share": "as a share of the year"}[spec.per]
        limit = "at most, " if spec.direction == "at_most" else ""
        label = f"{what} {limit}{how}"
        if spec.entry == "day":
            label += f" ({SOURCE_LABEL[spec.source]})"
    return spec.model_copy(update={"unit": unit[:30], "label": label[:90]})


def measure_id(spec: MeasureSpec) -> str:
    unit = re.sub(r"[^a-z0-9]+", "-", spec.unit.casefold()).strip("-")[:20] if spec.entry == "amount" else ""
    parts = [spec.entry, spec.per, "max" if spec.direction == "at_most" else "", spec.source if spec.entry == "day" else unit]
    return "-".join(p for p in parts if p)[:60]


def same(a: MeasureSpec, b: MeasureSpec) -> bool:
    return measure_id(a) == measure_id(b)


# -- counting ---------------------------------------------------------------------------------------------------------

def days_from(source: str, year: int, upto: date, health_days: list[dict[str, Any]] | None) -> set[str]:
    """The days in `year` up to `upto` that a source says it happened."""
    first, last = date(year, 1, 1).isoformat(), upto.isoformat()
    inside = lambda iso: bool(iso) and first <= iso[:10] <= last  # noqa: E731
    found: set[str] = set()
    if source == "mindful":
        found = {str(d.get("date")) for d in health_days or [] if ((d.get("metrics") or {}).get("mindful_minutes") or 0) >= 1}
        try:
            from app.mind import service as mind

            found |= {s["at"][:10] for s in mind.load().get("sessions", []) if s.get("seconds", 0) >= 60}
        except Exception:  # noqa: BLE001 - the breathing tools are a bonus
            quiet.note()
            pass
    elif source == "brushing":
        # SirisAI keeps 1 on the day the evening began; one after midnight is already the night before's.
        found = {str(d.get("date")) for d in health_days or [] if ((d.get("metrics") or {}).get("brushed_night") or 0) >= 1}
    elif source == "run":
        found = {str(d.get("date")) for d in health_days or [] if ((d.get("metrics") or {}).get("running_km") or 0) > 0}
    elif source == "gym":
        try:
            from app.gym import store as gym_store

            found = {s.started_at[:10] for s in gym_store.counted(gym_store.load())}
        except Exception:  # noqa: BLE001
            quiet.note()
            found = set()
    return {d[:10] for d in found if inside(d)}


def progress(m: MeasureSpec, log: dict[str, float], year: int, today: date, start: date | None = None,
             health_days: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Where a goal on this measure stands: `value` (the total, or the running average), and the total behind it.

    The average runs over the days gone since the start (1 January, or the day the goal was added if later), counting
    today only once it's happened, so a morning without a tick doesn't drag it down."""
    begin = max(date(year, 1, 1), start or date(year, 1, 1))
    end = min(today, date(year, 12, 31))
    if end < begin:
        return {"value": None, "total": 0.0, "days": 0}
    inside = {d: float(v) for d, v in (log or {}).items() if begin.isoformat() <= d[:10] <= end.isoformat() and v}
    if m.entry == "day":
        days = {d for d in inside} | days_from(m.source, year, end, health_days)
        days = {d for d in days if d >= begin.isoformat()}
        total = float(len(days))
        happened_today = end.isoformat() in days
    else:
        total = round(sum(inside.values()), 2)
        happened_today = end.isoformat() in inside
    if m.per == "year":
        return {"value": total, "total": total, "days": (end - begin).days + 1}
    gone = (end - begin).days + (1 if happened_today or end < today else 0)
    if m.per == "share" and gone < 1:
        return {"value": None, "total": 0.0, "days": 0}  # 1 January, before its night: nothing to judge yet
    gone = max(1, gone)
    if m.per == "share":
        return {"value": round(total / gone * 100, 1), "total": total, "days": gone}
    scale = 7 if m.per == "week" else 365.25 / 12
    return {"value": round(total / gone * scale, 1), "total": total, "days": gone}


def state(m: MeasureSpec, value: float | None, target: float | None, year: int, today: date, through: float) -> tuple[int | None, str]:
    """(percent, state). An average is on track while it's where it should be, and done once the year is over with it
    there; a total for the year goes by its pace, like any other."""
    if value is None or not target:
        return None, "unknown"
    over = today > date(year, 12, 31)
    if m.direction == "at_most":
        pct = 100 if value <= target else max(0, round(target / value * 100))
        ok = value <= target
        return pct, ("done" if over and ok else "on_track" if ok else "behind")
    pct = min(100, round(value / target * 100))
    if m.per != "year":
        return pct, ("done" if over and pct >= 100 else "on_track" if pct >= 100 else "behind")
    if pct >= 100:
        return pct, "done"
    return pct, ("on_track" if pct >= through * 100 - 5 else "behind")


def this_week_need(m: MeasureSpec, total: float, gone: int, target: float) -> int | None:
    """Days this week that bring a weekly average, or a share, back to its target (None when it isn't one of those)."""
    if m.entry != "day" or m.per not in ("week", "share") or m.direction != "at_least":
        return None
    need = (target / 100 * (gone + 7) if m.per == "share" else target * (gone + 7) / 7) - total
    need = round(need, 6)
    return int(max(0, min(7, -(-need // 1))))


# -- suggesting -------------------------------------------------------------------------------------------------------

class Suggestion(BaseModel):
    kind: str  # a fixed kind ("running_km", "count", "done"...) or "measure"
    measure: str | None = None  # a saved measure's id
    new_measure: MeasureSpec | None = None  # one to save when the goal is added
    target: float | None = None
    unit: str = ""
    category: str = "personal"
    why: str = ""
    by: Literal["sirisai", "words"] = "words"


_NUM = r"(\d+(?:\.\d+)?)"
_AT_MOST = re.compile(r"\b(at most|no more than|max(?:imum)?(?: of)?|under|fewer than|less than|only)\b", re.I)
_PER = re.compile(_NUM + r"\s*(?:[a-z-]+\s+){0,2}?(?:days?|times?|sessions?|x)\s*(?:a|per|each|every|/|in a)\s*(week|wk|month)", re.I)


_SHARE = re.compile(_NUM + r"\s*(?:%|per ?cent)\s*(?:of\s+)?(?:(?:the|my|all)\s+)*(?:days|nights|mornings|evenings)\b", re.I)


def _source_for(text: str) -> str:
    t = text.casefold()
    if re.search(r"\b(teeth|tooth)", t):
        return "brushing"
    if re.search(r"meditat|mindful|breath", t):
        return "mindful"
    if re.search(r"\b(gym|workout|weights|lift|strength|train)", t):
        return "gym"
    if re.search(r"\b(run|running|jog)", t):
        return "run"
    return "manual"


def from_words(title: str, saved: list[Measure], guess_category: Any) -> Suggestion | None:
    """What the goal's own words say, when they're clear enough. None: ask SirisAI."""
    text = title.strip()
    cat = guess_category(text, "done")
    if m := _PER.search(text):
        per = "week" if m.group(2).lower().startswith("w") else "month"
        spec = finish(MeasureSpec(entry="day", per=per, direction="at_most" if _AT_MOST.search(text) else "at_least",  # type: ignore[arg-type]
                                  source=_source_for(text)))  # type: ignore[arg-type]
        have = next((s for s in saved if same(s, spec)), None)
        avg = "a running average, so a short week is made up by a longer one"
        return Suggestion(kind="measure", measure=have.id if have else None, new_measure=None if have else spec,
                          target=float(m.group(1)), unit=spec.unit, category=cat,
                          why=f"Counted as {spec.unit} on {avg}" + ("" if spec.source == "manual" else f", from {SOURCE_LABEL[spec.source]}") + ".")
    if (m := _SHARE.search(text)) and 0 < float(m.group(1)) <= 100:  # "at least 80% of nights"
        spec = finish(MeasureSpec(entry="day", per="share", direction="at_most" if _AT_MOST.search(text) else "at_least",
                                  source=_source_for(text)))  # type: ignore[arg-type]
        have = next((s for s in saved if same(s, spec)), None)
        return Suggestion(kind="measure", measure=have.id if have else None, new_measure=None if have else spec,
                          target=float(m.group(1)), unit=spec.unit, category=cat,
                          why=f"Counted as the share of {each(spec)}s so far" + ("" if spec.source == "manual" else f", from {SOURCE_LABEL[spec.source]}") + ".")
    low = text.casefold()
    if (m := re.search(_NUM + r"\s*(?:km|kilomet)", low)) and re.search(r"\b(run|running|jog)", low):
        return Suggestion(kind="running_km", target=float(m.group(1)), unit="km", category="fitness", why="Counted for you from Apple Health.")
    if (m := re.search(_NUM + r"\s*(?:h|hrs?|hours?)\b.*\bcpd|\bcpd\b.*?" + _NUM, low)):
        n = next(g for g in m.groups() if g)
        return Suggestion(kind="cpd_hours", target=float(n), unit="h", category="career", why="Counted for you from Career's CPD log.")
    if (m := re.search(r"sleep\D*" + _NUM + r"\s*(?:h|hrs?|hours?)", low)):
        return Suggestion(kind="sleep_avg_h", target=float(m.group(1)), unit="h", category="health", why="The average night from Apple Health.")
    if re.search(r"\b(mood|state of mind)\b", low) and (m := re.search(r"\b(slightly |very )?pleasant\b", low)):
        band = {"slightly ": 0.143, "": 0.43, "very ": 0.715}[m.group(1) or ""]  # where Apple's bands start (mind.word)
        return Suggestion(kind="mood_avg", target=band, category="health", why="The year's average State of Mind from Apple Health.")
    if (m := re.search(r"journal\D*" + _NUM + r"\s*days", low)):
        return Suggestion(kind="journal_days", target=float(m.group(1)), unit="days", category="personal", why="Counted from the journal.")
    if (m := re.search(r"\b(?:read|finish|complete|do|visit|write|cook|watch|hike|climb|plant)\s+" + _NUM + r"\s+([a-z][a-z-]{1,20})", low)):
        return Suggestion(kind="count", target=float(m.group(1)), unit=m.group(2), category=cat, why=f"A number you add to as you go: {m.group(2)}.")
    return None


PROMPT = """You help set up a personal yearly goal in SirisOS. Decide how it should be tracked. Reply with JSON only.

Goal: {title!r}

Fixed ways (use one if it fits): running_km (km run, from Apple Health), cpd_hours (CPD hours logged), journal_days
(days journalled), tasks_done, sleep_avg_h (hours asleep a night on average), rested_avg (% rested on average),
mood_avg (average mood, Apple's State of Mind; target 0.143 for Slightly pleasant, 0.43 Pleasant, 0.715 Very pleasant),
count (a number the person adds to, with a unit, e.g. 12 books), done (done or not, e.g. "Get chartered").

Or a new way, built from: entry "day" (a day it happened) or "amount" (a number added); per "year" (total for the year),
"week" or "month" (a running average), or "share" (the percentage of days it happened, target in %); direction "at_least" or "at_most"; source for days: "manual", "mindful"
(meditation, from Apple Health), "gym" (SETSTRA workouts), "run" or "brushing" (electric toothbrush at night, from Apple Health); and a unit (e.g. "days a week", "pages").

Categories: health, fitness, career, development, finance, relationships, personal.

Reply as {{"kind": "<fixed way or measure>", "measure": {{"entry": "...", "per": "...", "direction": "...",
"source": "...", "unit": "..."}} or null, "target": <number or null>, "unit": "<unit>", "category": "<category>",
"why": "<one short sentence>"}}"""

FIXED = {"running_km", "cpd_hours", "journal_days", "tasks_done", "chartered_ready", "sleep_avg_h", "rested_avg", "mood_avg", "count", "done"}
CATS = {"health", "fitness", "career", "development", "finance", "relationships", "personal"}


def from_model(text: str | None, title: str, saved: list[Measure], guess_category: Any) -> Suggestion | None:
    """SirisAI's answer, checked: a known way of tracking, a sane target and category, or nothing."""
    if not text:
        return None
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    try:
        raw = json.loads(m.group(0))
    except ValueError:
        return None
    if not isinstance(raw, dict):
        return None
    kind = str(raw.get("kind") or "")
    category = str(raw.get("category") or "")
    category = category if category in CATS else guess_category(title, kind if kind in FIXED else "done")
    target = raw.get("target")
    target = float(target) if isinstance(target, (int, float)) and 0 < target <= 1_000_000 else None
    why = str(raw.get("why") or "")[:200]
    unit = str(raw.get("unit") or "")[:20]
    if kind in FIXED:
        if kind != "done" and target is None:
            return None
        return Suggestion(kind=kind, target=None if kind == "done" else target, unit=unit if kind == "count" else "",
                          category=category, why=why, by="sirisai")
    if isinstance(raw.get("measure"), dict) or kind == "measure":
        try:
            spec = finish(MeasureSpec.model_validate({k: v for k, v in (raw.get("measure") or {}).items() if v is not None}))
        except ValidationError:
            return None
        if target is None or (spec.per == "share" and target > 100):
            return None
        have = next((s for s in saved if same(s, spec)), None)
        return Suggestion(kind="measure", measure=have.id if have else None, new_measure=None if have else spec,
                          target=target, unit=spec.unit, category=category, why=why, by="sirisai")
    return None


async def suggest(hub: Any, title: str, saved: list[Measure], guess_category: Any) -> Suggestion:
    """How a goal could be tracked: from its words when they're clear, else from SirisAI, else done-or-not."""
    found = from_words(title, saved, guess_category)
    if found:
        return found
    from app.everyday.common import llm

    answer = await llm(hub, PROMPT.format(title=title[:200]), task="goal-measure", timeout=30.0)
    return from_model(answer, title, saved, guess_category) or Suggestion(
        kind="done", category=guess_category(title, "done"), why="Ticked off when it's done.")


def start_of(created: str | None) -> date | None:
    try:
        return date.fromisoformat(created[:10]) if created else None
    except ValueError:
        return None
