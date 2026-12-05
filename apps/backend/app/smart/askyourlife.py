"""Ask your life (12.14): questions across every section, answered from your own numbers, with a chart.

    "How much did I spend on eating out in weeks I slept badly?"
    "Do I sleep less after drinking?"
    "How many steps a month this year?"
    "When did I last service the car?"

The day-by-day numbers are the ones Patterns uses (assist/patterns.py: Apple Health's metrics through SirisAI, the
calendar's busy minutes, spending, what was lifted, walks), plus spending by budget line and by shop. A question is
read by a few plain rules first; when they can't place it, SirisAI's model turns it into the same small query (what to
measure, which days to compare, by day, week or month, over how long). Nothing is made up: every answer says which
numbers it used and over how many days, and a question about something with no numbers says so.

Kinds of answer:
- **compare**: the average on the days (or weeks) when something was so, against the rest, as two bars;
- **total**: by week or month over the period, as bars, with the total;
- **last**: when something last happened, from the timeline (tasks, walks, trips, workouts, dinners, spending).
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import date, timedelta
from statistics import mean, median
from typing import Any

from app.hub import sirisai_api

MEASURES: list[tuple[re.Pattern[str], str, str, str]] = [  # (words, series, label, unit)
    (re.compile(r"\b(spen[dt]|spending|cost|money)\b", re.I), "spent", "spent", "$"),
    (re.compile(r"\b(sle[e]?pt?|sleep(ing)?)\b", re.I), "sleep_hours", "sleep", "h"),
    (re.compile(r"\bsteps?\b", re.I), "steps", "steps", ""),
    (re.compile(r"\bhrv|heart rate variability\b", re.I), "heart_rate_variability", "HRV", "ms"),
    (re.compile(r"\bresting heart\b", re.I), "resting_heart_rate", "resting heart rate", "bpm"),
    (re.compile(r"\b(lift(ed)?|volume)\b", re.I), "lifted_kg", "lifted", "kg"),
    (re.compile(r"\b(drink|drank|drinks|alcohol)\b", re.I), "alcohol_drinks", "drinks", ""),
    (re.compile(r"\b(coffee|caffeine)\b", re.I), "caffeine_mg", "caffeine", "mg"),
    (re.compile(r"\b(exercise|exercised)\b", re.I), "exercise_minutes", "exercise", "min"),
    (re.compile(r"\b(run|ran|running)\b", re.I), "running_km", "running", "km"),
    (re.compile(r"\b(busy|meetings?)\b", re.I), "busy_minutes", "meetings", "min"),
]
CONDITIONS: list[tuple[re.Pattern[str], str, str]] = [  # (words, series, side: low | high | any)
    (re.compile(r"slept (badly|poorly|little|less|short)|bad sleep|short nights?|didn'?t sleep", re.I), "sleep_hours", "low"),
    (re.compile(r"slept (well|more|long)|good sleep|good night'?s sleep|long nights?", re.I), "sleep_hours", "high"),
    (re.compile(r"\b(drank|drinking|after drinks?|had a drink)\b", re.I), "alcohol_drinks", "any"),
    (re.compile(r"\b(walked|went for a walk|hiked)\b", re.I), "walked", "any"),
    (re.compile(r"\b(worked out late|late workouts?|evening workouts?)\b", re.I), "late_workout", "any"),
    (re.compile(r"\b(was busy|busy (days?|weeks?)|lots of meetings)\b", re.I), "busy_minutes", "high"),
    (re.compile(r"\b(more coffee|lots of coffee|had coffee)\b", re.I), "caffeine_mg", "high"),
    (re.compile(r"\b(lots of steps|walked a lot|big days? on my feet)\b", re.I), "steps", "high"),
]
SPEND_WORDS = ("spend", "spent", "spending")
SPEND_STOP = {"in", "on", "during", "when", "after", "this", "last", "per", "a", "each", "over", "since", "by", "for", "the"}


def _spent_on(q: str) -> str | None:
    """"spent on eating out in weeks…" -> "eating out": the words after "spend on/at", up to a word like "in"."""
    words = q.lower().replace("?", " ").replace(".", " ").split()
    for i, w in enumerate(words[:-2]):
        if w in SPEND_WORDS and words[i + 1] in ("on", "at"):
            out = []
            for x in words[i + 2:]:
                if x in SPEND_STOP and out:
                    break
                if x not in SPEND_STOP:
                    out.append(x)
            return " ".join(out[:4]) or None
    return None


def _last_what(q: str) -> str | None:
    """"When did I last service the car?" -> "service the car"."""
    words = q.strip().rstrip("?").split()
    if len(words) > 4 and [w.lower() for w in words[:4]] == ["when", "did", "i", "last"]:
        return " ".join(words[4:])
    return None
NEXT_DAY = {"sleep_hours", "heart_rate_variability", "resting_heart_rate"}
LABELS = {m[1]: (m[2], m[3]) for m in MEASURES} | {"walked": ("walks", ""), "late_workout": ("late workouts", "")}


def _period(q: str) -> int:
    ql = q.lower()
    if "this year" in ql or "last year" in ql or "past year" in ql:
        return 365
    m = re.search(r"last (\d+) (day|week|month)s?", ql)
    if m:
        return int(m.group(1)) * {"day": 1, "week": 7, "month": 30}[m.group(2)]
    if "last month" in ql or "this month" in ql:
        return 31
    return 120


def _group(q: str) -> str:
    ql = q.lower()
    return "week" if re.search(r"\bweeks?\b|weekly", ql) else "month" if re.search(r"\bmonths?\b|monthly", ql) else "day"


def parse(question: str) -> dict[str, Any] | None:
    """The question as a query, by the rules; None when they can't place it."""
    q = question.strip()
    gym = _gym_parse(q)  # 12.15: SirisGym's lifts, sets and muscles
    if gym:
        return gym
    what = _last_what(q)
    if what:
        lead = {"go", "to", "do", "have", "get", "got", "had", "went", "visit", "visited"}
        words = what.split()
        while len(words) > 1 and words[0].lower() in lead:
            words = words[1:]
        return {"kind": "last", "what": " ".join(words)}
    rest = q
    cond = None
    for pattern, series, side in CONDITIONS:
        hit = pattern.search(q)
        if hit:
            cond = {"series": series, "side": side}
            rest = q[:hit.start()] + q[hit.end():]
            break
    measure = None
    for pattern, series, _, _ in MEASURES:
        if pattern.search(rest) and (cond is None or series != cond["series"]):
            measure = series
            break
    if measure is None:
        return None
    target = _spent_on(q) if measure == "spent" else None
    kind = "compare" if cond else "total"
    return {"kind": kind, "measure": measure, "on": target, "condition": cond, "group": _group(q), "days": _period(q)}


