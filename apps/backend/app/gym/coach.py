"""SirisGym's smarter training (6.8): weekly sets per muscle against a target,
when to deload, today's readiness in the plan, strength against bodyweight,
the year in review, and the Apple Watch workout that matches a session.

- **Muscle targets**: working sets a week per muscle (a helper muscle counts
  half), against a range (10-20 by default; change any in settings). Under or
  over says so.
- **Deload**: suggested when the main lifts have stalled (no better estimated
  1RM in their last three sessions), after six or more weeks of training in a
  row without a lighter week, or when readiness has been low on three of the
  last five mornings. A deload week halves the sets and takes 10% off.
- **Readiness**: a Recover morning takes a set off each exercise (not below
  two) and 5% off the weight; a Primed one says it's a good day to push.
- **Strength standards**: the best estimated 1RM of the main lifts as a
  multiple of bodyweight, with a rough level. The levels are broad rules of
  thumb for adult lifters, not a judgement.
- **Year in review**: sessions, hours, sets, volume, records by month, the
  most-trained muscles and the best lift of each main exercise, against the
  year before.
- **Watch match**: the Apple Health workout (from SirisAI) that overlaps a
  session gives it heart rate and energy, and stops the gym session counting
  twice in strain.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any

from app.gym import service, watch
from app.gym.store import BODY_PARTS, GymDoc, PlanExercise, Session, counted

MUSCLE_TARGET = (10.0, 20.0)
MAIN_LIFTS = {"back-squat": "Squat", "bench-press": "Bench press", "deadlift": "Deadlift", "overhead-press": "Overhead press",
              "barbell-row": "Barbell row", "pull-up": "Pull-up"}
# Broad bodyweight multiples for an estimated 1RM: beginner, novice, intermediate, advanced.
STANDARDS = {"back-squat": (0.75, 1.25, 1.5, 2.0), "bench-press": (0.5, 0.75, 1.0, 1.5), "deadlift": (1.0, 1.5, 2.0, 2.5),
             "overhead-press": (0.35, 0.55, 0.75, 1.0), "barbell-row": (0.5, 0.75, 1.0, 1.25), "pull-up": (0.0, 0.1, 0.35, 0.65)}
LEVELS = ["starting out", "beginner", "novice", "intermediate", "advanced"]


STALL_RECENT_DAYS = 42


def muscles(doc: GymDoc, today: date) -> list[dict[str, Any]]:
    week = service.week(doc, today)["sets_by_muscle"]
    targets = doc.settings.muscle_targets or {}
    from app.gym import library

    out = []
    for m in library.MUSCLES:
        if m in ("cardio", "full body"):
            continue
        lo, hi = (targets.get(m) or MUSCLE_TARGET)[:2]
        n = week.get(m, 0.0)
        # 8.7: "under" against how far through the week it is, so it doesn't say every muscle is behind on a Wednesday.
        due = lo * (today.weekday() + 1) / 7
        out.append({"muscle": m, "sets": n, "target": [lo, hi], "status": "under" if n < due else "over" if n > hi else "in range"})
    return out


def _stalled(doc: GymDoc, today: date) -> list[str]:
    """Main lifts you're still doing whose last three sessions didn't beat the six before (7.0).
    Not the all-time best: a best from years ago would call every lift stalled for good. After a lighter week, only once
    there are three workouts since (NEXT_VERSION): the stall it was for still counted, so another was suggested the day after."""
    lighter = {s.id for s in doc.sessions if s.deload}
    rested = max([service.day_of(s.started_at) for s in counted(doc) if s.deload]
                 + [d for d in [doc.settings.deload_until] if d and d < today.isoformat()], default="")
    names = service.exercises(doc)
    since = (today - timedelta(days=STALL_RECENT_DAYS)).isoformat()
    out = []
    for ex in MAIN_LIFTS:
        rows = [r for r in service.history(doc, ex) if r["e1rm"] and r["session"] not in lighter]
        if len(rows) < 4 or rows[-1]["date"] < since or rows[-3]["date"] <= rested:
            continue
        best_before = max(r["e1rm"] for r in rows[-9:-3])
        if max(r["e1rm"] for r in rows[-3:]) <= best_before:
            out.append(names.get(ex, {}).get("name", ex))
    return out


def weeks_in_a_row(doc: GymDoc, today: date) -> int:
    """Weeks in a row with training and no deload session."""
    by_week: dict[tuple[int, int], bool] = {}
    for s in counted(doc):
        k = date.fromisoformat(service.day_of(s.started_at)).isocalendar()[:2]
        by_week[k] = by_week.get(k, False) or s.deload
    d = today - timedelta(days=today.weekday())
    n = 0
    while (k := d.isocalendar()[:2]) in by_week and not by_week[k]:
        n += 1
        d -= timedelta(days=7)
    return n


def planned_deload(doc: GymDoc, today: date) -> dict[str, Any] | None:
    """A lighter week built into the routine (8.8): every `deload_every` weeks, counted from its block's start."""
    r = next((x for x in doc.routines if x.active), None)
    if not r or not r.deload_every or not r.block_started:
        return None
    start = date.fromisoformat(r.block_started)
    start -= timedelta(days=start.weekday())
    weeks = (today - start).days // 7
    if weeks < 0:
        return None
    left = (r.deload_every - 1 - weeks % r.deload_every)
    return {"every": r.deload_every, "this_week": left == 0, "in_weeks": left,
            "until": (today + timedelta(days=6 - today.weekday())).isoformat() if left == 0 else None}


