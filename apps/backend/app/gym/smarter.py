"""SirisGym gets smarter (12.15).

- **Reps left** (`ask_rir`): after the last set of an exercise, "How many more could you have done?" (0, 1, 2, 3, 4+),
  for up to ASK_PER_SESSION exercises a workout that haven't been rated in RATE_EVERY_DAYS. The answer is kept on the
  set (`rir`), goes to SirisAI, where a set with 1 or none left marks that exercise's real top heart rate (4.39), and
  steers the next weight ("2 left in the tank: add 2.5").
- **Records at every rep count** (`rep_records`): your heaviest at 1, 3, 5, 8, 10 and 12 reps (a set of more reps
  counts for fewer), so a new one shows the moment you tick it.
- **Plateau breaker** (`plateaus`): a lift whose best estimated 1RM in its last STALL_SESSIONS workouts didn't beat the
  ones before gets one change for BREAKER_WEEKS weeks: other reps (5s instead of 8s, or 8-10 instead of 5s), an extra
  set, or a close variation. What's worked for you before goes first. Afterwards it says whether it worked.
- **Weak spots** (`weak_spots`): pushing against pulling over eight weeks, squat against deadlift, bench against row,
  and muscles that get far fewer sets than the rest, each with an exercise that closes the gap.
- **Lift goals** (`goal_view`): a 1RM by a date; the pace from your estimated 1RM trend, and what it needs a week.
- **Gym and running** (`with_running`): a leg day the day before a long or hard run, and a heavy week.
- **Missed a workout** (`missed`): a planned gym day that passed without one: do it today, move the rest of the week
  back a day, or skip it (and what that does to each muscle's sets).
- **Next-day soreness** (`soreness_due`, `prone`): the morning after, a tap per muscle trained; muscles that get very
  sore get more recovery time.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from statistics import median
from typing import Any

from app.gym import liftgoals, service
from app.gym.store import GymDoc, counted

ASK_PER_SESSION = 3
RATE_EVERY_DAYS = 14
STALL_SESSIONS = 3
STALL_MIN_SESSIONS = 6
BREAKER_WEEKS = 3
BACK_DAYS = 42  # NEXT_VERSION: how long after a breaker ends its lift's workouts still say how it went
MOST_BREAKERS = 3
LEGS = {"quads", "hamstrings", "glutes"}
PUSH = {"chest", "shoulders", "triceps"}
PULL = {"back", "biceps"}
SORE = {"none": 0, "bit": 1, "very": 2}


def _day(s: Any) -> str:
    return service.day_of(s.started_at)


# -- reps left ------------------------------------------------------------------------------------------------------------

def last_rated(doc: GymDoc, exercise: str) -> str | None:
    for s in reversed(counted(doc)):
        for e in s.entries:
            if e.exercise == exercise and any(x.rir is not None for x in e.sets):
                return _day(s)
    return None


def ask_rir(doc: GymDoc, exercises: list[str], today: date) -> set[str]:
    since = (today - timedelta(days=RATE_EVERY_DAYS)).isoformat()
    out: list[str] = []
    for ex in exercises:
        kind = (service.exercises(doc).get(ex) or {}).get("kind", "weight")
        if kind not in ("weight", "bodyweight"):
            continue
        last = last_rated(doc, ex)
        if last is None or last < since:
            out.append(ex)
        if len(out) >= ASK_PER_SESSION:
            break
    return set(out)


# -- records at every rep count ----------------------------------------------------------------------------------------------

def rep_records(doc: GymDoc, exercise: str) -> dict[str, float]:
    """{"8": 92.5, ...}: the heaviest weight lifted for at least that many reps (service.records' rep maxes)."""
    rm = service.records(service.history(doc, exercise)).get("rep_max") or {}
    return {n: float(v["weight"]) for n, v in rm.items() if v.get("weight")}


# -- plateau breaker -------------------------------------------------------------------------------------------------------

def _stalled(doc: GymDoc, exercise: str) -> dict[str, Any] | None:
    lighter = {s.id for s in doc.sessions if s.deload}  # NEXT_VERSION: a lighter week isn't a stall
    rows = [r for r in service.history(doc, exercise) if r["e1rm"] and r["session"] not in lighter]
    if len(rows) < STALL_MIN_SESSIONS:
        return None
    before = max(r["e1rm"] for r in rows[:-STALL_SESSIONS])
    recent = max(r["e1rm"] for r in rows[-STALL_SESSIONS:])
    return {"best": round(before, 1), "recent": round(recent, 1)} if recent <= before else None


def _variation(doc: GymDoc, exercise: str) -> str | None:
    names = service.exercises(doc)
    me = names.get(exercise) or {}
    done = {e.exercise for s in counted(doc) for e in s.entries}
    words = set(me.get("name", "").lower().split())
    same = [k for k, v in names.items() if k != exercise and v.get("primary") == me.get("primary") and v.get("kind") == me.get("kind")
            and v.get("equipment") in (me.get("equipment"), "dumbbell", "barbell")]
    same.sort(key=lambda k: (-len(words & set(names[k]["name"].lower().split())), k not in done))
    return same[0] if same else None


def _changes(doc: GymDoc, exercise: str, reps: str) -> list[dict[str, Any]]:
    lo, hi = service.rep_range(reps)
    out = [{"kind": "reps", "reps": "8-10" if hi <= 6 else "4-6", "text": "8 to 10 reps a set" if hi <= 6 else "5s: 4 to 6 reps a set, heavier"},
           {"kind": "set", "text": "one more working set"}]
    v = _variation(doc, exercise)
    if v:
        out.append({"kind": "variation", "exercise": v, "text": f"{service.exercises(doc)[v]['name']} in its place"})
    worked = defaultdict(int)
    for p in doc.plateaus:
        if p.get("outcome") == "worked":
            worked[p["change"]["kind"]] += 1
    # NEXT_VERSION: what didn't move this lift goes last, the one tried longest ago first. "Next time, something else" offered the
    # same one again. As in SETSTRA 0.111.2.
    failed: dict[str, str] = {}
    for p in sorted((p for p in doc.plateaus if p["exercise"] == exercise and p.get("status") == "done"), key=lambda p: p["start"]):
        failed[p["change"]["kind"]] = p["start"] if p.get("outcome") == "didn't" else ""
    return sorted(out, key=lambda c: (failed.get(c["kind"], ""), -worked[c["kind"]]))


def drop_extra(doc: GymDoc) -> int:
    """Breakers started while MOST_BREAKERS others were on count as turned down (12.72.3), so they don't show, change a
    workout or report a result. The first started count, and finished ones held their place while they ran. Nothing is
    deleted. One for an exercise that's gone takes no place. How many were dropped."""
    names = service.exercises(doc)
    known = [p for p in doc.plateaus if p.get("exercise") in names]
    held = [p for p in known if p.get("status") == "done"]
    dropped = 0
    for p in sorted((p for p in known if p.get("status") == "trying"), key=lambda p: (p["start"], p["exercise"])):
        if sum(1 for h in held if h["start"] <= p["start"] <= h.get("until", "")) < MOST_BREAKERS:
            held.append(p)
        else:
            p["status"] = "declined"
            dropped += 1
    return dropped


def _settle(doc: GymDoc, today: date) -> None:
    """How each breaker whose weeks are over went. A lift isn't done while a variation is in its place (NEXT_VERSION: that was
    always "it didn't move it"), so that one's judged by STALL_SESSIONS workouts back on the lift; the rest need one in those
    weeks. One with nothing to go by has no outcome, and is looked at again as workouts come in; so is one kept from before
    as "didn't" with no workout at all."""
    for p in doc.plateaus:
        again = p.get("status") == "done" and p.get("outcome") != "worked" and p.get("result") is None
        if p["until"] >= today.isoformat() or not (p.get("status") == "trying" or again):
            continue
        last = (date.fromisoformat(p["until"]) + timedelta(days=BACK_DAYS)).isoformat()
        rows = [r["e1rm"] for r in service.history(doc, p["exercise"]) if r["e1rm"] and p["start"] <= r["date"] <= last]
        best = max(rows, default=0)
        p["status"], p["outcome"] = "done", None
        if best > p["base"]:
            p["outcome"] = "worked"
        elif len(rows) >= (STALL_SESSIONS if p["change"]["kind"] == "variation" else 1):
            p["outcome"] = "didn't"
        p["result"] = round(best, 1) if p["outcome"] else None


def _waiting(p: dict[str, Any], today: date) -> bool:
    """A variation that's over, waiting for workouts back on the lift to say how it went."""
    return (p.get("status") == "done" and p.get("outcome") is None and p["change"]["kind"] == "variation"
            and date.fromisoformat(p["until"]) + timedelta(days=BACK_DAYS) >= today)


def _how(p: dict[str, Any]) -> str:
    if p.get("outcome") == "worked":
        return f"it worked, from {p['base']:g} to {p['result']:g}."
    if p.get("outcome") == "didn't":
        return "it didn't move it. Next time, something else."
    if p["change"]["kind"] == "variation":
        return "that's done. Your next workouts of it show whether it helped."
    return "you didn't do it in those weeks, so there's nothing to go by."


def plateaus(doc: GymDoc, today: date) -> dict[str, Any]:
    """Stalled lifts in the active routine with the change to try, what's being tried, and how finished ones went."""
    drop_extra(doc)
    _settle(doc, today)
    active = next((r for r in doc.routines if r.active), None)
    names = service.exercises(doc)
    trying = {p["exercise"]: p for p in doc.plateaus if p.get("status") == "trying" and p["exercise"] in names}
    offers = []
    # At most MOST_BREAKERS lifts at once (12.72.1): more filled SETSTRA's Today and changed every lift.
    room = MOST_BREAKERS - sum(1 for p in trying.values() if p.get("until", "") >= today.isoformat())
    if active and room > 0:
        seen: set[str] = set()
        for d in active.days:
            for pe in d.exercises:
                if pe.exercise in seen or pe.exercise in trying:
                    continue
                seen.add(pe.exercise)
                if any(p["exercise"] == pe.exercise and (_waiting(p, today) or p.get("status") == "declined" and p.get("until", "") >= today.isoformat())
                       for p in doc.plateaus):
                    continue
                st = _stalled(doc, pe.exercise)
                if st:
                    change = _changes(doc, pe.exercise, pe.reps)[0]
                    offers.append({"exercise": pe.exercise, "name": names.get(pe.exercise, {}).get("name", pe.exercise), **st, "change": change,
                                   "text": f"{names.get(pe.exercise, {}).get('name', pe.exercise)} hasn't moved in {STALL_SESSIONS} workouts "
                                           f"(best estimated 1RM {st['recent']:g} against {st['best']:g} before). For {BREAKER_WEEKS} weeks: {change['text']}."})
                    if len(offers) >= room:
                        break
            if len(offers) >= room:
                break
    finished = []
    for p in doc.plateaus:
        if p.get("status") == "done" and p["exercise"] in names and p.get("until", "") >= (today - timedelta(days=14)).isoformat():
            name = names[p["exercise"]].get("name", p["exercise"])
            finished.append({**p, "text": f"{p['change']['text'].capitalize()} for {name}: {_how(p)}"})
    finished = sorted(finished, key=lambda f: (f["until"], f["exercise"]))[-MOST_BREAKERS:]  # 12.72.3: Today never fills with results
    return {"offers": offers, "trying": [p for p in trying.values() if p["status"] == "trying"], "finished": finished}


def start_breaker(doc: GymDoc, exercise: str, today: date, decline: bool = False) -> dict[str, Any]:
    offer = next((o for o in plateaus(doc, today)["offers"] if o["exercise"] == exercise), None)
    if offer is None:
        raise KeyError(exercise)
    p = {"exercise": exercise, "change": offer["change"], "start": today.isoformat(), "base": offer["best"],
         "until": (today + timedelta(weeks=BREAKER_WEEKS)).isoformat(), "status": "declined" if decline else "trying"}
    doc.plateaus = [*doc.plateaus, p][-200:]  # 12.63: past the limit, the gym couldn't be read back
    return p


def apply_breaker(doc: GymDoc, pe: Any) -> tuple[Any, str | None]:
    """A routine exercise with the change being tried applied, and a line saying so."""
    p = next((x for x in doc.plateaus if x["exercise"] == pe.exercise and x.get("status") == "trying"), None)
    if not p:
        return pe, None
    c = p["change"]
    note = f"Plateau breaker until {p['until']}: {c['text']}."
    if c["kind"] == "reps":
        return pe.model_copy(update={"reps": c["reps"]}), note
    if c["kind"] == "set":
        return pe.model_copy(update={"sets": pe.sets + 1}), note
    if c["kind"] == "variation":
        return pe.model_copy(update={"exercise": c["exercise"]}), note
    return pe, None


# -- weak spots ------------------------------------------------------------------------------------------------------------------

def _sets_by_muscle(doc: GymDoc, today: date, weeks: int = 8) -> dict[str, float]:
    since = (today - timedelta(weeks=weeks)).isoformat()
    names = service.exercises(doc)
    out: dict[str, float] = defaultdict(float)
    for s in counted(doc):
        if _day(s) < since:
            continue
        for e in s.entries:
            m = (names.get(e.exercise) or {}).get("primary")
            if m:
                out[m] += len(service.working(e.sets))
    return out


def _best(doc: GymDoc, ids: tuple[str, ...], since: str) -> float | None:
    vals = [r["e1rm"] for ex in ids for r in service.history(doc, ex) if r["e1rm"] and r["date"] >= since]
    return max(vals) if vals else None


def _accessory(doc: GymDoc, muscle: str) -> str | None:
    names = service.exercises(doc)
    active = next((r for r in doc.routines if r.active), None)
    have = {pe.exercise for d in (active.days if active else []) for pe in d.exercises}
    pick = [k for k, v in names.items() if v.get("primary") == muscle and k not in have and v.get("kind") == "weight" and not v.get("custom")]
    return names[pick[0]]["name"] if pick else None


def weak_spots(doc: GymDoc, today: date) -> list[dict[str, Any]]:
    sets = _sets_by_muscle(doc, today)
    if sum(sets.values()) < 40:
        return []
    out = []
    push, pull = sum(sets[m] for m in PUSH), sum(sets[m] for m in PULL)
    if pull and push / pull >= 1.5:
        out.append({"id": "push-pull", "text": f"Pushing outweighs pulling: {push:.0f} sets of chest, shoulders and triceps to {pull:.0f} of back and biceps "
                    f"in eight weeks.", "fix": _accessory(doc, "back"), "why": "Rounded shoulders and sore shoulders often start here."})
    elif push and pull / push >= 1.8:
        out.append({"id": "pull-push", "text": f"Pulling outweighs pushing: {pull:.0f} sets to {push:.0f}.", "fix": _accessory(doc, "chest"), "why": ""})
    since = (today - timedelta(weeks=12)).isoformat()
    squat, dead = _best(doc, ("back-squat", "front-squat"), since), _best(doc, ("deadlift", "sumo-deadlift", "trap-bar-deadlift"), since)
    if squat and dead and dead / squat < 1.0:
        out.append({"id": "deadlift", "text": f"Your deadlift ({dead:g}) is under your squat ({squat:g}); it's usually about 20% more.",
                    "fix": _accessory(doc, "hamstrings"), "why": "The back of the legs and the back are the gap."})
    elif squat and dead and dead / squat > 1.5:
        out.append({"id": "squat", "text": f"Your squat ({squat:g}) is well under your deadlift ({dead:g}).", "fix": _accessory(doc, "quads"), "why": "The quads are the gap."})
    bench, row = _best(doc, ("bench-press",), since), _best(doc, ("barbell-row", "pendlay-row", "t-bar-row", "seated-cable-row"), since)
    if bench and row and row / bench < 0.7:
        out.append({"id": "row", "text": f"Your row ({row:g}) is under 70% of your bench ({bench:g}).", "fix": _accessory(doc, "back"), "why": ""})
    big = [m for m in ("chest", "back", "shoulders", "quads", "hamstrings", "glutes")]
    usual = median([sets[m] for m in big]) if big else 0
    for m in big:
        if usual >= 16 and sets[m] < usual / 3:
            out.append({"id": f"few:{m}", "text": f"{m.capitalize()} got {sets[m]:.0f} sets in eight weeks, against about {usual:.0f} for your other big muscles.",
                        "fix": _accessory(doc, m), "why": ""})
    return out


# -- lift goals ------------------------------------------------------------------------------------------------------------------

def _goal_value(row: dict[str, Any], reps: int | None) -> float | None:
    """A workout's number for a goal, as My SETSTRA has it (12.68): its best estimated 1RM, or with `reps` the heaviest
    set lifted for at least that many."""
    if reps is None:
        return row["e1rm"]
    loads = [(x.get("load") if x.get("assisted") else x.get("weight")) for x in row["sets"] if (x.get("reps") or 0) >= reps]
    return max((w for w in loads if w), default=None)


def goal_view(doc: GymDoc, today: date) -> list[dict[str, Any]]:
    names = service.exercises(doc)
    out = []
    for g in doc.lift_goals:
        reps = g.get("reps")
        since = (today - timedelta(weeks=12)).isoformat()
        rows = [(r["date"], v) for r in service.history(doc, g["exercise"]) if r["date"] >= since and (v := _goal_value(r, reps))]
        by = date.fromisoformat(g["by"])
        now = max((v for _, v in rows[-3:]), default=None)
        slope = None
        if len(rows) >= 3:
            xs = [(date.fromisoformat(d) - today).days / 7 for d, _ in rows]
            ys = [v for _, v in rows]
            mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
            den = sum((x - mx) ** 2 for x in xs)
            slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=False)) / den if den else None
        weeks = max((by - today).days / 7, 0.1)
        projected = round(now + slope * weeks, 1) if now is not None and slope is not None else None
        need = round((g["target"] - now) / weeks, 2) if now is not None else None
        done = now is not None and now >= g["target"]
        state = "done" if done else "no data" if now is None else "on pace" if projected is not None and projected >= g["target"] else "behind"
        name = names.get(g["exercise"], {}).get("name") or (liftgoals.sent(doc).get(g["exercise"]) or {}).get("name") or g["exercise"]
        what = "" if reps is None else " one-rep max" if reps == 1 else f" for {reps} reps"
        text = (f"{name}: {g['target']:g} kg{what} by {by:%-d %b}." + (f" Now about {now:g}." if now else "")
                + (" Done!" if done else f" On pace for {projected:g}." if state == "on pace" else
                   f" At this rate {projected:g}: it needs {need:g} kg a week." if projected is not None and need else ""))
        out.append({**g, "name": name, "now": now, "projected": projected, "per_week_needed": need, "state": state, "text": text})
    return out