async def _llm_parse(hub: Any, question: str) -> dict[str, Any] | None:
    """SirisAI's model turns the question into the same query, from the measures and conditions there are."""
    measures = sorted({m[1] for m in MEASURES} | {"walked", "late_workout"})
    prompt = ("Turn the question into JSON for a query over the person's own daily numbers. Measures: " + ", ".join(measures)
              + '. Reply with only JSON: {"kind": "compare"|"total"|"last", "measure": one of the measures (not for last), '
              '"on": a budget category or shop for spending, or null, "condition": {"series": a measure, "side": "low"|"high"|"any"} or null, '
              '"group": "day"|"week"|"month", "days": how far back (7 to 400), "what": for last, what to look for}. '
              f"Question: {question}")
    try:
        out = await sirisai_api.post(hub, "/siris/hub/v1/llm/complete", json={"prompt": prompt, "task": "ask-your-life", "role": "fast"}, timeout=30.0)
    except sirisai_api.SirisAIError:
        return None
    text = (out or {}).get("text") or ""
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    try:
        spec = json.loads(m.group(0))
    except ValueError:
        return None
    if spec.get("kind") == "last" and spec.get("what"):
        return {"kind": "last", "what": str(spec["what"])[:80]}
    if spec.get("measure") not in measures:
        return None
    cond = spec.get("condition") if isinstance(spec.get("condition"), dict) else None
    if cond and (cond.get("series") not in measures or cond.get("side") not in ("low", "high", "any")):
        cond = None
    return {"kind": "compare" if cond else "total", "measure": spec["measure"], "on": spec.get("on") or None, "condition": cond,
            "group": spec.get("group") if spec.get("group") in ("day", "week", "month") else "day",
            "days": max(7, min(int(spec.get("days") or 120), 400))}