def deload(doc: GymDoc, today: date, low_mornings: int = 0) -> dict[str, Any]:
    planned = planned_deload(doc, today)
    if planned and planned["this_week"]:
        return {"active": True, "until": planned["until"], "suggest": False, "why": [], "planned": planned}
    active = bool(doc.settings.deload_until and doc.settings.deload_until >= today.isoformat())
    why = []
    if stalled := _stalled(doc, today):
        why.append(f"{', '.join(stalled)} {'has' if len(stalled) == 1 else 'have'} stalled for three sessions")
    if (n := weeks_in_a_row(doc, today)) >= 6:
        why.append(f"{n} weeks of training in a row without a lighter week")
    if low_mornings >= 3:
        why.append(f"readiness has been low on {low_mornings} of the last five mornings")
    snoozed = bool(doc.settings.deload_snoozed_until and doc.settings.deload_snoozed_until >= today.isoformat())
    # A routine with lighter weeks built in doesn't need telling (8.8): one's always coming.
    return {"active": active, "until": doc.settings.deload_until if active else None, "suggest": bool(why) and not active and not snoozed and not planned,
            "why": why, "snoozed_until": doc.settings.deload_snoozed_until if snoozed else None, "planned": planned}


RECOVERY_HOURS = {"chest": 48, "back": 48, "shoulders": 48, "biceps": 36, "triceps": 36, "forearms": 24, "abs": 24,
                  "quads": 72, "hamstrings": 72, "glutes": 72, "calves": 36}


def recovery(doc: GymDoc, now: datetime) -> list[dict[str, Any]]:
    """Each muscle's recovery now. 12.51: as My SETSTRA works it out, when it has sent its report (`from_setstra`): it
    counts runs and rides from Apple Health and its own soreness ratings, which SirisOS doesn't have, so the two used to
    disagree. A workout logged here after the report still counts, by SirisOS's own rule (`own`): a muscle is as
    recovered as the slower of the two. Without a report, it's SirisOS's own, as before."""
    sent = (doc.setstra or {}).get("recovery") or {}
    mine = from_setstra(sent, now) if sent.get("muscles") else None
    if mine is None:
        return own(doc, now)
    since = _aware(sent.get("at"))
    newer = {r["muscle"]: r for r in own(doc, now, since=since)}
    out = []
    for r in mine:
        n = newer.get(r["muscle"])
        out.append(n if n and n["ready"] is not None and (r["ready"] is None or n["ready"] < r["ready"]) else r)
    return out


def from_setstra(sent: dict[str, Any], now: datetime) -> list[dict[str, Any]] | None:
    """12.51: My SETSTRA's report worked out for now: each muscle's last hard work and the hours it needs to be fully
    recovered from it (its soreness and, for a run or a ride, how long and hard it was, already in them), so the
    percentage moves on with the clock exactly as it does in the app, rounded the same way (half to even).
    12.90.0: from where the workout left it (`start`), as a few easy sets don't take a muscle to nothing."""
    by = {m.get("muscle"): m for m in sent.get("muscles") or [] if isinstance(m, dict)}
    if not by:
        return None
    out = []
    for m in RECOVERY_HOURS:
        r = by.get(m) or {}
        last, needs = r.get("last"), r.get("needs_h")
        if not last or not needs:
            out.append({"muscle": m, "last": None, "hours": None, "ready": None, "via": None})
            continue
        when = _aware(str(last))
        if when is None:
            out.append({"muscle": m, "last": None, "hours": None, "ready": None, "via": None})
            continue
        hours = (now - when).total_seconds() / 3600
        start = float(r.get("start") or 0)
        ready = min(100, max(0, round(start + (100 - start) * max(0.0, hours) / float(needs))))
        out.append({"muscle": m, "last": when.isoformat(), "hours": round(hours), "ready": ready, "via": r.get("via"),
                    "from": "setstra", **({"outside": r["outside"]} if r.get("outside") else {})})
    return out