def goal_note(doc: GymDoc, exercise: str, today: date) -> str | None:
    g = next((x for x in goal_view(doc, today) if x["exercise"] == exercise and x["state"] in ("on pace", "behind")), None)
    if not g:
        return None
    return f"Goal {g['target']:g}{' × ' + str(g['reps']) if g.get('reps') else ''} by {date.fromisoformat(g['by']):%-d %b}: " + ("on pace." if g["state"] == "on pace" else f"behind, so push the top set when it moves well.")


# -- gym and running ----------------------------------------------------------------------------------------------------------------

def _day_muscles(doc: GymDoc, day_index: int, routine: Any) -> set[str]:
    names = service.exercises(doc)
    return {(names.get(pe.exercise) or {}).get("primary") for pe in routine.days[day_index].exercises} - {None}


def with_running(doc: GymDoc, today: date) -> dict[str, Any] | None:
    """This week's gym days against the training plan's runs: a leg day the day before a long or hard run."""
    from app.training import service as training

    race = training.race()
    active = next((r for r in doc.routines if r.active), None)
    if race is None or active is None or not active.days:
        return None
    built = training.build(race, None, today)
    runs = {s["date"]: s for w in built["weeks"] for s in w["sessions"] if s["kind"] in ("long", "quality", "race")}
    sched = service.schedule(doc, active.id, today)
    if not sched:
        return None
    clashes = []
    start = today - timedelta(days=today.weekday())
    for i in range(7):
        d = start + timedelta(days=i)
        if d < today:
            continue
        wd = sched["week"][d.weekday()]
        if wd["day"] is None:
            continue
        idx = doc.day_moves.get(d.isoformat(), wd["day"])
        if idx < 0:
            continue
        legs = _day_muscles(doc, idx, active) & LEGS
        nxt = runs.get((d + timedelta(days=1)).isoformat())
        if legs and nxt:
            free = next((start + timedelta(days=k) for k in range(7) if start + timedelta(days=k) >= today
                         and sched["week"][k]["day"] is None and (start + timedelta(days=k + 1)).isoformat() not in runs
                         and (start + timedelta(days=k)).isoformat() not in runs), None)
            clashes.append({"date": d.isoformat(), "day": active.days[idx].name, "run": nxt["title"],
                            "text": f"{active.days[idx].name} on {d:%A} works your legs the day before your {nxt['title'].lower()}."
                                    + (f" Move it to {free:%A}?" if free else " Keep the legs lighter that day, or swap it with an upper-body day."),
                            "move_to": free.isoformat() if free else None, "day_index": idx})
    km = sum(s["km"] for w in built["weeks"] for s in w["sessions"] if start.isoformat() <= s["date"] <= (start + timedelta(days=6)).isoformat())
    gym_days = sum(1 for w in sched["week"] if w["day"] is not None)
    return {"clashes": clashes, "run_km": km, "gym_days": gym_days,
            "heavy": km >= 40 and gym_days >= 4, "text": f"This week: {km:g} km of running and {gym_days} gym days." + (" A heavy week: keep the extra sets for next week." if km >= 40 and gym_days >= 4 else "")}