def _bucket(day: str, group: str) -> str:
    d = date.fromisoformat(day)
    if group == "week":
        return (d - timedelta(days=d.weekday())).isoformat()
    if group == "month":
        return day[:7]
    return day


def spending_on(target: str, days: list[str]) -> tuple[dict[str, float], str] | None:
    """Spending by day on a budget line ("eating out") or at a shop ("bunnings")."""
    from app.budget import actuals

    doc = actuals.load()
    lines = {l["id"]: (l.get("name") or "") for l in actuals._lines()}  # noqa: SLF001
    t = target.lower().strip()
    line_ids = {i for i, n in lines.items() if t in n.lower() or n.lower() in t}
    first = days[0]
    out = {d: 0.0 for d in days}
    hits = 0
    for tx in doc.get("transactions") or []:
        if tx["amount"] >= 0 or tx.get("ignored") or tx["date"] not in out:
            continue
        if (line_ids and tx.get("line_id") in line_ids) or (not line_ids and t in tx["description"].lower()):
            out[tx["date"]] += -tx["amount"]
            hits += 1
    if not hits and not any(tx["date"] >= first for tx in doc.get("transactions") or []):
        return None
    label = next((lines[i] for i in line_ids), target)
    return out, label


async def answer(hub: Any, question: str, today: date) -> dict[str, Any]:
    spec = parse(question) or await _llm_parse(hub, question)
    if spec is None:
        return {"answer": "I couldn't tell what to measure. Try: \"How much did I spend on eating out in weeks I slept badly?\", "
                          "\"Do I sleep less after drinking?\", \"Steps by month this year\", or \"When did I last service the car?\"",
                "chart": None, "spec": None}
    if spec["kind"] == "last":
        return _last(spec, today)
    if spec["kind"] in ("lift_on", "muscle_sets", "lift_trend"):
        return _gym_answer(spec, today)
    from app.assist import patterns

    old = patterns.DAYS
    patterns.DAYS = spec["days"]
    try:
        series, days = await patterns._series(hub, today)  # noqa: SLF001
    finally:
        patterns.DAYS = old
    name, unit = LABELS.get(spec["measure"], (spec["measure"], ""))
    values = series.get(spec["measure"])
    if spec["measure"] == "spent" and spec.get("on"):
        found = spending_on(spec["on"], days)
        if found:
            values, name = found[0], f"spent on {found[1]}"
    if not values:
        return {"answer": f"There are no {name} numbers to go on yet.", "chart": None, "spec": spec}
    group = spec["group"]
    if spec["kind"] == "total" and group == "day" and spec["days"] > 45:
        group = "week" if spec["days"] <= 120 else "month"
    buckets: dict[str, list[float]] = defaultdict(list)
    for d in days:
        if d in values:
            buckets[_bucket(d, group)].append(values[d])
    agg = sum if spec["measure"] in ("spent", "steps", "running_km", "exercise_minutes", "lifted_kg", "alcohol_drinks", "busy_minutes", "walked") or group == "day" else mean
    per = {b: agg(xs) for b, xs in buckets.items() if xs}
    fmt = (lambda v: f"${v:,.0f}") if unit == "$" else (lambda v: f"{v:,.1f} {unit}".strip() if unit in ("h", "km") else f"{v:,.0f} {unit}".strip())
    span = f"over the last {spec['days']} days"
    if spec["kind"] == "compare":
        cond = spec["condition"]
        cvals = series.get(cond["series"]) or {}
        # A night's sleep or the next morning's HRV follows the day before: compare it with that day.
        lag = 1 if group == "day" and spec["measure"] in NEXT_DAY else 0
        cb: dict[str, list[float]] = defaultdict(list)
        for d in days:
            src = (date.fromisoformat(d) - timedelta(days=lag)).isoformat()
            if src in cvals:
                cb[_bucket(d, group)].append(cvals[src])
        cper = {b: mean(xs) for b, xs in cb.items() if xs}
        common = [b for b in per if b in cper]
        if len(common) < 4:
            return {"answer": f"Not enough {LABELS.get(cond['series'], (cond['series'], ''))[0]} numbers alongside {name} {span} to compare.", "chart": None, "spec": spec}
        if cond["side"] == "any":
            yes = [b for b in common if cper[b] > 0]
        else:
            mid = median(cper[b] for b in common)
            yes = [b for b in common if (cper[b] < mid if cond["side"] == "low" else cper[b] > mid)]
        no = [b for b in common if b not in yes]
        if not yes or not no:
            return {"answer": f"Every {group} {span} was the same that way, so there's nothing to compare.", "chart": None, "spec": spec}
        a, b = mean(per[x] for x in yes), mean(per[x] for x in no)
        cname = _cond_words(cond, group)
        diff = (a - b) / b * 100 if b else None
        text = (f"In {group}s {cname}, {name} averaged {fmt(a)} a {group}, against {fmt(b)} in the others"
                + (f" ({abs(diff):.0f}% {'more' if diff > 0 else 'less'})" if diff is not None and abs(diff) >= 1 else "")
                + f". {len(yes)} {group}s against {len(no)}, {span}. A difference like this can be chance; Patterns says when one holds up.")
        return {"answer": text, "chart": {"type": "bar", "points": [{"label": cname.capitalize(), "value": round(a, 2)}, {"label": "Others", "value": round(b, 2)}], "unit": unit},
                "spec": spec}
    total = sum(values[d] for d in days if d in values)
    text = (f"{name.capitalize()}: {fmt(total)} in total {span}, about {fmt(total / max(len(per), 1))} a {group}." if agg is not mean
            else f"{name.capitalize()} averaged {fmt(mean(values[d] for d in days if d in values))} a day {span}.")
    points = [{"label": k, "value": round(v, 2)} for k, v in sorted(per.items())]
    return {"answer": text, "chart": {"type": "bar" if len(points) <= 16 else "line", "points": points, "unit": unit}, "spec": spec}