def own(doc: GymDoc, now: datetime, since: datetime | None = None) -> list[dict[str, Any]]:
    """Each muscle: when it was last trained, and how recovered it is by the usual rule of thumb (8.7): about 24-36 h
    for small muscles, 48 h for the upper body, 72 h for the legs.

    9.44: helper muscles count too. Rows work the biceps, squats the glutes, bench the triceps, but only an exercise's
    main muscle used to count, so a muscle could show fully recovered the day after it had done half the work. Two
    working sets as a helper need half the time; the muscle is as recovered as the slower of the two. `via` says
    which it was: "main" or "helper"."""
    names = service.exercises(doc)
    last: dict[tuple[str, str], datetime] = {}  # (muscle, "main" | "helper") -> the newest
    for s in reversed(counted(doc)):
        when = _aware(s.started_at)
        if when is None:
            continue
        # 12.51.2: "after the report" by when it ended, not when it started. A report sent mid-workout was timed
        # after the start but didn't have the workout, which then counted nowhere, so a muscle just trained showed ready.
        if since is not None and (_aware(s.ended_at) or when) <= since:
            continue
        for e in s.entries:
            ex = names.get(e.exercise) or {}
            if len(service.working(e.sets)) < 2:
                continue
            for m, how in [(ex.get("primary"), "main"), *((h, "helper") for h in ex.get("secondary") or [])]:
                if m in RECOVERY_HOURS and (m, how) not in last:
                    last[(m, how)] = when
        if len(last) == 2 * len(RECOVERY_HOURS):
            break
    out = []
    from app.gym import smarter

    for m, need in RECOVERY_HOURS.items():
        need = need * smarter.recovery_factor(doc, m)  # 12.15: a muscle that's usually very sore the next day needs longer
        best = None  # (ready, when, hours, via): the least recovered
        for how, needs in (("main", need), ("helper", need / 2)):
            when = last.get((m, how))
            if when is None:
                continue
            hours = (now - when).total_seconds() / 3600
            ready = min(100, max(0, round(hours / needs * 100)))
            if best is None or ready < best[0]:
                best = (ready, when, round(hours), how)
        if best is None:
            out.append({"muscle": m, "last": None, "hours": None, "ready": None, "via": None})
        else:
            out.append({"muscle": m, "last": best[1].isoformat(), "hours": best[2], "ready": best[0], "via": best[3]})
    return out


def weekly_message(doc: GymDoc, today: date) -> dict[str, Any] | None:
    """Sunday's gym week in one notification (8.7): workouts, records, what's short, and the first workout of next week."""
    start = today - timedelta(days=today.weekday())
    week = [s for s in counted(doc) if start.isoformat() <= service.day_of(s.started_at) <= today.isoformat()]
    book = service.RecordBook(doc)
    records = sum(len(book.new(s)) for s in week)
    short = [m["muscle"] for m in muscles(doc, today) if m["status"] == "under"][:4]
    bits = [f"{len(week)} workout{'' if len(week) == 1 else 's'}" + (f", {records} record{'' if records == 1 else 's'}" if records else "")]
    if short and week:
        bits.append(f"Short of sets: {', '.join(short)}")
    active = next((r for r in doc.routines if r.active), None)
    if active and active.days:
        sched = service.schedule(doc, active.id, today + timedelta(days=1))
        if sched and sched.get("next"):
            bits.append(f"Next: {active.days[sched['next']['day']].name} on {sched['next']['weekday']}")
    return {"title": f"Your gym week: {bits[0]}", "body": ". ".join(bits[1:]) + ("." if len(bits) > 1 else "")}


