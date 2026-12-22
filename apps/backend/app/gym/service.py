"""Gym logic (6.5): one-rep max, records, the last time you did something,
what to lift next, plates, and the week's volume by muscle.

- **Estimated 1RM**: Epley, weight × (1 + reps / 30); a single is itself.
  Only sets of 12 reps or fewer count, where the estimate holds.
- **Records** per exercise: heaviest weight, best estimated 1RM, the heaviest
  for 1, 3, 5 and 10 reps, the most reps in a set, and the biggest session
  (volume = weight × reps over the working sets). A finished session says
  which records it set.
- **What next** for a routine's exercise: the last session's working sets;
  if every one reached the top of the rep range, add the increment (2.5 kg),
  otherwise the same weight again.
- **Plates**: per side, largest first, from the plates you have.

6.7:
- **Progression** per routine exercise: double (above), linear (add the
  increment every session you hit the reps; two misses in a row, back off
  10%), or percent (a share of your training max, 90% of your best estimated
  1RM in the last 90 days, one share per set).
- **Effort**: when every set hit the top and felt easy (average RPE 7 or
  less), add twice the increment; a miss that was a grind (RPE 9.5+) says so.
  Last time's note for the exercise comes back with the suggestion.
- **What the gym has**: a suggested weight is rounded to what the current
  gym can load: plates on the bar, the dumbbells on its rack, its machine
  stack step.
- **Warm-ups**: the empty bar for 10, then steps of the working weight
  (40% × 5, 60% × 3, 80% × 2 by default), each loadable.
- **Volume by muscle**: working sets this week, a set counting fully for the
  exercise's main muscle and half for each helper.
"""

from __future__ import annotations

import re

from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from bisect import bisect_left
from functools import lru_cache
from typing import Any

from app.gym import library
from app.gym.store import EntryLog, GymDoc, PlanExercise, Session, SetLog, counted, held

REP_MAXES = (1, 3, 5, 8, 10, 12)  # 12.15: 8 and 12 too


_ASSISTED = re.compile(r"\bassist(ed|ance)?\b", re.I)
_PER_SIDE = re.compile(r"single[- ]?(arm|leg|hand)|one[- ]?(arm|leg|hand)|unilateral|split squat|bulgarian|pistol|"
                       r"concentration curl|step[- ]?ups?\b|lunge|kneeling .*single|\bsingle\b", re.I)


@lru_cache(maxsize=4096)
def guess_loading(name: str) -> tuple[bool, bool]:
    """(assisted, per side) from an exercise's name (9.6): "Assisted Pull-Up", "Single Arm Cable Row"."""
    return bool(_ASSISTED.search(name)), bool(_PER_SIDE.search(name))


def loading(doc: GymDoc, exercise_id: str, name: str) -> dict[str, bool]:
    assisted, per_side = guess_loading(name or exercise_id)
    return {"assisted": assisted, "per_side": per_side, **(doc.loading.get(exercise_id) or {})}


def exercises(doc: GymDoc) -> dict[str, dict[str, Any]]:
    out = {**library.BUILTIN, **{e.id: e.model_dump() for e in doc.exercises}}
    return {k: {**v, **loading(doc, k, v.get("name", k))} for k, v in out.items()}


def bodyweight_for(doc: GymDoc, s: Session | None) -> float | None:
    return (s.bodyweight if s else None) or doc.settings.bodyweight_kg or None


def load(weight: float | None, assisted: bool, bw: float | None) -> float | None:
    """What you actually lifted (9.6): on an assisted machine, your bodyweight less the help."""
    if not assisted:
        return weight
    return round(max(0.0, bw - (weight or 0)), 1) if bw else None


def easier(doc: GymDoc, exercise: str, weight: float, factor: float) -> float:
    """A weight `factor` as hard (0.9 = 10% easier). On an assisted exercise that's more help, not less weight."""
    if not (exercises(doc).get(exercise) or {}).get("assisted"):
        return weight * factor
    bw = doc.settings.bodyweight_kg
    return bw - (bw - weight) * factor if bw and bw > weight else weight / factor


def e1rm(weight: float | None, reps: int | None) -> float | None:
    if not weight or not reps or reps > 12:
        return None
    return round(weight if reps == 1 else weight * (1 + reps / 30), 1)


def working(sets: list[SetLog]) -> list[SetLog]:
    return [s for s in sets if s.done and s.type != "warmup"]


def volume(sets: list[SetLog]) -> float:
    return round(sum((s.weight or 0) * (s.reps or 0) for s in working(sets)), 1)