def _cond_words(cond: dict[str, Any], group: str) -> str:
    words = {("sleep_hours", "low"): "you slept less", ("sleep_hours", "high"): "you slept more", ("alcohol_drinks", "any"): "you drank",
             ("walked", "any"): "you went for a walk", ("late_workout", "any"): "you worked out late", ("busy_minutes", "high"): "you were busier",
             ("caffeine_mg", "high"): "you had more coffee", ("steps", "high"): "you were on your feet more"}
    return "when " + words.get((cond["series"], cond["side"]), f"{cond['series']} was {cond['side']}")


def _last(spec: dict[str, Any], today: date) -> dict[str, Any]:
    from app import timeline

    what = spec["what"]
    words = [w for w in re.findall(r"[a-z]+", what.lower()) if len(w) > 2 and w not in {"the", "my", "and"}]
    found = None
    for w in sorted(words, key=len, reverse=True):
        found = timeline.search(w, today, days=400, include_private=False)["last"]
        if found:
            break
    try:  # 12.18: places you've been, the bank's cafés and restaurants, and trips
        from app.everyday import places

        spot = places.last_time(what, today)
    except Exception:  # noqa: BLE001
        spot = None
    if spot and spot.get("day") and (not found or spot["day"] >= found["day"]):
        when = date.fromisoformat(spot["day"])
        ago = (today - when).days
        return {"answer": f"{when:%A %-d %B %Y} ({ago} day{'s' if ago != 1 else ''} ago): {spot['what']} ({spot['how']}).", "chart": None, "spec": spec,
                "place": spot}
    if not found:
        return {"answer": f"I couldn't find when you last {what} in the last 400 days (tasks, walks, trips, workouts, dinners and spending).",
                "chart": None, "spec": spec}
    when = date.fromisoformat(found["day"])
    ago = (today - when).days
    return {"answer": f"{when:%A %-d %B %Y} ({ago} day{'s' if ago != 1 else ''} ago): {found['title']}" + (f", {found['detail']}" if found.get("detail") else "") + ".",
            "chart": None, "spec": spec, "event": found}


# -- 12.15: SirisGym ---------------------------------------------------------------------------------------------------------

MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]
LIFT_WORDS = {"bench": "bench-press", "squat": "back-squat", "deadlift": "deadlift", "dead lift": "deadlift", "overhead press": "overhead-press",
              "ohp": "overhead-press", "row": "barbell-row", "pull up": "pull-up", "pull-up": "pull-up", "chin up": "chin-up"}


def _lift_in(q: str) -> str | None:
    from app.gym import service, store

    low = q.lower()
    names = service.exercises(store.load())
    by_name = sorted(((v["name"].lower(), k) for k, v in names.items()), key=lambda x: -len(x[0]))
    hit = next((k for n, k in by_name if n in low), None)
    if hit:
        return hit
    return next((k for w, k in sorted(LIFT_WORDS.items(), key=lambda x: -len(x[0])) if w in low and k in names), None)


