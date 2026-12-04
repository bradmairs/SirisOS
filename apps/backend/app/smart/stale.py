"""Tasks that keep slipping (12.12).

A SirisOS task put off four or more times, or three weeks or more overdue, stops being quietly moved along: SirisOS
asks once what to do with it.

- **Do it today**: due today (the plan for the day finds it a slot).
- **Make it smaller**: a first step goes on today as its own task, and the task itself moves to next week.
- **Let it go**: done, marked dropped (kept, so it's in Done).

A triaged task isn't asked about again for 30 days. Monday mornings, a notification says how many are waiting.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from app.tasks import service, store

SNOOZES = 4
OVERDUE_DAYS = 21
QUIET_DAYS = 30
PUSH_HOUR = 8


def _quiet(t: store.Task, on: date) -> bool:
    return bool(t.triaged) and date.fromisoformat(t.triaged[:10]) > on - timedelta(days=QUIET_DAYS)


def why(t: store.Task, on: date) -> str | None:
    if t.done_at or t.dropped or not t.due or _quiet(t, on):
        return None
    late = (on - date.fromisoformat(t.due)).days
    if t.snoozes >= SNOOZES:
        return f"Put off {t.snoozes} times"
    if late >= OVERDUE_DAYS:
        return f"{late // 7} weeks overdue" if late >= 14 else f"{late} days overdue"
    return None


def slipping(on: date | None = None) -> list[dict[str, Any]]:
    on = on or service.today()
    out = []
    for t in store.load().tasks:
        reason = why(t, on)
        if reason:
            out.append({"id": f"sirisos:{t.id}", "title": t.title, "due": t.due, "snoozes": t.snoozes, "why": reason,
                        "step": first_step(t.title)})
    return sorted(out, key=lambda x: (-x["snoozes"], x["due"] or ""))


def first_step(title: str) -> str:
    """A small first step, worded from the task: a start you could do in ten minutes."""
    t = title.strip().rstrip(".")
    low = t.lower()
    for verb, step in (("call ", "Find the number for {}"), ("book ", "Look up times for {}"), ("buy ", "Choose which {} to get"),
                       ("fix ", "Work out what's needed to fix {}"), ("sort ", "Spend 10 minutes sorting {}"),
                       ("clean ", "Clean one part of {}"), ("write ", "Write the first paragraph of {}"),
                       ("email ", "Draft the email to {}"), ("organise ", "List what {} needs"), ("plan ", "Jot down three ideas for {}")):
        if low.startswith(verb):
            return step.format(t[len(verb):])
    return f"10 minutes on: {t}"


def triage(task_id: str, action: str, step: str | None = None, on: date | None = None) -> dict[str, Any]:
    on = on or service.today()
    doc = store.load()
    t = service._own(doc, task_id)
    before = t.model_copy()
    stamp = store.now()
    if action == "today":
        t.due, t.reminded_for, t.triaged = on.isoformat(), None, stamp
        result = {"action": "today", "text": f"{t.title}: on today's plan"}
    elif action == "smaller":
        small = store.Task(title=(step or first_step(t.title)).strip()[:300], due=on.isoformat(), area=t.area, created_at=stamp,
                           notes=f"First step of: {t.title}")
        doc.tasks.append(small)
        t.due, t.reminded_for, t.triaged = (on + timedelta(days=7)).isoformat(), None, stamp
        result = {"action": "smaller", "step": f"sirisos:{small.id}", "text": f"Today: {small.title}. {t.title} moved to next week."}
    elif action == "drop":
        t.done_at, t.dropped, t.triaged = stamp, True, stamp
        result = {"action": "drop", "text": f"Let go of {t.title}"}
    else:
        raise ValueError("The action is today, smaller or drop.")
    store.save(doc)
    service._changed(before, t, "you", f"keeps slipping: {action}")  # noqa: SLF001
    return result


async def push_messages(hub: Any, local: datetime) -> list[dict[str, Any]]:
    """Monday morning: how many tasks keep slipping (once a week)."""
    if local.weekday() != 0 or local.hour < PUSH_HOUR:
        return []
    found = slipping(local.date())
    if not found:
        return []
    from app.push.notifier import message

    week = local.date().isocalendar()
    first = found[0]["title"]
    more = f" and {len(found) - 1} more" if len(found) > 1 else ""
    return [message(f"stale-tasks:{week.year}-W{week.week:02d}", "brief", f"{len(found)} task{'s keep' if len(found) != 1 else ' keeps'} slipping",
                    f"{first}{more}: do it today, make it smaller, or let it go.", "/tasks?view=slipping")]