def entry_volume(doc: GymDoc, s: Session, e: EntryLog, info: dict[str, Any] | None = None) -> float:
    """An exercise's volume in a workout (8.8): a bodyweight exercise counts your bodyweight plus any added weight,
    so pull-ups and dips aren't 0 kg. Bodyweight is the session's own, else the latest from Apple Health.
    9.6: an assisted one counts bodyweight less the help, and a per-side one counts both sides."""
    info = info if info is not None else (exercises(doc).get(e.exercise) or {})
    sides = 2 if info.get("per_side") else 1
    if info.get("assisted"):
        bw = bodyweight_for(doc, s)
        return round(sides * sum((load(x.weight, True, bw) or 0) * (x.reps or 0) for x in working(e.sets)), 1)
    if info.get("kind") == "bodyweight":
        bw = s.bodyweight or doc.settings.bodyweight_kg or 0
        return round(sides * sum((bw + (x.weight or 0)) * (x.reps or 0) for x in working(e.sets)), 1)
    return round(sides * volume(e.sets), 1)


@lru_cache(maxsize=8192)
def _day(stamp: str) -> str:
    """The local date a session was on (6.8): the phone sends UTC, so a 7am
    workout in Melbourne used to be filed under the day before."""
    from app.gym.coach import local

    t = local(stamp) if ("Z" in stamp or "+" in stamp[10:] or stamp[19:20] == "-") else None
    return t.date().isoformat() if t else stamp[:10]


def day_of(stamp: str) -> str:
    return _day(stamp)


