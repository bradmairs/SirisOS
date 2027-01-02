"""Mental health (9.1): mood and mindful minutes from Apple Health, by way of
SirisAI, beside what you keep here: journal entries (gratitude, a reframed
thought, a note), time spent on the calming tools, and Clarity.

Mood comes two ways: Apple Health's State of Mind (a valence, -1 to 1, read by
SirisAI 6.18 as `mood_valence`) and SirisOS's own 1-5 quick log (`mood`). Both
are put on one scale for the chart and the patterns: valence, where 1-5 maps
to -1..1.

Clarity is a private streak for a habit you're stepping away from: the day it
started, check-ins, urges (what set them off, and whether you rode them out),
your reasons and your plan. It's kept only here, in mind.json: never sent to
SirisAI, never in search, notifications or "Ask about this page".
"""

from __future__ import annotations

import re
import time
import uuid
from collections import Counter
from datetime import date, datetime, timedelta
from typing import Any

from app.services import json_store
from app.brief.service import zone
from app.tasks.service import today

MAX_JOURNAL = 2000
MAX_SESSIONS = 3000
MAX_URGES = 3000


def _path():
    return json_store.data_path("SIRISOS_MIND_PATH", "mind.json")


def load() -> dict[str, Any]:
    doc = json_store.read(_path(), {})
    doc.setdefault("journal", [])
    doc.setdefault("sessions", [])
    c = doc.setdefault("clarity", {})
    c.setdefault("start", None)
    c.setdefault("best", 0)
    c.setdefault("resets", [])
    c.setdefault("checks", {})  # day -> "clear" | "slip"
    c.setdefault("urges", [])
    c.setdefault("reasons", [])
    c.setdefault("plan", [])
    c.setdefault("nudge", False)
    doc.setdefault("habits", [])
    return doc


def save(doc: dict[str, Any]) -> None:
    json_store.write(_path(), doc)


def _now() -> str:
    return datetime.now(zone()).isoformat(timespec="seconds")


def _id() -> str:
    return uuid.uuid4().hex[:12]


# -- mood ----------------------------------------------------------------------------------------------------------

def valence(metrics: dict[str, Any]) -> float | None:
    """The day's mood on one scale (-1..1): Apple's State of Mind, else the 1-5 quick log."""
    v = metrics.get("mood_valence")
    if isinstance(v, (int, float)):
        return round(float(v), 2)
    m = metrics.get("mood")
    if isinstance(m, (int, float)) and 1 <= m <= 5:
        return round((float(m) - 3) / 2, 2)
    return None


def word(v: float | None) -> str | None:
    """Apple's seven bands, in words."""
    if v is None:
        return None
    for top, w in ((-0.715, "Very unpleasant"), (-0.43, "Unpleasant"), (-0.143, "Slightly unpleasant"), (0.143, "Neutral"),
                   (0.43, "Slightly pleasant"), (0.715, "Pleasant")):
        if v < top:
            return w
    return "Very pleasant"


def _avg(xs: list[float]) -> float | None:
    return round(sum(xs) / len(xs), 2) if xs else None


