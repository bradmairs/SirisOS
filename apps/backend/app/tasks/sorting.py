"""Tasks into your projects (NEXT_VERSION), in SirisOS only: nothing here is ever sent to Apple Reminders.

A task goes in a project when, in this order:
1. you put it there (or took it out): never changed after that;
2. its words, or the name of its Reminders list, name the project or one of its aliases;
3. SirisAI's own model says it clearly belongs. Each task is asked about once, and again only if its words or your
   projects change.

Only the projects on the Projects page: work ones aren't there.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
from typing import Any

from app.hub.service import Hub
from app.tasks import reminders, store

logger = logging.getLogger(__name__)
FINISHED = ("done", "finished", "archived", "complete", "completed")
BATCH = 40
BATCHES = 5  # a run: the first one, after the move, may have hundreds
_busy = threading.Lock()


def by_name(t: store.Task, list_name: str | None, projects: list[dict[str, Any]]) -> str | None:
    """The project its words name; the longest name when two do ("Home Lab Rebuild" over "Home Lab")."""
    from app.siris_projects.service import mentions, names

    found = [(len(w), p["title"]) for p in projects for w in names(p) if mentions(t.title, [w]) or mentions(t.notes, [w]) or mentions(list_name, [w])]
    return max(found)[1] if found else None


def _prompt(tasks: list[tuple[store.Task, str | None]], projects: list[dict[str, Any]]) -> str:
    lines = [f"- {p['title']}" + (f" (also called {', '.join(p['aliases'])})" if p.get("aliases") else "") for p in projects]
    rows = [f"{n}. {t.title[:160]}" + (f" [list: {name}]" if name else "") + (f" ({t.notes[:120]})" if t.notes else "") for n, (t, name) in enumerate(tasks, 1)]
    return ("Sort to-do items into someone's projects. Most items belong to none. Only match one when it is clearly part of that project's "
            "work; if you aren't sure, leave it out.\n\nProjects:\n" + "\n".join(lines) + "\n\nItems:\n" + "\n".join(rows)
            + '\n\nAnswer with only a JSON object of item number to the exact project name, for example {"3": "' + projects[0]["title"].replace('"', "'") + '"}. '
            "Answer {} when none match.")


def read_answer(text: str | None, count: int, projects: list[dict[str, Any]]) -> dict[int, str] | None:
    """{place in the batch: project}. None when it isn't an answer at all, so it's asked again another time."""
    m = re.search(r"\{.*\}", text or "", re.S)
    try:
        found = json.loads(m.group(0)) if m else None
    except ValueError:
        found = None
    if not isinstance(found, dict):
        return None
    titles = {p["title"].lower(): p["title"] for p in projects}
    return {int(k) - 1: titles[v.strip().lower()] for k, v in found.items()
            if str(k).isdigit() and 1 <= int(k) <= count and isinstance(v, str) and v.strip().lower() in titles}


async def sort(hub: Hub) -> int:
    """Put open tasks in their projects; how many moved. One run at a time."""
    if not _busy.acquire(blocking=False):
        return 0
    try:
        return await _sort(hub)
    finally:
        _busy.release()


async def _sort(hub: Hub) -> int:
    from app.everyday.common import llm
    from app.siris_projects import service

    listed = await service._listed(hub)  # noqa: SLF001
    if listed is None:
        return 0  # SirisAI isn't answering: leave everything where it is
    projects = [p for p in listed if str(p.get("status")) not in FINISHED]
    titles = {p["title"] for p in listed}
    lists = {i: m["list"] for i, m in reminders.marks().items()}
    seen: dict[str, str] = reminders.loaded()["sorted"]
    about = hashlib.sha1(json.dumps(sorted([p["title"], *(p.get("aliases") or [])] for p in projects)).encode()).hexdigest()[:8]

    def mark(t: store.Task) -> str:
        return hashlib.sha1(json.dumps([about, t.title, t.notes, lists.get(t.id)]).encode()).hexdigest()[:12]

    chosen: dict[str, str | None] = {}
    ask: list[store.Task] = []
    for t in store.load().tasks:
        if t.done_at or t.project_by == "you":
            continue
        name = by_name(t, lists.get(t.id), projects) if projects else None
        if name:
            chosen[t.id] = name
        elif t.project and t.project not in titles:
            chosen[t.id] = None  # the project has gone or been renamed
            ask.append(t)
        elif projects and seen.get(t.id) != mark(t):
            ask.append(t)
    asked: dict[str, str] = {}
    for start in range(0, min(len(ask), BATCH * BATCHES), BATCH):
        batch = ask[start:start + BATCH]
        answer = read_answer(await llm(hub, _prompt([(t, lists.get(t.id)) for t in batch], projects), "task-projects", timeout=90.0), len(batch), projects)
        if answer is None:
            break
        for n, t in enumerate(batch):
            asked[t.id] = mark(t)
            chosen[t.id] = answer.get(n)
    moved = _put(chosen)
    if asked:
        reminders.sorted_now(asked)
    return moved


def _put(chosen: dict[str, str | None]) -> int:
    """Into the list as it is now: the model takes a while, and you may have sorted one yourself meanwhile."""
    doc = store.load()
    moved = 0
    for t in doc.tasks:
        if t.id in chosen and t.project_by != "you" and t.project != chosen[t.id]:
            t.project, t.project_by = chosen[t.id], "siris" if chosen[t.id] else None
            moved += 1
    if moved:
        store.save(doc)
    return moved


async def quietly(hub: Hub) -> None:
    """After a sync, in the background: a failure here never shows."""
    try:
        await sort(hub)
    except Exception:  # noqa: BLE001
        logger.exception("Tasks couldn't be sorted into projects")
