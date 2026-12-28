"""Tasks (2.9; only SirisOS's own since 4.4): the few things to get done,
added on the Tasks screen, by the wrap-up's top 3, by voice or by "remind me
to…" in quick capture, with a due date, an optional time and a repeat. A
repeating task moves to its next date when ticked.

Since 12.91.0 the list is Apple Reminders, once the iPhone app is allowed to use it (reminders.py): what's here is a
copy that goes both ways. It never mirrors the open `- [ ]` tasks in Siris notes or SirisAI's reminders. A project's page still shows
its note's own tasks, and ticking one there (`siris:` ids) ticks it in the
note. Each task comes back in one of these groups: overdue, today, this
week, later or someday.
"""

from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta
from typing import Any

from app import quiet
from app.brief.service import zone
from app.hub import sirisai_api
from app.hub.service import Hub
from app.tasks import reminders, store

GROUPS = ("overdue", "today", "week", "later", "someday")
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


def today() -> date:
    return datetime.now(zone()).date()


def group_of(due: date | None, on: date) -> str:
    if due is None:
        return "someday"
    if due < on:
        return "overdue"
    if due == on:
        return "today"
    if due <= on + timedelta(days=6):
        return "week"
    return "later"


# -- "remind me to…" ---------------------------------------------------------------

_LEAD = re.compile(r"^\s*(?:remind me to|remind me|todo:?|to do:?|task:?)\s+", re.I)
_TIME = re.compile(r"\b(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b|\bat\s+(\d{1,2}):(\d{2})\b", re.I)
_REPEAT = re.compile(r"\b(every\s+(?:day|weekday|week|fortnight|month)|daily|weekly|fortnightly|monthly|on weekdays)\b", re.I)
_ON = re.compile(r"\b(?:on\s+)?(today|tonight|tomorrow|next week|this weekend|" + "|".join(WEEKDAYS) + r")\b", re.I)
_DATE = re.compile(r"\b(?:on\s+)?(\d{1,2})[/.](\d{1,2})(?:[/.](\d{2,4}))?\b")


def is_task_text(text: str) -> bool:
    return bool(_LEAD.match(text))


def parse(text: str, on: date | None = None) -> store.Task:
    """'remind me to call the plumber tomorrow at 9am' -> a task due tomorrow 09:00.
    Understands today/tonight/tomorrow/a weekday/next week/this weekend, d/m dates,
    a time (9am, 5:30pm, at 17:00) and every day/weekday/week/fortnight/month."""
    on = on or today()
    rest = _LEAD.sub("", text.strip())
    due: date | None = None
    at: str | None = None
    repeat: store.Repeat = "none"

    if m := _REPEAT.search(rest):
        word = m.group(1).lower()
        repeat = ("daily" if "day" in word and "week" not in word else "weekdays" if "weekday" in word else
                  "fortnightly" if "fortnight" in word else "monthly" if "month" in word else "weekly")
        rest = rest[:m.start()] + rest[m.end():]
        due = on
    if m := _TIME.search(rest):
        if m.group(1):
            hour, minute, mer = int(m.group(1)), int(m.group(2) or 0), m.group(3).lower()
            hour = hour % 12 + (12 if mer == "pm" else 0)
        else:
            hour, minute = int(m.group(4)), int(m.group(5))
        if 0 <= hour < 24 and 0 <= minute < 60:
            at = f"{hour:02d}:{minute:02d}"
            rest = rest[:m.start()] + rest[m.end():]
            due = due or on
    if m := _ON.search(rest):
        word = m.group(1).lower()
        if word in ("today", "tonight"):
            due = on
            at = at or ("19:00" if word == "tonight" else None)
        elif word == "tomorrow":
            due = on + timedelta(days=1)
        elif word == "next week":
            due = on + timedelta(days=7 - on.weekday())
        elif word == "this weekend":
            due = on + timedelta(days=max(0, 5 - on.weekday()))
        else:
            ahead = (WEEKDAYS.index(word) - on.weekday()) % 7 or 7
            due = on + timedelta(days=ahead)
        rest = rest[:m.start()] + rest[m.end():]
    elif m := _DATE.search(rest):
        try:
            year = int(m.group(3)) if m.group(3) else on.year
            year += 2000 if year < 100 else 0
            due = date(year, int(m.group(2)), int(m.group(1)))
            if not m.group(3) and due < on:
                due = date(year + 1, due.month, due.day)
            rest = rest[:m.start()] + rest[m.end():]
        except ValueError:
            pass
    title = re.sub(r"\s{2,}", " ", rest).strip(" ,.-") or text.strip()
    return store.Task(title=title[:1].upper() + title[1:], due=due.isoformat() if due else None, time=at, repeat=repeat, created_at=store.now())