def _gym_parse(q: str) -> dict[str, Any] | None:
    low = q.lower()
    words = low.replace("?", " ").split()
    if "sets" in words and ("muscle" in low or "muscles" in low):
        return {"kind": "muscle_sets", "group": _group(q) if _group(q) != "day" else "month", "days": _period(q)}
    lift = _lift_in(q)
    if not lift:
        return None
    month = next((i + 1 for i, m in enumerate(MONTHS) if m in words or m[:3] in words), None)
    if low.startswith("what did i") or month:
        return {"kind": "lift_on", "lift": lift, "month": month, "last_year": "last year" in low}
    return {"kind": "lift_trend", "lift": lift, "days": _period(q) if _period(q) != 120 else 365}


def _gym_answer(spec: dict[str, Any], today: date) -> dict[str, Any]:
    from app.gym import service, store

    doc = store.load()
    names = service.exercises(doc)
    if spec["kind"] == "muscle_sets":
        since = (today - timedelta(days=spec["days"])).isoformat()
        sets: dict[str, float] = defaultdict(float)
        for s in store.counted(doc):
            if service.day_of(s.started_at) < since:
                continue
            for e in s.entries:
                m = (names.get(e.exercise) or {}).get("primary")
                if m:
                    sets[m] += len(service.working(e.sets))
        if not sets:
            return {"answer": f"No workouts in the last {spec['days']} days.", "chart": None, "spec": spec}
        months = max(spec["days"] / 30.4, 1)
        top = sorted(sets.items(), key=lambda x: -x[1])
        return {"answer": f"Working sets for each muscle over the last {spec['days']} days, about {sum(sets.values()) / months:.0f} a month in all. "
                          f"Most: {top[0][0]} ({top[0][1]:.0f}); least: {top[-1][0]} ({top[-1][1]:.0f}).",
                "chart": {"type": "bar", "points": [{"label": m.capitalize(), "value": round(v / months, 1)} for m, v in top], "unit": "sets a month"}, "spec": spec}
    lift = spec["lift"]
    name = names.get(lift, {}).get("name", lift)
    rows = service.history(doc, lift)
    if not rows:
        return {"answer": f"You haven't done {name} in SirisGym yet.", "chart": None, "spec": spec}
    if spec["kind"] == "lift_on":
        month = spec.get("month")
        if month:
            year = today.year - 1 if spec.get("last_year") or month > today.month else today.year
            pick = [r for r in rows if r["date"][:7] == f"{year:04d}-{month:02d}"]
            when = f"{MONTHS[month - 1].capitalize()} {year}"
        else:
            pick, when = rows[-1:], "last time"
        if not pick:
            return {"answer": f"No {name} in {when}.", "chart": None, "spec": spec}
        best = max(pick, key=lambda r: r["e1rm"] or 0)
        b = best["best"]
        return {"answer": f"{name} in {when}: best set {b.get('weight') or 0:g} kg × {b.get('reps') or 0} on {date.fromisoformat(best['date']):%-d %b}"
                          + (f" (estimated 1RM {best['e1rm']:g})" if best["e1rm"] else "") + f", over {len(pick)} workout{'s' if len(pick) != 1 else ''}.",
                "chart": {"type": "bar", "points": [{"label": r["date"], "value": r["e1rm"] or 0} for r in pick], "unit": "kg"}, "spec": spec}
    since = (today - timedelta(days=spec["days"])).isoformat()
    by: dict[str, float] = {}
    for r in rows:
        if r["e1rm"] and r["date"] >= since:
            k = r["date"][:7]
            by[k] = max(by.get(k, 0), r["e1rm"])
    if not by:
        return {"answer": f"No {name} in the last {spec['days']} days.", "chart": None, "spec": spec}
    first, last = by[min(by)], by[max(by)]
    return {"answer": f"{name}: best estimated 1RM by month over the last {spec['days']} days, from {first:g} to {last:g} kg"
                      + (f" ({last - first:+g})." if last != first else "."),
            "chart": {"type": "bar", "points": [{"label": k, "value": round(v, 1)} for k, v in sorted(by.items())], "unit": "kg"}, "spec": spec}