def history(doc: GymDoc, exercise: str, known: dict[str, dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Each session the exercise was in, oldest first. `known` as for `summary`."""
    out = []
    info = (known if known is not None else exercises(doc)).get(exercise) or {}
    assisted = bool(info.get("assisted"))
    for s in counted(doc):
        for e in s.entries:
            if e.exercise != exercise or not working(e.sets):
                continue
            ws = working(e.sets)
            if assisted:  # 9.6: records and the 1RM from what you lifted (bodyweight less the help), not the help
                bw = bodyweight_for(doc, s)
                sets = [{**_plain(x), "assisted": True, "load": load(x.weight, True, bw)} for x in ws]
                best = max(sets, key=_strength)
                est = [v for x in sets if (v := e1rm(x["load"], x.get("reps")))]
            else:
                sets = [_plain(x) for x in ws]
                best = _plain(max(ws, key=lambda x: ((x.weight or 0), (x.reps or 0))))
                est = [v for x in ws if (v := e1rm(x.weight, x.reps))]
            out.append({"session": s.id, "date": _day(s.started_at), "sets": sets, "best": best,
                        "e1rm": max(est) if est else None, "volume": entry_volume(doc, s, e, info), "reps": sum(x.reps or 0 for x in ws),
                        "seconds": sum(x.seconds or 0 for x in ws), "km": round(sum(x.km or 0 for x in ws), 2)})
    return out


def _plain(x: SetLog) -> dict[str, Any]:
    """A set as a dict of its own. It has no models inside it, so this is `model_dump()`, several times quicker: a
    history has thousands of sets (12.67.4)."""
    return dict(x.__dict__)


def _strength(x: dict[str, Any]) -> tuple[float, int]:
    """How hard a set was, for records (9.6): the weight, or on an assisted exercise what you lifted
    (bodyweight less the help), or with no bodyweight known, the less help the better."""
    if x.get("assisted"):
        return (x["load"] if x.get("load") is not None else -(x.get("weight") or 0), x.get("reps") or 0)
    return (x.get("weight") or 0, x.get("reps") or 0)


def records(rows: list[dict[str, Any]]) -> dict[str, Any]:
    out = _records(rows)
    out.get("heaviest", {}).pop("key", None)
    for v in out.get("rep_max", {}).values():
        v.pop("key", None)
    return out


def _records(rows: list[dict[str, Any]]) -> dict[str, Any]:
    sets = [(r["date"], x) for r in rows for x in r["sets"]]
    out: dict[str, Any] = {}
    weighted = [(d, x) for d, x in sets if x.get("weight") or (x.get("assisted") and x.get("reps"))]
    if weighted:
        d, x = max(weighted, key=lambda t: _strength(t[1]))
        out["heaviest"] = {"weight": x.get("weight"), "reps": x.get("reps"), "date": d, "key": _strength(x)[0]}
        if x.get("assisted"):
            out["heaviest"].update(assisted=True, load=x.get("load"))
    est = [(r["date"], r["e1rm"]) for r in rows if r["e1rm"]]
    if est:
        d, v = max(est, key=lambda t: t[1])
        out["e1rm"] = {"value": v, "date": d}
    out["rep_max"] = {}
    for n in REP_MAXES:
        fit = [(d, x) for d, x in weighted if (x.get("reps") or 0) >= n]
        if fit:
            d, x = max(fit, key=lambda t: _strength(t[1])[0])
            out["rep_max"][str(n)] = {"weight": x.get("weight"), "date": d, "key": _strength(x)[0]}
    reps = [(d, x) for d, x in sets if x.get("reps")]
    if reps:
        d, x = max(reps, key=lambda t: t[1]["reps"])
        out["most_reps"] = {"reps": x["reps"], "weight": x.get("weight"), "date": d}
    if rows and max(r["volume"] for r in rows) > 0:
        r = max(rows, key=lambda t: t["volume"])
        out["best_volume"] = {"volume": r["volume"], "date": r["date"]}
    return out


class RecordBook:
    """Records set by each workout, for a whole doc (12.63). Each exercise's bests so far are worked out once, running
    forward through its history, so asking about 200 workouts costs about the same as asking about one."""

    def __init__(self, doc: GymDoc) -> None:
        self.doc = doc
        self.names = exercises(doc)
        self._sofar: dict[str, tuple[list[str], list[dict[str, Any]]]] = {}

    def _before(self, exercise: str, session: Session) -> dict[str, Any] | None:
        """The bests from every session before this one, or None for an exercise's first time."""
        if exercise not in self._sofar:
            starts: list[str] = []
            sofar: list[dict[str, Any]] = []
            started = {s.id: s.started_at for s in self.doc.sessions}
            rows = [(started[r["session"]], r) for r in history(self.doc, exercise, self.names)]
            best: dict[str, Any] = {}
            for start, row in sorted(rows, key=lambda x: x[0]):
                best = _better(best, _bests([row]))
                starts.append(start)
                sofar.append(best)
            self._sofar[exercise] = (starts, sofar)
        starts, sofar = self._sofar[exercise]
        n = bisect_left(starts, session.started_at)
        return sofar[n - 1] if n else None

    def new(self, session: Session) -> list[dict[str, Any]]:
        """The records this session set, against every session before it. A deload session sets none (6.8)."""
        if session.deload:
            return []
        # 9.6: a copy with only the sessions changed, so your exercises' assisted and per-side settings still apply
        alone = self.doc.model_copy(update={"sessions": [session]})
        found = []
        for e in session.entries:
            if not working(e.sets):
                continue
            old = self._before(e.exercise, session)
            if old is None:
                continue  # a first time isn't a record
            rows = history(alone, e.exercise, self.names)
            new, best = _records(rows), _bests(rows)
            name = self.names.get(e.exercise, {}).get("name", e.exercise)

            def beats(key: str, best: dict[str, Any] = best, old: dict[str, Any] = old) -> bool:
                return key in best and (key not in old or best[key] > old[key])

            nh = new.get("heaviest") or {}
            assisted = bool(nh.get("assisted"))
            if beats("heaviest"):
                if assisted:
                    text = (f"{name}: least help ever, {nh['weight']:g}" if nh.get("weight") else f"{name}: no help needed")
                    text += f" (you lifted {nh['load']:g})" if nh.get("load") else ""
                else:
                    text = f"{name}: heaviest ever, {nh['weight']:g}"
                found.append({"exercise": e.exercise, "name": name, "kind": "heaviest", "text": text})
            if beats("e1rm"):
                found.append({"exercise": e.exercise, "name": name, "kind": "e1rm", "text": f"{name}: best estimated 1RM, {new['e1rm']['value']:g}"})
            if beats("volume"):
                found.append({"exercise": e.exercise, "name": name, "kind": "volume", "text": f"{name}: biggest session, {new['best_volume']['volume']:g}"})
            for n, v in new["rep_max"].items():
                if n != "1" and beats(n) and (n in old or v["key"] > 0):
                    said = f"{v['weight']:g} help" if assisted and v.get("weight") else ("no help" if assisted else f"{v['weight']:g}")
                    found.append({"exercise": e.exercise, "name": name, "kind": f"{n}rm", "text": f"{name}: best for {n} reps, {said}"})
        return found


def _bests(rows: list[dict[str, Any]]) -> dict[str, float]:
    """_records as plain figures to compare: heaviest, e1rm, volume, and one per rep count ("5")."""
    r = _records(rows)
    out = {n: v["key"] for n, v in r["rep_max"].items()}
    if "heaviest" in r:
        out["heaviest"] = r["heaviest"]["key"]
    if "e1rm" in r:
        out["e1rm"] = r["e1rm"]["value"]
    if "best_volume" in r:
        out["volume"] = r["best_volume"]["volume"]
    return out


def _better(a: dict[str, float], b: dict[str, float]) -> dict[str, float]:
    return {k: max(a.get(k, b.get(k, 0)), b.get(k, a.get(k, 0))) for k in {**a, **b}}


def new_records(doc: GymDoc, session: Session) -> list[dict[str, Any]]:
    """The records one session set. For several, keep one RecordBook and ask it for each."""
    return RecordBook(doc).new(session)


def last(doc: GymDoc, exercise: str, before: str | None = None) -> list[dict[str, Any]]:
    rows = [r for r in history(doc, exercise) if before is None or r["date"] < before]
    return rows[-1]["sets"] if rows else []


def rep_range(reps: str) -> tuple[int, int]:
    lo, _, hi = reps.partition("-")
    return int(lo), int(hi or lo)


def loadable(doc: GymDoc, exercise: str, weight: float, gym_id: str | None = None) -> float:
    """The nearest weight the gym can actually give you for this exercise."""
    gym = doc.settings.gym(gym_id)
    equipment = (exercises(doc).get(exercise) or {}).get("equipment", "")
    if equipment in ("barbell", "ez bar", "trap bar", "smith") and gym.plates:
        smallest = min(gym.plates) * 2
        return max(gym.bar, round(gym.bar + round((weight - gym.bar) / smallest) * smallest, 2))
    if equipment == "dumbbell" and gym.dumbbells:
        return min(gym.dumbbells, key=lambda d: (abs(d - weight), d))
    if equipment in ("machine", "cable") and gym.stack_step:
        return round(round(weight / gym.stack_step) * gym.stack_step, 2)
    return round(weight * 4) / 4


PERCENTS = (95, 90, 85, 80, 75, 70, 65, 60, 55, 50)


def percent_chart(doc: GymDoc, exercise: str, gym_id: str | None = None) -> dict[str, Any] | None:
    """9.65: 50-95% of your best estimated 1RM, each rounded to what the gym can load, with about how many reps
    that is (Epley turned round). On an assisted exercise each row is the help that leaves you lifting that much."""
    info = exercises(doc).get(exercise) or {}
    if info.get("kind", "weight") != "weight":
        return None
    best = best_e1rm(doc, exercise)
    if not best:
        return None
    assisted = bool(info.get("assisted"))
    bw = doc.settings.bodyweight_kg
    if assisted and not bw:
        return None
    gym = doc.settings.gym(gym_id)
    rows = []
    for p in PERCENTS:
        target = best * p / 100
        weight = max(0.0, loadable(doc, exercise, (bw - target) if assisted else target, gym_id))
        reps = max(1, round(30 * (100 / p - 1)))
        rows.append({"percent": p, "weight": weight, "reps": reps if reps <= 12 else None})  # past 12 the estimate doesn't hold
    return {"best": best, "gym": gym.name, "assisted": assisted, "rows": rows}


def training_max(doc: GymDoc, exercise: str, today: date | None = None) -> float | None:
    rows = history(doc, exercise)
    since = ((today or utcnow().date()) - timedelta(days=90)).isoformat()
    est = [r["e1rm"] for r in rows if r["e1rm"] and r["date"] >= since] or [r["e1rm"] for r in rows[-3:] if r["e1rm"]]
    return round(max(est) * 0.9, 1) if est else None


def _rpe(sets: list[dict[str, Any]]) -> float | None:
    vals = [x["rpe"] for x in sets if x.get("rpe")]
    return sum(vals) / len(vals) if vals else None


def suggest(doc: GymDoc, plan: PlanExercise, gym_id: str | None = None) -> dict[str, Any]:
    """What to lift for a routine's exercise today."""
    rows = history(doc, plan.exercise)
    prev = rows[-1]["sets"] if rows else []
    note = next((n for n in reversed([_note(doc, r["session"], plan.exercise) for r in rows[-3:]]) if n), None)
    lo, hi = rep_range(plan.reps)
    step = doc.settings.increment
    fit = lambda w: loadable(doc, plan.exercise, w, gym_id)  # noqa: E731
    out: dict[str, Any]
    if plan.progression == "percent":
        tm = training_max(doc, plan.exercise)
        shares = plan.percents or [0.75, 0.8, 0.85]
        if not tm:
            out = {"weight": None, "reps": hi, "why": "No estimated 1RM yet: do a session at a weight you could lift for the top of the range."}
        else:
            per_set = [fit(tm * p) for p in (shares * plan.sets)[:plan.sets]]
            out = {"weight": per_set[0], "reps": hi, "per_set": per_set, "training_max": tm,
                   "why": f"{', '.join(f'{p:.0%}' for p in shares[:plan.sets])} of your training max ({tm:g}, 90% of your best estimated 1RM)."}
        return {**out, "last_note": note}
    kind = (exercises(doc).get(plan.exercise) or {}).get("kind", "weight")
    if kind == "time":  # 8.7: held for seconds, not lifted
        secs = [x["seconds"] for x in prev if x.get("seconds")]
        if not secs:
            return {"weight": None, "reps": hi, "why": f"No history yet: hold each set for {lo} to {hi} seconds.", "last_note": note}
        best = max(secs)
        why = (f"Every set reached {hi} s last time: hold a little longer, or make it harder." if all(s >= hi for s in secs)
               else f"Last time up to {best:g} s: aim for {hi} s on every set.")
        return {"weight": None, "reps": hi, "seconds": best, "why": why, "last_note": note}
    info = exercises(doc).get(plan.exercise) or {}
    if info.get("assisted") and plan.progression != "percent":
        return {**_suggest_assisted(doc, plan, prev, lo, hi, step, fit), "last_note": note}
    weights = [x["weight"] for x in prev if x.get("weight")]
    if not weights and kind == "bodyweight":
        reps_done = [x["reps"] for x in prev if x.get("reps")]
        if reps_done:
            why = (f"Every set reached {hi} reps: add a little weight, or slow the reps down." if all(r >= hi for r in reps_done)
                   else f"Last time {', '.join(str(r) for r in reps_done)} reps: aim for {hi} on every set.")
            return {"weight": None, "reps": hi, "why": why, "last_note": note}
        return {"weight": None, "reps": hi, "why": f"No history yet: aim for {lo} to {hi} reps a set.", "last_note": note}
    if not weights:
        return {"weight": None, "reps": hi, "why": "No history yet: pick a weight you could lift for the top of the range.", "last_note": note}
    top = max(weights)
    at_top = [x for x in prev if x.get("weight") == top]
    effort = _rpe(at_top)
    if plan.progression == "linear":
        hit = all((x.get("reps") or 0) >= lo for x in at_top)
        before = rows[-2]["sets"] if len(rows) > 1 else []
        missed_before = bool(before) and not all((x.get("reps") or 0) >= lo for x in before if x.get("weight") == max(
            (y.get("weight") or 0 for y in before), default=0))
        if hit:
            out = {"weight": fit(top + step), "reps": lo, "why": f"Every set at {top:g} reached {lo}: add {step:g}."}
        elif missed_before:
            out = {"weight": fit(top * 0.9), "reps": lo, "why": f"Missed {lo} at {top:g} twice: back off 10% and build again."}
        else:
            out = {"weight": top, "reps": lo, "why": f"Same as last time ({top:g}) until every set reaches {lo}."}
        return {**out, "last_note": note}
    hit = all((x.get("reps") or 0) >= hi for x in at_top)
    # 12.15: "How many more could you have done?" on the last set beats any other signal.
    left = [x["rir"] for x in at_top if x.get("rir") is not None]
    if left:
        rir = left[-1]
        tank = f"{rir} left in the tank" if rir else "nothing left in the tank"
        if hit and rir >= 3:
            out = {"weight": fit(top + 2 * step), "reps": lo, "why": f"Every set at {top:g} reached {hi} with {tank}: add {2 * step:g}."}
        elif rir >= 2 and (hit or all((x.get("reps") or 0) >= lo for x in at_top)):
            out = {"weight": fit(top + step), "reps": lo if hit else hi, "why": f"{tank.capitalize()} at {top:g}: add {step:g}."}
        elif hit:
            out = {"weight": fit(top + step), "reps": lo, "why": f"Every set at {top:g} reached {hi} ({tank}): add {step:g}."}
        else:
            out = {"weight": top, "reps": hi, "why": f"Same as last time ({top:g}): {tank}, so own it before adding."}
        return {**out, "rir": rir, "last_note": note}
    # The Watch's verdict on last time (7.1): effort 0-10 from heart rate (and RPE, where given) and the recovery between sets.
    w = _watch(doc, rows[-1]["session"], plan.exercise)
    hr = w.get("effort") if w else None
    if hit and effort is not None and effort <= 7:
        out = {"weight": fit(top + 2 * step), "reps": lo, "why": f"Every set at {top:g} reached {hi} and felt easy (RPE {effort:.1f}): add {2 * step:g}."}
    elif hit and effort is None and hr is not None and hr <= WATCH_EASY:
        out = {"weight": fit(top + 2 * step), "reps": lo,
               "why": f"Every set at {top:g} reached {hi} and your heart rate barely rose (effort {hr:g}/10 on the Watch): add {2 * step:g}."}
    elif hit and hr is not None and hr >= WATCH_HARD and (w.get("recovery_bpm") or 99) < 15:
        out = {"weight": top, "reps": hi,
               "why": f"Every set at {top:g} reached {hi}, but the Watch had you near your max (effort {hr:g}/10) and barely recovering between sets: "
                      "one more session here before adding."}
    elif hit:
        out = {"weight": fit(top + step), "reps": lo, "why": f"Last time every set at {top:g} reached {hi}: add {step:g}."}
    elif effort is not None and effort >= 9.5:
        out = {"weight": top, "reps": hi, "why": f"Same as last time ({top:g}): it was a grind (RPE {effort:.1f}), so own it before adding."}
    elif effort is None and hr is not None and hr >= WATCH_HARD:
        out = {"weight": top, "reps": hi, "why": f"Same as last time ({top:g}): the Watch says it was a grind (effort {hr:g}/10), so own it before adding."}
    else:
        out = {"weight": top, "reps": hi, "why": f"Same as last time ({top:g}) until every set reaches {hi}."}
    if hr is not None:
        out["watch_effort"] = hr
    return {**out, "last_note": note}


def _suggest_assisted(doc: GymDoc, plan: PlanExercise, prev: list[dict[str, Any]], lo: int, hi: int, step: float, fit: Any) -> dict[str, Any]:
    """9.6: on an assisted machine, progress is less help. The hardest set last time is the one with least help."""
    if not prev:
        return {"weight": None, "reps": hi, "why": f"No history yet: pick the help that lets you do {lo} to {hi} good reps."}
    helps = [x.get("weight") or 0 for x in prev]
    least = min(helps)
    at = [x for x in prev if (x.get("weight") or 0) == least]
    target = lo if plan.progression == "linear" else hi
    if least <= 0:
        reps = ", ".join(str(x.get("reps") or 0) for x in at)
        return {"weight": 0, "reps": hi, "why": f"No help last time ({reps} reps): you're ready for the unassisted version."}
    if all((x.get("reps") or 0) >= target for x in at):
        less = max(0.0, fit(least - step))
        why = (f"Every set with {least:g} of help reached {target}: take {least - less:g} off the help."
               if less > 0 else f"Every set with {least:g} of help reached {target}: try it with no help.")
        return {"weight": less, "reps": lo, "why": why}
    return {"weight": least, "reps": target, "why": f"Same help as last time ({least:g}) until every set reaches {target}."}


WATCH_EASY = 5.0
WATCH_HARD = 8.5


def _watch(doc: GymDoc, session_id: str, exercise: str) -> dict[str, Any] | None:
    s = next((x for x in doc.sessions if x.id == session_id), None)
    return (s.effort or {}).get(exercise) if s else None


def _note(doc: GymDoc, session_id: str, exercise: str) -> str | None:
    s = next((x for x in doc.sessions if x.id == session_id), None)
    e = next((e for e in (s.entries if s else []) if e.exercise == exercise), None)
    return (e.note or None) if e else None


WARMUP_GAP = 10  # kg: a warm-up at least this much above the one before


def warmups(doc: GymDoc, exercise: str, target: float | None, gym_id: str | None = None) -> list[dict[str, Any]]:
    """Warm-up sets up to a working weight: the empty bar, then the settings' steps; ones too close to the bar or the work are left out."""
    st = doc.settings
    ex = exercises(doc).get(exercise) or {}
    barbell = ex.get("equipment") in ("barbell", "ez bar", "trap bar", "smith")
    # 8.7: barbell lifts only. Machines, cables and dumbbells (calf raises at 46, 69 and 92 kg; three sets before a
    # 12.5 kg split squat) were getting as many warm-ups as a squat.
    if not st.warmups or not target or ex.get("kind", "weight") != "weight" or not barbell:
        return []
    gym = st.gym(gym_id)
    out: list[dict[str, Any]] = [{"weight": gym.bar, "reps": 10}] if barbell and target > gym.bar * 1.5 else []
    for step in st.warmup_steps:
        w = loadable(doc, exercise, target * step.percent, gym_id)
        if (barbell and w <= gym.bar) or w <= 0 or w >= target or any(abs(o["weight"] - w) < 1e-6 for o in out):
            continue
        if out and w - out[-1]["weight"] < WARMUP_GAP:  # 8.7: 20 then 25 kg before a 60 kg squat is a set for nothing
            continue
        out.append({"weight": w, "reps": step.reps})
    return out


def heatmap(doc: GymDoc, today: date, days: int = 371) -> list[dict[str, Any]]:
    """Each day with a workout in the last `days`: its volume, sets and the main muscles."""
    since = (today - timedelta(days=days)).isoformat()
    names = exercises(doc)
    out: dict[str, dict[str, Any]] = {}
    for s in counted(doc):
        d = _day(s.started_at)
        if d < since:
            continue
        cell = out.setdefault(d, {"date": d, "volume": 0.0, "sets": 0, "muscles": defaultdict(int)})
        for e in s.entries:
            n = len(working(e.sets))
            cell["volume"] += entry_volume(doc, s, e, names.get(e.exercise) or {})
            cell["sets"] += n
            if (m := (names.get(e.exercise) or {}).get("primary")) and n:
                cell["muscles"][m] += n
    return [{**c, "volume": round(c["volume"], 1), "muscles": [m for m, _ in sorted(c["muscles"].items(), key=lambda t: -t[1])][:3]}
            for c in sorted(out.values(), key=lambda c: c["date"])]


def plates(target: float, bar: float, available: list[float]) -> dict[str, Any]:
    per_side = (target - bar) / 2
    if per_side < 0:
        return {"per_side": [], "left": round(target - bar, 2), "loaded": bar}
    out = []
    rest = per_side
    for p in sorted(available, reverse=True):
        while rest >= p - 1e-9:
            out.append(p)
            rest -= p
    loaded = bar + 2 * sum(out)
    return {"per_side": out, "left": round(rest * 2, 2), "loaded": round(loaded, 2)}


def week(doc: GymDoc, today: date) -> dict[str, Any]:
    start = (today - timedelta(days=today.weekday())).isoformat()
    names = exercises(doc)
    by_muscle: dict[str, float] = defaultdict(float)
    sessions = [s for s in counted(doc) if _day(s.started_at) >= start]
    for s in sessions:
        for e in s.entries:
            n = len(working(e.sets))
            ex = names.get(e.exercise)
            if not ex or not n:
                continue
            by_muscle[ex["primary"]] += n
            for m in ex["secondary"]:
                by_muscle[m] += n * 0.5
    c = cardio(doc, sessions)
    return {"week_of": start, "sessions": len(sessions), "sets_by_muscle": {m: round(v, 1) for m, v in sorted(by_muscle.items(), key=lambda t: -t[1])},
            "volume": round(sum(entry_volume(doc, s, e, names.get(e.exercise) or {}) for s in sessions for e in s.entries), 1), **c}


def cardio(doc: GymDoc, sessions: list[Session]) -> dict[str, Any]:
    """Conditioning in these workouts (7.1): minutes and km of the cardio and timed
    exercises (rower, bike, treadmill, circuits), and how many workouts had some."""
    names = exercises(doc)
    secs, km, n = 0, 0.0, 0
    for s in sessions:
        had = False
        for e in s.entries:
            if names.get(e.exercise, {}).get("kind") != "cardio":
                continue
            for x in e.sets:
                if x.done:
                    secs += x.seconds or 0
                    km += x.km or 0
                    had = had or bool(x.seconds or x.km)
        n += had
    return {"cardio_min": round(secs / 60), "cardio_km": round(km, 1), "cardio_sessions": n}


def streak(doc: GymDoc, today: date) -> int:
    """Weeks in a row (this one or last counting) with at least one session."""
    weeks = {date.fromisoformat(_day(s.started_at)).isocalendar()[:2] for s in counted(doc)}
    d = today - timedelta(days=today.weekday())
    if d.isocalendar()[:2] not in weeks:
        d -= timedelta(days=7)
    n = 0
    while d.isocalendar()[:2] in weeks:
        n += 1
        d -= timedelta(days=7)
    return n


def summary(doc: GymDoc, s: Session, known: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
    """`known`: `exercises(doc)`, worked out once by whoever sums up many workouts (12.67.3)."""
    known = known if known is not None else exercises(doc)
    minutes = None
    if s.ended_at:
        minutes = round((datetime.fromisoformat(s.ended_at) - datetime.fromisoformat(s.started_at)).total_seconds() / 60)
    sets = sum(len(working(e.sets)) for e in s.entries)
    return {"id": s.id, "title": s.title, "date": _day(s.started_at), "started_at": s.started_at, "minutes": minutes, "sets": sets,
            "exercises": len([e for e in s.entries if working(e.sets)]), "volume": round(sum(entry_volume(doc, s, e, known.get(e.exercise) or {}) for e in s.entries), 1),
            "names": [known.get(e.exercise, {}).get("name", e.exercise) for e in s.entries][:8], "held": held(s), "feel": s.feel, "rating": s.rating}


def recent_max(doc: GymDoc, today: date, days: int = 365) -> dict[str, float]:
    """The heaviest working set of each exercise in the last `days` (8.7), for the typo check while logging."""
    since = (today - timedelta(days=days)).isoformat()
    out: dict[str, float] = {}
    for s in counted(doc):
        if _day(s.started_at) < since:
            continue
        for e in s.entries:
            for x in working(e.sets):
                if x.weight and x.weight > out.get(e.exercise, 0):
                    out[e.exercise] = x.weight
    return out


def best_e1rm(doc: GymDoc, exercise: str) -> float | None:
    found = [r["e1rm"] for r in history(doc, exercise) if r["e1rm"]]
    return max(found) if found else None


def compare(doc: GymDoc, s: Session) -> dict[str, Any] | None:
    """This workout against the last one of the same routine day, or else the last with the same title (8.7)."""
    def same(o: Session) -> bool:
        if s.routine_id and o.routine_id == s.routine_id and o.day == s.day:
            return True
        return not s.routine_id and o.title == s.title
    before = [o for o in counted(doc) if o.id != s.id and o.started_at < s.started_at and same(o)]
    if not before:
        return None
    prev, now = summary(doc, before[-1]), summary(doc, s)
    return {"date": prev["date"], "title": prev["title"], "sets": now["sets"] - prev["sets"], "volume": round(now["volume"] - prev["volume"], 1),
            "minutes": (now["minutes"] - prev["minutes"]) if now["minutes"] is not None and prev["minutes"] is not None else None}


def trained_title(doc: GymDoc, entries: list[EntryLog]) -> str:
    """A workout's name from what was trained (7.0): the muscles with at least a
    fifth of the working sets, biggest first, at most three. "Chest and Back"."""
    names = exercises(doc)
    by_muscle: dict[str, int] = defaultdict(int)
    for e in entries:
        by_muscle[(names.get(e.exercise) or {}).get("primary") or "other"] += len(working(e.sets))
    total = sum(by_muscle.values())
    top = [m for m, n in sorted(by_muscle.items(), key=lambda t: -t[1]) if n and n >= total / 5 and m != "other"][:3]
    if not top:
        return "Workout"
    words = [m.capitalize() for m in top]
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}"


WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def schedule(doc: GymDoc, routine_id: str, today: date) -> dict[str, Any] | None:
    """When a routine's days are on set weekdays (6.94): today's day (or a rest
    day) and the next one on. None when no day has a weekday, so the routine
    goes in turn as before."""
    r = next((x for x in doc.routines if x.id == routine_id), None)
    if not r or not any(d.weekdays for d in r.days):
        return None
    on = {wd: i for i, d in enumerate(r.days) for wd in d.weekdays}
    todays = on.get(today.weekday())
    if today.isoformat() in doc.day_moves:  # 12.15: a day moved after a missed workout (-1: a rest day now)
        moved = doc.day_moves[today.isoformat()]
        todays = None if moved < 0 or moved >= len(r.days) else moved
    nxt = None
    for k in range(1, 8):
        d = today + timedelta(days=k)
        if d.weekday() in on:
            nxt = {"day": on[d.weekday()], "date": d.isoformat(), "weekday": WEEKDAYS[d.weekday()]}
            break
    return {"today": todays, "rest": todays is None, "next": nxt,
            "week": [{"weekday": WEEKDAYS[w], "day": on.get(w), "name": r.days[on[w]].name if w in on else None} for w in range(7)]}


def next_day(doc: GymDoc, routine_id: str, today: date | None = None) -> int:
    """The routine day to do: today's when days are on set weekdays (the next
    one on, on a rest day), else the one after the last you did."""
    r = next((x for x in doc.routines if x.id == routine_id), None)
    if today is not None and (sched := schedule(doc, routine_id, today)):
        if sched["today"] is not None:
            return sched["today"]
        if sched["next"]:
            return sched["next"]["day"]
    done = [s.day for s in doc.sessions if s.routine_id == routine_id and s.day is not None]
    return 0 if not r or not r.days or not done else (done[-1] + 1) % len(r.days)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


CSV_COLUMNS = ["date", "started_at", "workout", "exercise", "exercise_id", "set", "type", "weight_kg", "reps", "seconds", "km", "rpe", "done_at", "note"]


def to_csv(doc: GymDoc) -> str:
    """Every set, one row each (7.1): kg, km and seconds."""
    import csv
    import io

    names = exercises(doc)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(CSV_COLUMNS)
    for s in doc.sessions:
        for e in s.entries:
            for i, x in enumerate(e.sets, 1):
                w.writerow([day_of(s.started_at), s.started_at, s.title, names.get(e.exercise, {}).get("name", e.exercise), e.exercise, i, x.type,
                            x.weight if x.weight is not None else "", x.reps if x.reps is not None else "", x.seconds if x.seconds is not None else "",
                            x.km if x.km is not None else "", x.rpe if x.rpe is not None else "", x.at or "", e.note if i == 1 else ""])
    return buf.getvalue()



def muscle_trends(doc: GymDoc, today: date, months: int = 24) -> dict[str, Any]:
    """Working sets a month for each muscle over the last `months` (8.8): the main muscle counts a set fully, a helper
    half. `change` is the last three whole months against the three before, as a percentage."""
    names = exercises(doc)
    keys = []
    y, m = today.year, today.month
    for _ in range(months):
        keys.append(f"{y}-{m:02d}")
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    keys.reverse()
    first = keys[0]
    sets: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for s in counted(doc):
        month = _day(s.started_at)[:7]
        if month < first:
            continue
        for e in s.entries:
            n = len(working(e.sets))
            ex = names.get(e.exercise)
            if not ex or not n:
                continue
            sets[ex["primary"]][month] += n
            for helper in ex.get("secondary") or []:
                sets[helper][month] += n * 0.5
    out = []
    for muscle, by_month in sets.items():
        if muscle in ("cardio", "full body"):
            continue
        series = [round(by_month.get(k, 0.0), 1) for k in keys]
        recent, before = sum(series[-4:-1]), sum(series[-7:-4])  # whole months: this one's only begun
        change = round((recent - before) / before * 100) if before else None
        out.append({"muscle": muscle, "series": series, "total": round(sum(series), 1), "change": change})
    return {"months": keys, "muscles": sorted(out, key=lambda r: -r["total"])}