def due_today_unless_said(task: store.Task, on: date | None = None) -> store.Task:
    """A new task with no date is for today (8.21): set a date, or clear it for "someday", to change that."""
    if task.due is None:
        task.due = (on or today()).isoformat()
    return task


# -- the list ----------------------------------------------------------------------

# Words that make an unlabelled task work (4.9): Home shows work tasks in work hours, the rest after.
WORK_WORDS = re.compile(
    r"\b(gvw|cmp|client|council|project|report|rfi|drawings?|design|tender|proposal|invoice|timesheet|cpd|"
    r"meeting|minutes|review|submission|deliverable|spec(ification)?|scope|site visit|hydraulic|sewer|"
    r"stormwater|water main|pump station|catchment|civil 3d|12d|autocad|boss|manager|colleague|email \w+ re)\b", re.I)


def area_of(title: str, detail: str | None = None, set_to: str | None = None) -> str:
    """"work" or "personal": what the task says it is, else a guess from its words."""
    if set_to in ("work", "personal"):
        return set_to
    return "work" if WORK_WORDS.search(f"{title} {detail or ''}") else "personal"

def _key_siris(t: dict[str, Any]) -> str:
    return f"siris:{t.get('note')}|{t.get('task')}"


def _snoozed(doc: store.TasksDocument, key: str) -> date | None:
    o = doc.overlays.get(key)
    return date.fromisoformat(o.snoozed_until) if o and o.snoozed_until else None


def weekend(on: date) -> bool:
    return on.weekday() >= 5


async def collect(hub: Hub, on: date | None = None, include_work: bool | None = None) -> dict[str, Any]:
    """{groups: {overdue: [...], ...}, counts}: SirisOS's own open tasks.

    9.51: on a Saturday or Sunday, work tasks are left out (`hidden_work` says how many), so Home, the timeline,
    nudges and the widget don't put work in front of you at the weekend. 12.96.0: the same in your time off. `include_work=True` keeps them (the Tasks
    page's "show them", and the Sunday review, which plans the week ahead)."""
    on = on or today()
    if include_work is None:
        from app.home import schedule

        include_work = not (weekend(on) or schedule.day_off(on))
    doc = store.load()
    items: list[dict[str, Any]] = []
    marks = reminders.marks()

    for t in doc.tasks:
        if t.done_at:
            continue
        due = date.fromisoformat(t.due) if t.due else None
        items.append({"id": f"sirisos:{t.id}", "source": "sirisos", "title": t.title, "detail": t.notes or None,
                      "due": t.due, "time": t.time, "repeat": t.repeat, "every_days": t.every_days, "group": group_of(due, on),
                      "area": area_of(t.title, t.notes, t.area), "area_set": t.area is not None,
                      "project": t.project, "project_set": t.project_by == "you",
                      **(marks.get(t.id) or {"list": None, "repeat_words": None, "waiting": False})})

    def order(i: dict[str, Any]) -> tuple:
        return (i["due"] is None, i["due"] or "", i.get("time") or "99:99", (i["title"] or "").lower())

    hidden = 0
    if not include_work:
        hidden = sum(1 for i in items if i["area"] == "work")
        items = [i for i in items if i["area"] != "work"]
    groups = {g: sorted((i for i in items if i["group"] == g), key=order) for g in GROUPS}
    return {"date": on.isoformat(), "groups": groups, "counts": {g: len(v) for g, v in groups.items()}, "hidden_work": hidden,
            "weekend": weekend(on), "reminders": bool(marks) or reminders.on()}