def patterns(days: list[dict[str, Any]], habits: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """What goes with a better mood, from your own days: sleep, exercise, mindful minutes, daylight. Each needs at least
    four days on each side, and a difference worth saying (0.15 on the -1..1 scale)."""
    out = []
    by_date = {d["date"]: d for d in days}

    def split(name: str, test, text_yes: str, text_no: str) -> None:
        yes, no = [], []
        for d in days:
            v = d.get("valence")
            if v is None:
                continue
            got = test(d, by_date)
            if got is None:
                continue
            (yes if got else no).append(v)
        if len(yes) >= 4 and len(no) >= 4:
            a, b = _avg(yes), _avg(no)
            if a is not None and b is not None and abs(a - b) >= 0.15:
                better = a > b
                out.append({"key": name, "text": f"Your mood is {'better' if better else 'lower'} {text_yes} than {text_no}.",
                            "with": a, "without": b, "days": len(yes) + len(no)})

    def night_before(d: dict[str, Any], by: dict[str, Any]):
        h = d.get("sleep_hours")
        return None if h is None else h >= 7

    split("sleep", night_before, "after 7 hours' sleep or more", "after less")
    split("exercise", lambda d, _: None if d.get("exercise_minutes") is None else d["exercise_minutes"] >= 30, "on days with 30 minutes' exercise", "on days without")
    split("mindful", lambda d, _: None if d.get("mindful_minutes") is None and d.get("here_minutes") is None else (d.get("mindful_minutes") or 0) + (d.get("here_minutes") or 0) > 0,
          "on days you took mindful minutes", "on days you didn't")
    split("daylight", lambda d, _: None if d.get("daylight_minutes") is None else d["daylight_minutes"] >= 30, "on days with half an hour of daylight", "on days with less")

    # 9.2: what you drank, and training. Alcohol is the day before (it's the next day it shows), caffeine the same day.
    def drank(d: dict[str, Any], by: dict[str, Any]):
        prev = by.get((date.fromisoformat(d["date"]) - timedelta(days=1)).isoformat())
        if prev is None or prev.get("alcohol_drinks") is None and prev.get("logged_any") is None:
            return None
        return (prev.get("alcohol_drinks") or 0) >= 3

    split("alcohol", drank, "the day after 3 drinks or more", "after fewer")
    split("caffeine", lambda d, _: None if d.get("caffeine_mg") is None else d["caffeine_mg"] >= 300, "on days with 300 mg of caffeine or more", "on days with less")
    split("gym", lambda d, _: d.get("gym"), "on days you trained at the gym", "on days you didn't")
    # 9.4: each habit, on the days since you started it.
    for h in habits or []:
        done, since = set(h.get("done", [])), h.get("created", "")
        split(f"habit:{h['id']}", lambda d, _, done=done, since=since: None if d["date"] < since else d["date"] in done,
              f"on days you ticked “{h['name']}”", "on days you didn't")
    return out


def overview(health_days: list[dict[str, Any]] | None, days: int = 30, gym_days: set[str] | None = None) -> dict[str, Any]:
    """The tab: each day's mood and mindful minutes, this week against last, patterns, the journal and the tools' time."""
    doc = load()
    here = Counter()
    for s in doc["sessions"]:
        here[s["at"][:10]] += s.get("seconds", 0) / 60
    rows = []
    for d in health_days or []:
        m = d.get("metrics") or {}
        v = valence(m)
        rows.append({"date": d.get("date"), "valence": v, "word": word(v), "entries": m.get("mood_entries"), "logged": m.get("mood"),
                     "mindful_minutes": m.get("mindful_minutes"), "here_minutes": round(here.get(d.get("date"), 0), 1) or None,
                     "sleep_hours": m.get("sleep_hours"), "exercise_minutes": m.get("exercise_minutes"), "daylight_minutes": m.get("daylight_minutes"),
                     "alcohol_drinks": m.get("alcohol_drinks"), "caffeine_mg": m.get("caffeine_mg"),
                     # a day with anything logged counts as no drinks when none were logged
                     "logged_any": 1 if any(k in m for k in ("water_ml", "caffeine_mg", "alcohol_drinks")) else None,
                     "gym": None if gym_days is None else d.get("date") in gym_days})
    t = today()
    week = [r for r in rows if r["date"] and r["date"] > (t - timedelta(days=7)).isoformat()]
    before = [r for r in rows if r["date"] and (t - timedelta(days=14)).isoformat() < r["date"] <= (t - timedelta(days=7)).isoformat()]

    def mindful(rs: list[dict[str, Any]]) -> float:
        return round(sum((r["mindful_minutes"] or 0) + (r["here_minutes"] or 0) for r in rs), 1)

    week_v = _avg([r["valence"] for r in week if r["valence"] is not None])
    before_v = _avg([r["valence"] for r in before if r["valence"] is not None])
    return {
        "available": health_days is not None,
        "days": rows[-days:],
        "today": next((r for r in rows if r["date"] == t.isoformat()), None),
        "week": {"valence": week_v, "word": word(week_v), "before": before_v, "mindful_minutes": mindful(week), "mindful_before": mindful(before),
                 "mood_days": sum(1 for r in week if r["valence"] is not None)},
        "patterns": patterns(rows, [h for h in doc.get("habits", []) if not h.get("archived")]),
        "journal_count": len(doc["journal"]),
        "tools_minutes_week": round(sum(s.get("seconds", 0) for s in doc["sessions"] if s["at"][:10] > (t - timedelta(days=7)).isoformat()) / 60, 1),
    }


def journal(limit: int = 30) -> list[dict[str, Any]]:
    """Newest first. Behind the lock (9.2)."""
    return sorted(load()["journal"], key=lambda j: j["at"], reverse=True)[:limit]


def add_journal(kind: str, text: str, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    doc = load()
    entry = {"id": _id(), "at": _now(), "kind": kind, "text": text.strip(), **(extra or {})}
    doc["journal"] = (doc["journal"] + [entry])[-MAX_JOURNAL:]
    save(doc)
    return entry


def delete_journal(entry_id: str) -> bool:
    doc = load()
    kept = [j for j in doc["journal"] if j["id"] != entry_id]
    if len(kept) == len(doc["journal"]):
        return False
    doc["journal"] = kept
    save(doc)
    return True


def add_session(tool: str, seconds: int) -> dict[str, Any]:
    doc = load()
    s = {"id": _id(), "at": _now(), "tool": tool, "seconds": seconds}
    doc["sessions"] = (doc["sessions"] + [s])[-MAX_SESSIONS:]
    save(doc)
    fill_from_health(None)  # a minute on a calming tool ticks the meditation habit at once
    return s


# -- Clarity -------------------------------------------------------------------------------------------------------

def _streak(c: dict[str, Any], on: date) -> int:
    return max(0, (on - date.fromisoformat(c["start"])).days) if c.get("start") else 0


def clarity(on: date | None = None) -> dict[str, Any]:
    """The streak, your best, the last 30 days, urges this week and what sets them off, by time of day."""
    on = on or today()
    c = load()["clarity"]
    streak = _streak(c, on)
    best = max(c.get("best", 0), streak)
    last30 = [(on - timedelta(days=i)).isoformat() for i in range(29, -1, -1)]
    slips = {r["at"][:10] for r in c["resets"]}
    started = c.get("start")
    month = []
    for d in last30:
        status = c["checks"].get(d) or ("slip" if d in slips else ("clear" if started and d >= started and d < on.isoformat() else None))
        month.append({"date": d, "status": status})
    since = (on - timedelta(days=7)).isoformat()
    week_urges = [u for u in c["urges"] if u["at"][:10] > since]
    recent = [u for u in c["urges"] if u["at"][:10] > (on - timedelta(days=60)).isoformat()]
    triggers = Counter(u["trigger"] for u in recent if u.get("trigger"))
    times = Counter(_part(u["at"]) for u in recent)
    milestones = [7, 14, 30, 60, 90, 180, 365]
    nxt = next((m for m in milestones if m > streak), None)
    return {
        "started": started, "streak": streak, "best": best,
        "next": {"days": nxt, "left": nxt - streak} if nxt else None,
        "clear_last_30": sum(1 for m in month if m["status"] == "clear"), "month": month,
        "checked_today": c["checks"].get(on.isoformat()),
        "urges_week": len(week_urges), "rode_out_week": sum(1 for u in week_urges if u.get("outcome") == "rode"),
        "rode_out_all": sum(1 for u in c["urges"] if u.get("outcome") == "rode"),
        "triggers": [{"trigger": k, "count": n} for k, n in triggers.most_common(5)],
        "times": [{"part": p, "count": times.get(p, 0)} for p in ("morning", "afternoon", "evening", "late night")],
        "urges": sorted(c["urges"], key=lambda u: u["at"], reverse=True)[:10],
        "reasons": c["reasons"], "plan": c["plan"],
        "nudge": bool(c.get("nudge")), "risky": risky(c["urges"], on),
    }


def risky(urges: list[dict[str, Any]], on: date, need: int = 3) -> dict[str, Any] | None:
    """The hour urges come most (9.2), from the last 60 days, once there are at least `need` in it; the nudge goes half
    an hour before it."""
    since = (on - timedelta(days=60)).isoformat()
    hours = Counter()
    for u in urges:
        if u["at"][:10] > since:
            try:
                hours[datetime.fromisoformat(u["at"]).hour] += 1
            except ValueError:
                continue
    if not hours:
        return None
    hour, n = max(hours.items(), key=lambda kv: (kv[1], -kv[0]))
    if n < need:
        return None
    at = (datetime.combine(on, datetime.min.time()) + timedelta(hours=hour) - timedelta(minutes=30)).strftime("%H:%M")
    return {"hour": hour, "count": n, "nudge_at": at}


def set_nudge(on: bool) -> dict[str, Any]:
    doc = load()
    doc["clarity"]["nudge"] = on
    save(doc)
    return clarity()


def push_message(now: datetime) -> list[dict[str, Any]]:
    """The Clarity nudge (9.2), if you've turned it on: once a day, half an hour before the hour urges come most, worded
    so the lock screen gives nothing away."""
    from app.push.notifier import message

    c = load()["clarity"]
    if not c.get("nudge") or not c.get("start"):
        return []
    r = risky(c["urges"], now.date())
    if not r:
        return []
    h, m = (int(x) for x in r["nudge_at"].split(":"))
    fire = now.replace(hour=h, minute=m, second=0, microsecond=0)
    if not fire <= now < fire + timedelta(minutes=30):
        return []
    return [message(f"mind:moment:{now.date().isoformat()}", "nudges", "A moment for you", "Check in with yourself.", url="/health?view=mind")]


def _part(at: str) -> str:
    try:
        h = datetime.fromisoformat(at).hour
    except ValueError:
        return "morning"
    return "morning" if 5 <= h < 12 else "afternoon" if h < 17 else "evening" if h < 22 else "late night"


def start(day: str | None = None) -> dict[str, Any]:
    doc = load()
    doc["clarity"]["start"] = day or today().isoformat()
    save(doc)
    return clarity()


def check(status: str, note: str = "") -> dict[str, Any]:
    """Today: clear, or a slip. A slip ends the streak (your best is kept) and it starts again from today."""
    doc = load()
    c = doc["clarity"]
    t = today()
    c["checks"][t.isoformat()] = status
    if status == "slip":
        c["best"] = max(c.get("best", 0), _streak(c, t))
        c["resets"].append({"at": _now(), "note": note[:300]})
        c["start"] = t.isoformat()
    elif not c.get("start"):
        c["start"] = t.isoformat()
    save(doc)
    return clarity()


def urge(trigger: str, outcome: str, note: str = "") -> dict[str, Any]:
    doc = load()
    c = doc["clarity"]
    c["urges"] = (c["urges"] + [{"id": _id(), "at": _now(), "trigger": trigger, "outcome": outcome, "note": note[:300]}])[-MAX_URGES:]
    save(doc)
    if outcome == "slip":
        return check("slip", note)
    return clarity()


def set_plan(reasons: list[str], plan: list[str]) -> dict[str, Any]:
    doc = load()
    doc["clarity"]["reasons"] = [r.strip() for r in reasons if r.strip()][:12]
    doc["clarity"]["plan"] = [p.strip() for p in plan if p.strip()][:12]
    save(doc)
    return clarity()


# -- habits (9.2) --------------------------------------------------------------------------------------------------

WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def _due(h: dict[str, Any], d: date) -> bool:
    """9.8: a habit can be for some days only (0 = Monday); none set means every day."""
    days = h.get("days") or []
    return not days or d.weekday() in days


def _habit_stats(h: dict[str, Any], on: date) -> dict[str, Any]:
    done = set(h.get("done", []))
    created = h.get("created", on.isoformat())
    # The streak counts the habit's own days: a day it isn't for neither adds to it nor breaks it,
    # and today not done yet doesn't break it either.
    streak, d = 0, on if on.isoformat() in done else on - timedelta(days=1)
    first = date.fromisoformat(min([created, *done])) - timedelta(days=1)  # days ticked from before it was added count too
    while d > first:
        if d.isoformat() in done:
            streak += 1
        elif _due(h, d):
            break
        d -= timedelta(days=1)
    best, run = 0, 0
    if done:
        d, last = min(date.fromisoformat(min(done)), date.fromisoformat(created)), max(on, date.fromisoformat(max(done)))
        while d <= last:
            if d.isoformat() in done:
                run += 1
                best = max(best, run)
            elif _due(h, d) and d < on:
                run = 0
            d += timedelta(days=1)
    month = [on - timedelta(days=i) for i in range(29, -1, -1)]
    span = [x for x in month if x.isoformat() >= created and _due(h, x)]
    days = sorted(h.get("days") or [])
    goal = goal_of(h)
    return {"id": h["id"], "name": h["name"], "created": created, "streak": streak, "best": best, "today": on.isoformat() in done,
            "days": days, "due_today": _due(h, on), "goal_days": goal, "to_go": max(0, goal - streak) if goal else None,
            "when": "Every day" if not days or len(days) == 7 else ("Weekdays" if days == [0, 1, 2, 3, 4] else
                    "Weekends" if days == [5, 6] else ", ".join(WEEKDAYS[i] for i in days)),
            "month": [{"date": x.isoformat(), "done": x.isoformat() in done, "due": _due(h, x)} for x in month],
            "rate": round(100 * sum(1 for x in span if x.isoformat() in done) / len(span)) if span else 0}


def habits(on: date | None = None) -> list[dict[str, Any]]:
    on = on or today()
    return [_habit_stats(h, on) for h in load()["habits"] if not h.get("archived")]


# 12.45: a habit kept for its goal (30 days in a row unless you choose otherwise) closes out by itself, into the
# Achieved list. None (0 when set) is a habit with no end. A day it isn't for (9.8) neither counts nor breaks the run.
DEFAULT_GOAL_DAYS = 30


def goal_of(h: dict[str, Any]) -> int | None:
    goal = h.get("goal_days", DEFAULT_GOAL_DAYS)
    return int(goal) if goal else None


def _close_out(doc: dict[str, Any], on: date) -> list[str]:
    """Close out each habit whose run has reached its goal; returns their names."""
    closed = []
    for h in doc["habits"]:
        if h.get("archived") or not goal_of(h):
            continue
        stats = _habit_stats(h, on)
        if stats["streak"] >= goal_of(h):
            h["archived"] = True
            h["achieved"] = {"on": on.isoformat(), "streak": stats["streak"], "goal": goal_of(h), "auto": True}
            closed.append(h["name"])
    return closed


def achieve_habit(habit_id: str) -> list[dict[str, Any]] | None:
    """Close a habit out as achieved now, by hand, whatever its run."""
    doc = load()
    h = _habit(doc, habit_id)
    if h is None:
        return None
    on = today()
    h["archived"] = True
    h["achieved"] = {"on": on.isoformat(), "streak": _habit_stats(h, on)["streak"], "goal": goal_of(h), "auto": False}
    save(doc)
    return habits()


def achieved_habits() -> list[dict[str, Any]]:
    """Habits closed out as achieved, newest first, with each earlier time too (a habit kept going and achieved again)."""
    out = []
    for h in load()["habits"]:
        for a in [*(h.get("achievements") or []), *([h["achieved"]] if h.get("achieved") else [])]:
            out.append({"id": h["id"], "name": h["name"], "on": a["on"], "streak": a.get("streak", 0), "goal": a.get("goal"),
                        "auto": bool(a.get("auto")), "days_done": len(h.get("done", [])), "current": a is h.get("achieved")})
    return sorted(out, key=lambda a: a["on"], reverse=True)


def _clean_days(days: list[int] | None) -> list[int]:
    out = sorted({int(d) for d in days or [] if 0 <= int(d) <= 6})
    return [] if len(out) == 7 else out


def add_habit(name: str, days: list[int] | None = None, goal_days: int | None = DEFAULT_GOAL_DAYS) -> list[dict[str, Any]]:
    doc = load()
    doc["habits"].append({"id": _id(), "name": name.strip(), "created": today().isoformat(), "done": [], "days": _clean_days(days),
                          "goal_days": goal_days or 0})
    doc["habits"] = doc["habits"][-50:]
    save(doc)
    return habits()


def _habit(doc: dict[str, Any], habit_id: str) -> dict[str, Any] | None:
    return next((h for h in doc["habits"] if h["id"] == habit_id and not h.get("archived")), None)


def mark_habit(habit_id: str, done: bool, day: str | None = None) -> list[dict[str, Any]] | None:
    doc = load()
    h = _habit(doc, habit_id)
    if h is None:
        return None
    d = day or today().isoformat()
    days = set(h.get("done", []))
    (days.add if done else days.discard)(d)
    h["done"] = sorted(days)[-1500:]
    # 12.30: a day unticked by hand stays unticked, even with mindful minutes in Health that day.
    off = set(h.get("unticked", []))
    (off.discard if done else off.add)(d)
    h["unticked"] = sorted(off)[-400:]
    _close_out(doc, today())
    save(doc)
    return habits()


# 12.30: a meditation habit ticks itself on days Apple Health has mindful minutes (the Mindfulness app, Headspace,
# Calm, or SirisOS's own breathing and grounding tools).
MINDFUL_HABIT = re.compile(r"meditat|mindful|breath", re.I)


def fill_from_health(health_days: list[dict[str, Any]] | None) -> int:
    """Tick meditation habits on days with mindful minutes; returns how many days were ticked."""
    doc = load()
    here = {s["at"][:10] for s in doc["sessions"] if s.get("seconds", 0) >= 60}
    mindful = {str(d.get("date")) for d in health_days or [] if ((d.get("metrics") or {}).get("mindful_minutes") or 0) >= 1} | here
    ticked = 0
    for h in doc["habits"]:
        if h.get("archived") or not MINDFUL_HABIT.search(h.get("name", "")):
            continue
        done, off = set(h.get("done", [])), set(h.get("unticked", []))
        new = {d for d in mindful if d and d not in done and d not in off and d <= today().isoformat()}
        if new:
            h["done"] = sorted(done | new)[-1500:]
            ticked += len(new)
    if ticked:
        _close_out(doc, today())
        save(doc)
    return ticked


# NEXT_VERSION: every place that shows or reminds about habits asks first, so the meditation one is ticked without the
# habits page having been opened. SirisAI is asked at most every ten minutes, or at once after Apple Health sends more.
LOOK_EVERY = 600.0
RETRY_AFTER = 60.0
_look_at = 0.0


def health_arrived() -> None:
    """Apple Health has just sent something: look at the next chance."""
    global _look_at
    _look_at = 0.0


async def tick_from_health(hub: Any, timeout: float = 4.0) -> None:
    """Fill the meditation habit from the last two weeks' mindful minutes, if there is one. Never raises for a caller."""
    global _look_at
    if time.monotonic() < _look_at or not any(
            MINDFUL_HABIT.search(h.get("name", "")) and not h.get("archived") for h in load()["habits"]):
        return
    from app.hub import sirisai_api

    _look_at = time.monotonic() + RETRY_AFTER  # so others don't ask as well meanwhile, and a failure is tried again soon
    body = await sirisai_api.get(hub, "/siris/hub/v1/health/days", params={"days": 14}, timeout=timeout)
    if body is None:
        fill_from_health(None)  # SirisOS's own calming tools still count
        return
    _look_at = time.monotonic() + LOOK_EVERY
    if not body.get("guest_mode"):
        fill_from_health(list(body.get("days") or []))


def change_habit(habit_id: str, name: str | None = None, archived: bool | None = None,
                 days: list[int] | None = None, move: int | None = None, goal_days: int | None = None) -> list[dict[str, Any]] | None:
    """Rename, change the days, stop or (11.10) bring back a stopped one, and move it up or down the list."""
    doc = load()
    h = _habit(doc, habit_id) if archived is not False else next((x for x in doc["habits"] if x["id"] == habit_id), None)
    if h is None:
        return None
    if name:
        h["name"] = name.strip()
    if days is not None:
        h["days"] = _clean_days(days)
    if goal_days is not None:
        h["goal_days"] = goal_days  # 0: no end
    if archived:
        h["archived"] = True
    elif archived is False:
        h.pop("archived", None)
        if h.get("achieved"):  # 12.45: kept going after achieving it: the achievement stays in the list
            h.setdefault("achievements", []).append(h.pop("achieved"))
            if goal_days is None and goal_of(h) and _habit_stats(h, today())["streak"] >= goal_of(h):
                h["goal_days"] = 0  # its run already meets the goal, so it would close again at once: no end now
    if move:
        live = [x for x in doc["habits"] if not x.get("archived")]
        i = live.index(h)
        j = i + (1 if move > 0 else -1)
        if 0 <= j < len(live):
            a, b = doc["habits"].index(live[i]), doc["habits"].index(live[j])
            doc["habits"][a], doc["habits"][b] = doc["habits"][b], doc["habits"][a]
    save(doc)
    return habits()


def stopped_habits() -> list[dict[str, Any]]:
    """The habits you stopped tracking (11.10), newest last, to bring one back with its history."""
    return [{"id": h["id"], "name": h["name"], "days_done": len(h.get("done", []))} for h in load()["habits"]
            if h.get("archived") and not h.get("achieved")]


def week(days: list[dict[str, Any]], monday: date, today_: date) -> dict[str, Any] | None:
    """The review's line (9.4): this week's mood and mindful minutes from Apple Health against last week's, and each
    habit's ticks this week. None when there's nothing to say."""
    this = [d for d in days if monday.isoformat() <= d.get("date", "") <= today_.isoformat()]
    last = [d for d in days if (monday - timedelta(days=7)).isoformat() <= d.get("date", "") < monday.isoformat()]

    def mood(ds):
        return _avg([v for d in ds if (v := valence(d.get("metrics") or {})) is not None])

    def mindful(ds):
        return round(sum((d.get("metrics") or {}).get("mindful_minutes") or 0 for d in ds))

    now_v, before_v = mood(this), mood(last)
    out_days = (today_ - monday).days + 1
    habits_out = []
    for h in load().get("habits", []):
        if h.get("archived"):
            continue
        start = max(monday.isoformat(), h.get("created", monday.isoformat()))
        possible = sum(1 for i in range(out_days) if (monday + timedelta(days=i)).isoformat() >= start)
        if possible:
            habits_out.append({"name": h["name"], "done": sum(1 for d in h.get("done", []) if start <= d <= today_.isoformat()), "of": possible})
    if now_v is None and not mindful(this) and not habits_out:
        return None
    return {"mood": now_v, "word": word(now_v), "mood_before": before_v, "mindful_minutes": mindful(this), "mindful_before": mindful(last), "habits": habits_out}