def adjust(plan: PlanExercise, sug: dict[str, Any], doc: GymDoc, readiness: dict[str, Any] | None, deloading: bool,
           mode: str = "normal") -> tuple[int, dict[str, Any]]:
    """Sets and the suggestion after a deload week, today's readiness, or how you said you are (8.8)."""
    sets = plan.sets
    if mode == "tired":  # you said so: the same as a low readiness morning
        readiness = {"band": "Recover", "score": "you said you're tired"}
    fit = lambda w: service.loadable(doc, plan.exercise, w)  # noqa: E731
    if deloading:
        sets = max(1, (plan.sets + 1) // 2)
        if sug.get("weight"):
            ease = lambda w: fit(service.easier(doc, plan.exercise, w, 0.9))  # noqa: E731 - 9.6: more help when assisted
            sug = {**sug, "weight": ease(sug["weight"]), "per_set": [ease(w) for w in sug.get("per_set") or []] or None,
                   "why": f"Deload week: half the sets and 10% lighter. {sug['why']}"}
        return sets, sug
    band = (readiness or {}).get("band")
    if band == "Recover":
        sets = max(2, plan.sets - 1) if plan.sets > 2 else plan.sets
        if sug.get("weight"):
            # 5% off the plan; and if that's still over last time (a big step on a small dumbbell), 5% off last time:
            # a tired day isn't one to add weight (8.8).
            prev = [x["weight"] for x in service.last(doc, plan.exercise) if x.get("weight") and x.get("type") != "warmup"]
            cap = max(prev) if prev else None
            easy = lambda w: fit(cap * 0.95) if cap and fit(w * 0.95) > cap else fit(w * 0.95)  # noqa: E731
            if (service.exercises(doc).get(plan.exercise) or {}).get("assisted"):  # 9.6: easier is more help
                easy = lambda w: fit(service.easier(doc, plan.exercise, w, 0.95))  # noqa: E731
            sug = {**sug, "weight": easy(sug["weight"]), "per_set": [easy(w) for w in sug.get("per_set") or []] or None,
                   "why": (f"You're tired today: a set fewer and 5% lighter. {sug['why']}" if mode == "tired" else
                           f"Readiness is low today ({(readiness or {}).get('score', '?')}): a set fewer and 5% lighter. {sug['why']}")}
    elif band == "Primed" and sug.get("weight"):
        sug = {**sug, "push": True, "why": f"{sug['why']} You're primed today: a good day to go for an extra rep or a record."}
    return sets, sug


def bodyweight(doc: GymDoc, weight_kg: float | None = None) -> float | None:
    """The latest bodyweight: from Apple Health (via SirisAI) when given, else the last one logged with a session or
    typed in (12.71)."""
    if weight_kg:
        return weight_kg
    logged = [(s.started_at[:10], s.bodyweight) for s in doc.sessions if s.bodyweight]
    logged += [(m.date, m.weight) for m in doc.measurements if m.weight]
    return max(logged, key=lambda x: x[0])[1] if logged else None


def weights(doc: GymDoc, health: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The weight series: Apple Health's, and what was typed in on the days it has none (12.71)."""
    out = [{"date": w.get("date"), "kg": w.get("weight"), "trend": w.get("trend")} for w in health]
    have = {w["date"] for w in out}
    typed = {m.date: m.weight for m in doc.measurements if m.weight and m.date not in have}
    out += [{"date": d, "kg": kg, "trend": None, "typed": True} for d, kg in typed.items()]
    return sorted(out, key=lambda w: str(w["date"] or ""))


def standards(doc: GymDoc, today: date, weight_kg: float | None = None) -> dict[str, Any]:
    bw = bodyweight(doc, weight_kg)
    names = service.exercises(doc)
    out = []
    for ex, label in MAIN_LIFTS.items():
        rows = [r for r in service.history(doc, ex) if r["e1rm"]]
        if not rows:
            continue
        best = max(rows, key=lambda r: r["e1rm"])
        year = [r["e1rm"] for r in rows if r["date"][:4] == str(today.year)]
        last_year = [r["e1rm"] for r in rows if r["date"][:4] == str(today.year - 1)]
        value = best["e1rm"] + (bw if ex == "pull-up" and bw else 0)  # a pull-up lifts you too
        ratio = round(value / bw - (1 if ex == "pull-up" else 0), 2) if bw else None
        level = None
        if ratio is not None:
            level = LEVELS[sum(1 for t in STANDARDS[ex] if ratio >= t)]
        out.append({"exercise": ex, "name": names.get(ex, {}).get("name", label), "best": best["e1rm"], "date": best["date"],
                    "this_year": max(year) if year else None, "last_year": max(last_year) if last_year else None,
                    "ratio": ratio, "level": level})
    return {"bodyweight": bw, "lifts": out}


def year(doc: GymDoc, y: int) -> dict[str, Any]:
    names = service.exercises(doc)

    def stats(yy: int) -> dict[str, Any]:
        ss = [s for s in counted(doc) if service.day_of(s.started_at)[:4] == str(yy)]
        sums = [service.summary(doc, s, names) for s in ss]
        return {"sessions": len(ss), "hours": round(sum(x["minutes"] or 0 for x in sums) / 60, 1), "sets": sum(x["sets"] for x in sums),
                "volume": round(sum(x["volume"] for x in sums), 1)}

    months = [{"month": f"{y}-{m:02d}", "sessions": 0, "volume": 0.0, "records": 0} for m in range(1, 13)]
    by_muscle: dict[str, float] = defaultdict(float)
    book = service.RecordBook(doc)
    for s in sorted(counted(doc), key=lambda x: x.started_at):
        d = service.day_of(s.started_at)
        if d[:4] == str(y):
            m = months[int(d[5:7]) - 1]
            m["sessions"] += 1
            m["volume"] = round(m["volume"] + service.summary(doc, s, names)["volume"], 1)
            m["records"] += len([r for r in book.new(s) if r["kind"] in ("heaviest", "e1rm")])
            for e in s.entries:
                n = len(service.working(e.sets))
                if (ex := names.get(e.exercise)) and n:
                    by_muscle[ex["primary"]] += n
    best = []
    for ex in MAIN_LIFTS:
        rows = [r for r in service.history(doc, ex) if r["e1rm"] and r["date"][:4] == str(y)]
        if rows:
            r = max(rows, key=lambda t: t["e1rm"])
            best.append({"exercise": ex, "name": names.get(ex, {}).get("name", ex), "e1rm": r["e1rm"], "date": r["date"]})
    return {"year": y, **stats(y), "previous": stats(y - 1), "months": months,
            "muscles": [{"muscle": m, "sets": n} for m, n in sorted(by_muscle.items(), key=lambda t: -t[1])][:6], "best": best}


def _aware(stamp: str | None) -> datetime | None:
    """A time with its offset ("2026-11-01 07:00:00 +1100", "2026-10-31T20:00:00Z"); one without is taken as local."""
    from app.tasks.service import zone

    if not stamp:
        return None
    text = str(stamp).strip().replace("T", " ").replace("Z", "+0000")
    for fmt in ("%Y-%m-%d %H:%M:%S %z", "%Y-%m-%d %H:%M:%S%z", "%Y-%m-%d %H:%M:%S.%f%z"):
        try:
            return datetime.strptime(text.replace("+00:00", "+0000"), fmt)
        except ValueError:
            continue
    try:
        t = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=zone())


def local(stamp: str) -> datetime | None:
    from app.tasks.service import zone

    t = _aware(stamp)
    return t.astimezone(zone()) if t else None


def watch_for(s: Session, workouts: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The Apple Health workout that overlaps this session (it starts from 20 minutes before the session to its end)."""
    start = _aware(s.started_at)
    if start is None:
        return None
    end = start + timedelta(minutes=max(20, service.summary(GymDoc(), s)["minutes"] or 60))
    best, gap = None, None
    for w in workouts:
        t = _aware(w.get("start"))
        if w.get("source") == "sirisgym" or t is None:
            continue
        if start - timedelta(minutes=20) <= t <= end and (gap is None or abs((t - start).total_seconds()) < gap):
            best, gap = w, abs((t - start).total_seconds())
    if not best:
        return None
    return {"name": best.get("name"), "start": best.get("start"), "minutes": best.get("minutes"), "avg_hr": best.get("avg_hr"),
            "max_hr": best.get("max_hr"), "kj": round(best["kcal"] * 4.184) if best.get("kcal") else None}


BODY_KEPT = 60  # of each measurement: five years of once a month


def body_for_sirisai(doc: GymDoc) -> dict[str, Any]:
    """12.78.1: every measurement's history and the goals, so SirisAI can answer about them."""
    rows = sorted((m.by_side() for m in doc.measurements), key=lambda m: m.date)
    parts = {k: [{"date": m.date, "value": v} for m in rows if (v := getattr(m, k)) is not None][-BODY_KEPT:] for k in BODY_PARTS}
    return {"parts": {k: v for k, v in parts.items() if v}, "goals": {k: g.model_dump() for k, g in doc.body_goals.items()}}


def for_sirisai(doc: GymDoc, today: date) -> dict[str, Any]:
    """What SirisAI needs to answer about training (6.9): recent workouts, each
    main lift's trend, this week by muscle, records in the last 30 days, the
    deload state and the next routine day with what to lift."""
    names = service.exercises(doc)
    recent = [service.summary(doc, s) for s in counted(doc)[-8:]]
    lifts = {}
    for ex, label in MAIN_LIFTS.items():
        rows = [r for r in service.history(doc, ex) if r["e1rm"]]
        if rows:
            lifts[names.get(ex, {}).get("name", label)] = {"best": max(r["e1rm"] for r in rows),
                                                          "last": [{"date": r["date"], "e1rm": r["e1rm"], "top": r["best"].get("weight")} for r in rows[-6:]]}
    since = (today - timedelta(days=30)).isoformat()
    records = []
    book = service.RecordBook(doc)
    for s in counted(doc):
        if service.day_of(s.started_at) >= since:
            records += [r["text"] for r in book.new(s)]
    active = next((r for r in doc.routines if r.active), None)
    nxt = None
    if active and active.days:
        i = service.next_day(doc, active.id, today)
        d = active.days[i]
        sched = service.schedule(doc, active.id, today)
        rest = bool(sched and sched["rest"])
        nxt = {"routine": active.name, "rest_day": rest, "on": (sched["next"]["weekday"] if rest and sched["next"] else "today") if sched else None, "day": d.name, "exercises": [
            {"name": names.get(p.exercise, {}).get("name", p.exercise), "sets": p.sets, "reps": p.reps, **{k: v for k, v in service.suggest(doc, p).items() if k in ("weight", "why")}}
            for p in d.exercises]}
    return {"today": today.isoformat(), "total_sessions": len(counted(doc)), "streak_weeks": service.streak(doc, today), "recent": recent,
            "lifts": lifts, "week": service.week(doc, today), "muscles": [m for m in muscles(doc, today) if m["status"] != "in range"],
            "records_30d": records[-12:], "deload": deload(doc, today), "next": nxt,
            "measurements": [m.by_side().model_dump(exclude={"id"}) for m in doc.measurements[-3:]],
            "body": body_for_sirisai(doc),
            "niggles": [{"area": n.area, "since": n.started, "note": n.note} for n in active_niggles(doc)],
            "same_weight": watch.fitter(doc)}


def as_workouts(doc: GymDoc, day: str) -> dict[str, Any]:
    """A day's gym sessions in SirisAI's own shape, for strain and the training load."""
    items = []
    for s in counted(doc):
        t = local(s.started_at)
        if t is None or t.date().isoformat() != day:
            continue
        summ = service.summary(doc, s)
        items.append({"name": f"SETSTRA: {s.title}"[:60], "start": t.strftime("%Y-%m-%d %H:%M:%S %z"), "minutes": summ["minutes"] or 45,
                      "km": None, "kcal": None, "avg_hr": None, "max_hr": None})
    return {"metrics": {day: {}}, "workouts": {day: items}}



def swaps(doc: GymDoc, exercise: str, gym_id: str | None = None) -> list[dict[str, Any]]:
    """Other exercises for the same job (6.93), for when the rack is taken: the
    same movement pattern first (as the programme builder groups them), then the
    same main muscle; ones this gym can't load (no dumbbells on its rack) are
    left out. Each with last time and what to lift."""
    from app.gym import builder
    from app.gym.store import PlanExercise

    names = service.exercises(doc)
    ex = names.get(exercise) or {}
    same = [e for pat in builder.PATTERNS.values() if exercise in pat for e in pat]
    muscle = [k for k, v in names.items() if v.get("primary") == ex.get("primary") and v.get("kind") == ex.get("kind")]
    out, seen = [], {exercise}
    for k in same + muscle:
        v = names.get(k)
        if k in seen or not v:
            continue
        seen.add(k)
        sug = service.suggest(doc, PlanExercise(exercise=k), gym_id)
        out.append({"id": k, "name": v["name"], "equipment": v.get("equipment"), "same_pattern": k in same,
                    "last": service.last(doc, k)[:3], "weight": sug.get("weight")})
        if len(out) >= 8:
            break
    return out


def protein(doc: GymDoc, today: date, bodyweight: float | None, eaten: float | None) -> dict[str, Any]:
    """Today's protein target (6.93): bodyweight × 1.6 g/kg, or 2.0 on a training day (both in settings)."""
    trained = any(service.day_of(s.started_at) == today.isoformat() for s in doc.sessions)
    planned = any(r.active for r in doc.routines)
    per_kg = doc.settings.protein_training if trained else doc.settings.protein_rest
    target = round(bodyweight * per_kg) if bodyweight else None
    return {"target_g": target, "eaten_g": round(eaten) if eaten is not None else None, "per_kg": per_kg, "bodyweight": bodyweight,
            "training_day": trained, "has_routine": planned,
            "left_g": max(0, round(target - (eaten or 0))) if target else None}


def free_slot(events: list[dict[str, Any]], day: date, minutes: int, now: datetime | None = None,
              prefer: tuple[tuple[int, int], ...] = ((6, 8), (12, 14), (17, 19), (8, 21))) -> tuple[datetime, datetime] | None:
    """The first gap of `minutes` on `day` (6.93), trying early morning, lunch, after work, then any time 8am-9pm; past times skipped."""
    from app.tasks.service import zone

    tz = zone()
    busy = []
    for e in events:
        a, b = _aware(e.get("start")), _aware(e.get("end"))
        if a and b and len(str(e.get("start") or "")) > 10:
            busy.append((a.astimezone(tz), b.astimezone(tz)))
    floor = (now or datetime.now(tz)).astimezone(tz) + timedelta(minutes=15)
    for lo, hi in prefer:
        t = datetime.combine(day, datetime.min.time(), tz).replace(hour=lo)
        end_window = t.replace(hour=hi)
        while t + timedelta(minutes=minutes) <= end_window:
            if t >= floor and not any(a < t + timedelta(minutes=minutes) and t < b for a, b in busy):
                return t, t + timedelta(minutes=minutes)
            t += timedelta(minutes=15)
    return None


def today_for_brief(doc: GymDoc, today: date, readiness: dict[str, Any] | None) -> dict[str, Any] | None:
    """The morning brief's gym line (6.93): the next routine day and what to lift, adjusted for readiness or a deload."""
    active = next((r for r in doc.routines if r.active), None)
    if not active or not active.days:
        return None
    if any(service.day_of(s.started_at) == today.isoformat() for s in doc.sessions):
        return {"done": True, "title": f"{active.name}: done today"}
    sched = service.schedule(doc, active.id, today)
    if sched and sched["rest"]:
        n = sched["next"]
        return {"done": False, "rest": True, "title": f"{active.name}: rest day" + (f", {active.days[n['day']].name} on {n['weekday']}" if n else "")}
    i = service.next_day(doc, active.id, today)
    d = active.days[i]
    names = service.exercises(doc)
    deloading = deload(doc, today)["active"]
    lifts = []
    for p in d.exercises[:4]:
        sets, sug = adjust(p, service.suggest(doc, p), doc, readiness, deloading)
        lifts.append({"name": names.get(p.exercise, {}).get("name", p.exercise), "sets": sets, "reps": p.reps, "weight": sug.get("weight")})
    band = (readiness or {}).get("band")
    note = ("Deload week: half the sets, 10% lighter." if deloading else
            "Readiness is low: a set lighter and 5% easier today." if band == "Recover" else
            "You're primed: a good day to push." if band == "Primed" else None)
    last = max((service.day_of(s.started_at) for s in doc.sessions), default=None)
    return {"done": False, "title": f"{active.name}: {d.name}", "lifts": lifts, "more": max(0, len(d.exercises) - 4), "note": note,
            "days_since": (today - date.fromisoformat(last)).days if last else None}



def timeline(doc: GymDoc, s: Session) -> dict[str, Any]:
    """A session as SirisAI needs it to line the Watch's heart rate up with each set (6.96): every ticked set with its time."""
    names = service.exercises(doc)
    sets = []
    for e in s.entries:
        n = 0
        for x in e.sets:
            if not x.done:
                continue
            n += x.type != "warmup"
            sets.append({"exercise": e.exercise, "name": names.get(e.exercise, {}).get("name", e.exercise), "set": n if x.type != "warmup" else 0,
                         "type": x.type, "weight": x.weight, "reps": x.reps, "seconds": x.seconds, "rpe": x.rpe, "rir": x.rir, "at": x.at, "group": e.group})
    out: dict[str, Any] = {"id": s.id, "title": s.title, "started_at": s.started_at, "ended_at": s.ended_at, "sets": sets}
    from app.gym.setstra import scored_by_setstra

    if scored_by_setstra(s.effort):  # 12.61: SETSTRA's effort per exercise, which SirisAI reports instead of its own (4.6x)
        out["effort"] = {k: {"effort": v.get("effort"), "basis": v.get("effort_basis"), "usual_top": v.get("usual_top")} for k, v in s.effort.items()}
    return out


# -- 7.1: niggles. A sore spot swaps out the exercises that load it, until it's healed. --

NIGGLE_WORDS = {
    "shoulder": r"overhead|shoulder press|military|arnold|upright row|dip|bench press|push.?up|front raise|thruster|snatch|jerk",
    "elbow": r"skull|tricep.*extension|french press|preacher|barbell curl|chin.?up|dip",
    "wrist": r"front squat|barbell curl|wrist curl|push.?up|clean|skull",
    "lower back": r"deadlift|rack pull|barbell row|bent.?over row|pendlay|good morning|back squat|t.?bar row|swing|back extension|hyperextension",
    "knee": r"squat|lunge|split squat|step.?up|leg extension|leg press|jump|burpee|pistol",
}


def active_niggles(doc: GymDoc) -> list[Any]:
    return [n for n in doc.niggles if not n.healed]


def loads(doc: GymDoc, exercise: str, area: str) -> bool:
    """Whether an exercise loads a sore area hard: the programme builder's list for
    built-in exercises, and the name for your own and imported ones."""
    import re

    from app.gym import builder

    if exercise in builder.HARD_ON.get(area, set()):
        return True
    ex = service.exercises(doc).get(exercise) or {}
    if not ex.get("custom"):
        return False
    return bool(re.search(NIGGLE_WORDS[area], str(ex.get("name", "")).lower()))


def spare(doc: GymDoc, exercise: str, gym_id: str | None = None) -> dict[str, Any] | None:
    """For a planned exercise that loads a sore area: the swap to make, or a
    caution when nothing else does the job."""
    sore = [n for n in active_niggles(doc) if loads(doc, exercise, n.area)]
    if not sore:
        return None
    areas = [n.area for n in sore]
    ok = [o for o in swaps(doc, exercise, gym_id) if not any(loads(doc, o["id"], a) for a in areas)]
    label = " and ".join(dict.fromkeys(areas))
    if ok:
        return {"area": label, "swap": ok[0]["id"], "name": ok[0]["name"], "why": f"Swapped to spare your {label}."}
    return {"area": label, "swap": None, "why": f"Loads your {label}: go light and stop if it hurts (nothing else here does the same job)."}



SHORT_SHARE = 0.6  # "short on time" (8.8): the first 60% of the day's exercises, at least two


def short_day(n: int) -> int:
    return max(2, round(n * SHORT_SHARE)) if n > 2 else n


def block_status(doc: GymDoc, today: date) -> dict[str, Any] | None:
    r = next((x for x in doc.routines if x.active), None)
    if not r or not r.block_started:
        return None
    weeks = (today - date.fromisoformat(r.block_started)).days // 7
    return {"routine": r.id, "started": r.block_started, "weeks": weeks, "of": r.block_weeks, "due": weeks >= r.block_weeks}


def next_block(doc: GymDoc, today: date) -> dict[str, Any] | None:
    """The next block (8.8), once this one's run its weeks: for each exercise in the routine, how its best estimated 1RM
    moved over the block. Moving (2.5% or more): keep. Not moving after three or more sessions: swap it for another
    exercise for the same job that has history, or else change the rep range. Too few sessions: keep."""
    status = block_status(doc, today)
    r = next((x for x in doc.routines if x.active), None)
    if not status or not r:
        return None
    names = service.exercises(doc)
    since = r.block_started
    changes = []
    for di, d in enumerate(r.days):
        for pi, p in enumerate(d.exercises):
            rows = [x for x in service.history(doc, p.exercise) if x["date"] >= since and x["e1rm"]]
            name = names.get(p.exercise, {}).get("name", p.exercise)
            item: dict[str, Any] = {"day": di, "index": pi, "day_name": d.name, "exercise": p.exercise, "name": name, "reps": p.reps, "sessions": len(rows)}
            if len(rows) < 3:
                changes.append({**item, "verdict": "keep", "why": f"Only {len(rows)} session{'' if len(rows) == 1 else 's'} this block: not enough to tell."})
                continue
            first = max(x["e1rm"] for x in rows[:2])
            last = max(x["e1rm"] for x in rows[-2:])
            gain = (last - first) / first * 100 if first else 0
            if gain >= 2.5:
                changes.append({**item, "verdict": "keep", "why": f"Up {gain:.0f}% this block ({first:g} to {last:g} est. 1RM): keep going."})
                continue
            options = [o for o in swaps(doc, p.exercise) if o.get("same_pattern") and o.get("last")]
            if options:
                o = options[0]
                changes.append({**item, "verdict": "swap", "swap_to": o["id"], "swap_name": o["name"],
                                "why": f"No progress this block ({first:g} to {last:g}): a change of exercise often restarts it. {o['name']} works the same muscles."})
            else:
                lo, hi = service.rep_range(p.reps)
                to = "10-15" if hi <= 10 else "6-10"
                changes.append({**item, "verdict": "reps", "reps_to": to,
                                "why": f"No progress this block ({first:g} to {last:g}): try {to} reps for the next one."})
    return {**status, "changes": changes}


def apply_block(doc: GymDoc, today: date, accept: list[int]) -> dict[str, Any]:
    """Make the accepted changes (indexes into next_block's list) and start the next block from today."""
    proposal = next_block(doc, today) or {"changes": []}
    r = next((x for x in doc.routines if x.active), None)
    done = 0
    for i, c in enumerate(proposal["changes"]):
        if i not in accept or c["verdict"] == "keep" or r is None:
            continue
        p = r.days[c["day"]].exercises[c["index"]]
        if c["verdict"] == "swap":
            p.exercise = c["swap_to"]
        elif c["verdict"] == "reps":
            p.reps = c["reps_to"]
        done += 1
    if r is not None:
        r.block_started = today.isoformat()
    return {"changed": done, "block_started": today.isoformat()}