def move_day(doc: GymDoc, from_date: str, to_date: str, day_index: int) -> None:
    doc.day_moves[from_date] = -1
    doc.day_moves[to_date] = day_index


# -- a missed workout --------------------------------------------------------------------------------------------------------------

def missed(doc: GymDoc, today: date) -> dict[str, Any] | None:
    """The most recent planned gym day in the last 3 days that passed without a workout, not yet decided on."""
    active = next((r for r in doc.routines if r.active), None)
    if not active or not active.days:
        return None
    done_days = {_day(s) for s in counted(doc)}
    for back in (1, 2, 3):
        d = today - timedelta(days=back)
        sched = service.schedule(doc, active.id, d)
        if not sched or sched["today"] is None or d.isoformat() in done_days or d.isoformat() in doc.missed:
            continue
        idx = sched["today"]
        if today.isoformat() in done_days:
            return None
        names = service.exercises(doc)
        lost: dict[str, int] = defaultdict(int)
        for pe in active.days[idx].exercises:
            m = (names.get(pe.exercise) or {}).get("primary")
            if m:
                lost[m] += pe.sets
        return {"date": d.isoformat(), "day_index": idx, "name": active.days[idx].name,
                "text": f"{active.days[idx].name} on {d:%A} didn't happen.",
                "impact": "Skipping it means this week misses " + ", ".join(f"{n} sets of {m}" for m, n in sorted(lost.items(), key=lambda x: -x[1])[:4]) + "."}
    return None