def done_today(on: date | None = None) -> list[dict[str, Any]]:
    """SirisOS tasks ticked today (local), for the evening wrap-up."""
    on = on or today()
    out = []
    for t in store.load().tasks:
        if t.done_at and datetime.fromisoformat(t.done_at).astimezone(zone()).date() == on:
            out.append({"id": f"sirisos:{t.id}", "title": t.title})
    return out


# -- actions -------------------------------------------------------------------------

class NotFound(Exception):
    pass


def add(task: store.Task) -> store.Task:
    doc = store.load()
    task.created_at = task.created_at or store.now()
    doc.tasks.append(task)
    store.save(doc)
    _changed(None, task)
    return task


def _changed(before: store.Task | None, after: store.Task, by: str = "you", why: str = "") -> None:
    """12.12: what changed on a task, for its history (never stops the change itself)."""
    try:
        from app.smart import history

        history.task_change(before, after, by, why)
    except Exception:  # noqa: BLE001
        quiet.note()
        pass


def _own(doc: store.TasksDocument, task_id: str) -> store.Task:
    found = next((t for t in doc.tasks if f"sirisos:{t.id}" == task_id), None)
    if found is None:
        raise NotFound(task_id)
    return found


def update(task_id: str, changes: dict[str, Any]) -> store.Task:
    doc = store.load()
    t = _own(doc, task_id)
    merged = store.Task.model_validate({**t.model_dump(), **{k: v for k, v in changes.items() if k in ("title", "due", "time", "notes", "repeat", "area", "every_days", "project")}})
    if "project" in changes:
        merged.project, merged.project_by = (changes["project"] or "").strip() or None, "you"
    doc.tasks = [merged if x.id == t.id else x for x in doc.tasks]
    store.save(doc)
    _changed(t, merged)
    return merged


def delete(task_id: str, undoing: bool = False) -> None:
    """Take it off the list, and out of Reminders. `undoing`: it was only just added, so a reminder you already had stays."""
    doc = store.load()
    t = _own(doc, task_id)
    doc.tasks = [x for x in doc.tasks if x.id != t.id]
    store.save(doc)
    (reminders.undone if undoing else reminders.deleted)([t.id])


async def complete(hub: Hub, task_id: str, *, note: str | None = None, title: str | None = None) -> dict[str, Any]:
    """Tick a task wherever it lives. A repeating SirisOS task moves to its next date instead."""
    result = await _complete(hub, task_id, note=note, title=title)
    from app.trends import log

    log.task_done()  # the year view counts it (4.1)
    return result


async def _complete(hub: Hub, task_id: str, *, note: str | None = None, title: str | None = None) -> dict[str, Any]:
    if task_id.startswith("sirisos:"):
        doc = store.load()
        t = _own(doc, task_id)
        before = t.model_copy()
        if t.repeat != "none":
            base = date.fromisoformat(t.due) if t.due else today()
            nxt = store.next_due(max(base, today()) if base < today() else base, t.repeat, t.every_days)
            t.due, t.reminded_for = nxt.isoformat(), None
            store.save(doc)
            reminders.ticked(t.id)
            _changed(before, t, "SirisOS", "done: the repeat rolled on")
            return {"id": task_id, "action": "repeated", "next_due": t.due}
        t.done_at = store.now()
        store.save(doc)
        _changed(before, t, "you", "done")
        return {"id": task_id, "action": "done"}
    if task_id.startswith("siris:"):
        note_title, _, task_text = task_id[len("siris:"):].partition("|")
        result = await sirisai_api.post(hub, "/siris/brain/done", json={"note": note or note_title, "task": title or task_text})
        return {"id": task_id, "action": (result or {}).get("action", "done")}
    if task_id.startswith("reminder:"):
        await sirisai_api.post(hub, f"/siris/hub/v1/reminders/{task_id.split(':', 1)[1]}/done")
        return {"id": task_id, "action": "done"}
    raise NotFound(task_id)


