"""SirisOS's own tasks (tasks.json): ones added here or by "remind me…" in
quick capture, with an optional due date and time and a repeat. Tasks that
live elsewhere (Siris notes, SirisAI reminders) keep their home; only how
they're snoozed here is remembered, under `overlays`."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Literal

from pydantic import BaseModel, Field

from app.services import json_store

Repeat = Literal["none", "daily", "weekdays", "weekly", "fortnightly", "monthly", "every"]


class Task(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:12])
    title: str = Field(min_length=1, max_length=300)
    due: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    time: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    notes: str = Field(default="", max_length=2000)
    repeat: Repeat = "none"
    every_days: int | None = Field(default=None, ge=1, le=730)  # 12.12: with repeat "every", e.g. a haircut every 49 days
    # Work or personal, for Home's work hours and evenings (4.9); None lets service.area_of guess.
    area: Literal["work", "personal"] | None = None
    created_at: str = ""
    done_at: str | None = None
    reminded_for: str | None = None  # the due date+time a notification already went out for
    # 12.12: how many times it's been put off, and when it was last triaged ("keeps slipping"); `dropped` is let go.
    snoozes: int = 0
    triaged: str | None = None
    dropped: bool = False
    # NEXT_VERSION: the Siris project it's for, in SirisOS only (never sent to Reminders), and who put it there. "you"
    # with no project is "not in one", so it isn't sorted again.
    project: str | None = Field(default=None, max_length=200)
    project_by: Literal["you", "siris"] | None = None


class Overlay(BaseModel):
    snoozed_until: str | None = None


class TasksDocument(BaseModel):
    tasks: list[Task] = []
    overlays: dict[str, Overlay] = {}


def _path():
    return json_store.data_path("SIRISOS_TASKS_PATH", "tasks.json")


def load() -> TasksDocument:
    return TasksDocument.model_validate(json_store.read(_path(), {}))


def save(doc: TasksDocument) -> TasksDocument:
    # Done one-off tasks are kept 60 days, for the wrap-up and the weekly review.
    cutoff = (datetime.now(timezone.utc) - timedelta(days=60)).isoformat()
    gone = [t for t in doc.tasks if t.done_at and t.done_at < cutoff]
    doc.tasks = [t for t in doc.tasks if not t.done_at or t.done_at >= cutoff]
    if gone:
        _log_done(gone)
    json_store.write(_path(), doc.model_dump())
    return doc


def _done_path():
    return json_store.data_path("SIRISOS_TASKS_DONE_PATH", "tasks-done.json")


def _log_done(tasks: list[Task]) -> None:
    """12.12: one-off tasks done long ago, kept as title and date so repeats can still be noticed."""
    rows = json_store.read(_done_path(), {}).get("done", [])
    rows += [{"title": t.title, "done_at": t.done_at, "dropped": bool(t.dropped)} for t in tasks if t.repeat == "none"]
    json_store.write(_done_path(), {"done": rows[-3000:]})


def done_log() -> list[dict]:
    return json_store.read(_done_path(), {}).get("done", [])


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def next_due(due: date, repeat: Repeat, every_days: int | None = None) -> date:
    """The next occurrence after `due` (monthly keeps the day, clamped to month end; "every" is every_days later)."""
    if repeat == "every":
        return due + timedelta(days=every_days or 30)
    if repeat == "daily":
        return due + timedelta(days=1)
    if repeat == "weekdays":
        nxt = due + timedelta(days=1)
        while nxt.weekday() >= 5:
            nxt += timedelta(days=1)
        return nxt
    if repeat == "weekly":
        return due + timedelta(days=7)
    if repeat == "fortnightly":
        return due + timedelta(days=14)
    if repeat == "monthly":
        year, month = (due.year + 1, 1) if due.month == 12 else (due.year, due.month + 1)
        for day in range(due.day, 27, -1):
            try:
                return date(year, month, day)
            except ValueError:
                continue
        return date(year, month, min(due.day, 28))
    return due