def decide_missed(doc: GymDoc, today: date, action: str) -> dict[str, Any]:
    m = missed(doc, today)
    if m is None:
        raise KeyError("nothing missed")
    active = next(r for r in doc.routines if r.active)
    doc.missed[m["date"]] = action
    if action == "today":
        doc.day_moves[today.isoformat()] = m["day_index"]
        return {"text": f"{m['name']} is today's workout."}
    if action == "shift":
        # Every gym day from the missed one to Sunday slides a day later: the missed workout is done the day after it
        # was planned, the next one the day after its own, and so on (Sunday's goes to Monday). A day whose workout
        # moved on, with nothing moved into it, becomes a rest day.
        missed_on = date.fromisoformat(m["date"])
        end = missed_on + timedelta(days=6 - missed_on.weekday())
        planned: list[tuple[date, int]] = []
        d = missed_on
        while d <= end:
            idx = m["day_index"] if d == missed_on else (service.schedule(doc, active.id, d) or {}).get("today")
            if idx is not None:
                planned.append((d, idx))
            d += timedelta(days=1)
        targets = {(d + timedelta(days=1)).isoformat(): idx for d, idx in planned}
        for d, _ in planned:
            if d.isoformat() not in targets and d >= today:
                doc.day_moves[d.isoformat()] = -1
        for iso, idx in targets.items():
            if iso >= today.isoformat():
                doc.day_moves[iso] = idx
        return {"text": f"Moved back a day: {m['name']} is on {(missed_on + timedelta(days=1)):%A}, and the rest of the week follows a day later."}
    return {"text": f"Skipped {m['name']}."}