def many(ids: list[str], action: str, until: str | None = None, area: str | None = None,
         project: str | None = None) -> dict[str, Any]:
    """12.65: the same thing to several of SirisOS's own tasks, in one save: done, delete, move (to a date, or no date
    with until None), area, or project (None for not in one). Ones that have gone since are skipped and counted."""
    from app.smart import history

    doc = store.load()
    wanted = set(ids)
    picked = [t for t in doc.tasks if f"sirisos:{t.id}" in wanted and not t.done_at]
    told: list[tuple[store.Task, store.Task, str, str]] = []
    finished = 0
    rolled: list[str] = []
    for t in picked:
        before = t.model_copy()
        if action == "done" and t.repeat != "none":
            base = date.fromisoformat(t.due) if t.due else today()
            t.due, t.reminded_for = store.next_due(max(base, today()), t.repeat, t.every_days).isoformat(), None
            told.append((before, t, "SirisOS", "done: the repeat rolled on"))
            rolled.append(t.id)
            finished += 1
        elif action == "done":
            t.done_at = store.now()
            told.append((before, t, "you", "done"))
            finished += 1
        elif action == "move":
            if t.due and until and until > t.due:
                t.snoozes += 1
            t.due, t.reminded_for = until, None
            if until is None:
                t.time = None
            told.append((before, t, "you", "moved"))
        elif action == "area":
            t.area = area  # type: ignore[assignment]
            told.append((before, t, "you", ""))
        elif action == "project":
            t.project, t.project_by = project, "you"
            told.append((before, t, "you", ""))
    if action == "delete":
        gone = {t.id for t in picked}
        doc.tasks = [t for t in doc.tasks if t.id not in gone]
    if picked:
        store.save(doc)
    if action == "delete":
        reminders.deleted([t.id for t in picked])
    for task_id in rolled:
        reminders.ticked(task_id)
    for row in told:
        try:
            history.task_change(*row)
        except Exception:  # noqa: BLE001 - never stops the change itself
            quiet.note()
            pass
    if finished:
        from app.trends import log

        for _ in range(finished):
            log.task_done()
    return {"changed": len(picked), "missing": len(wanted) - len(picked)}


def snooze(task_id: str, until: date, at: str | None = None) -> dict[str, Any]:
    doc = store.load()
    if task_id.startswith("sirisos:"):
        t = _own(doc, task_id)
        before = t.model_copy()
        if t.due and until.isoformat() > t.due:
            t.snoozes += 1  # 12.12: put off again
        t.due, t.reminded_for = until.isoformat(), None
        if at:
            t.time = at
        _changed(before, t, "you", "snoozed")
    else:
        doc.overlays[task_id] = store.Overlay(snoozed_until=until.isoformat())
    store.save(doc)
    return {"id": task_id, "snoozed_until": until.isoformat()}


def snooze_target(when: str, on: date | None = None) -> date:
    on = on or today()
    if when == "tomorrow":
        return on + timedelta(days=1)
    if when == "weekend":
        return on + timedelta(days=max(1, 5 - on.weekday()) if on.weekday() < 5 else 7)
    if when == "next-week":
        return on + timedelta(days=7 - on.weekday())
    return date.fromisoformat(when)


def due_now(now: datetime | None = None) -> list[store.Task]:
    """SirisOS tasks whose time has come and that haven't been notified yet (for push). Not ones whose time is in Apple
    Reminders: it gives the alert (12.91.0)."""
    now = (now or datetime.now(zone())).astimezone(zone())
    out = []
    apple = reminders.loaded()
    for t in store.load().tasks:
        if t.done_at or not t.due or not t.time:
            continue
        if weekend(now.date()) and area_of(t.title, t.notes, t.area) == "work":
            continue  # 9.51: no work reminders at the weekend
        if reminders.reached(t, apple):
            continue
        at = datetime.combine(date.fromisoformat(t.due), time.fromisoformat(t.time), zone())
        if at <= now < at + timedelta(hours=6) and t.reminded_for != f"{t.due}T{t.time}":
            out.append(t)
    return out


def mark_reminded(task_ids: list[str]) -> None:
    doc = store.load()
    for t in doc.tasks:
        if t.id in task_ids:
            t.reminded_for = f"{t.due}T{t.time}"
    store.save(doc)