# -- soreness ------------------------------------------------------------------------------------------------------------------

def soreness_due(doc: GymDoc, today: date) -> dict[str, Any] | None:
    """Yesterday's workout's muscles, when they haven't been rated."""
    y = (today - timedelta(days=1)).isoformat()
    names = service.exercises(doc)
    sessions = [s for s in counted(doc) if _day(s) == y]
    if not sessions:
        return None
    muscles: list[str] = []
    for s in sessions:
        for e in s.entries:
            m = (names.get(e.exercise) or {}).get("primary")
            if m and m not in muscles and m not in ("cardio", "full body") and len(service.working(e.sets)) >= 2:
                muscles.append(m)
    rated = {r["muscle"] for r in doc.soreness if r["date"] == y}
    left = [m for m in muscles if m not in rated]
    return {"date": y, "session": sessions[-1].id, "muscles": left} if left else None


def rate_soreness(doc: GymDoc, today: date, levels: dict[str, str]) -> None:
    due = soreness_due(doc, today)
    if not due:
        raise KeyError("nothing to rate")
    for m, level in levels.items():
        if m in due["muscles"] and level in SORE:
            doc.soreness.append({"date": due["date"], "session": due["session"], "muscle": m, "level": SORE[level]})
    doc.soreness = doc.soreness[-2000:]


def prone(doc: GymDoc) -> dict[str, float]:
    """Each muscle's usual soreness the day after (0 none to 2 very), from the last ten ratings, when there are three."""
    by: dict[str, list[int]] = defaultdict(list)
    for r in doc.soreness:
        by[r["muscle"]].append(r["level"])
    return {m: round(sum(v[-10:]) / len(v[-10:]), 2) for m, v in by.items() if len(v) >= 3}


def recovery_factor(doc: GymDoc, muscle: str) -> float:
    """1 to 1.5: a muscle that's usually very sore the next day needs up to half as long again."""
    return 1 + min(0.5, prone(doc).get(muscle, 0.0) / 4)


def overview(doc: GymDoc, today: date) -> dict[str, Any]:
    """What Gym's Today page shows from all of this."""
    names = service.exercises(doc)
    tried = plateaus(doc, today)
    tried["trying"] = [{**p, "name": names.get(p["exercise"], {}).get("name", p["exercise"])} for p in tried["trying"]]
    return {"plateaus": tried, "weak_spots": weak_spots(doc, today), "goals": goal_view(doc, today),
            "running": with_running(doc, today), "missed": missed(doc, today), "soreness": soreness_due(doc, today),
            "sore_prone": prone(doc)}

