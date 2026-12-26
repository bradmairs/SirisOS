"""What changed? (12.12)

Every change to a task or a budget line is written down: what changed, from what, when, and whether you did it or
SirisOS did (snoozed by Wrap Up, moved by triage, a repeat rolled on). Tap a task or a budget line for its history,
and undo any change that can be undone (it puts the old value back, and that's recorded too).

Siris notes keep theirs in Siris itself (its git history, through SirisAI): the same sheet shows them, with
"Put this version back". Kept in history.json (SIRISOS_HISTORY_PATH), the last 3,000 changes.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from app.services import json_store

KEEP = 3000
TASK_FIELDS = ("title", "due", "time", "notes", "repeat", "every_days", "area", "project", "done_at", "dropped")
LINE_FIELDS = ("name", "amount", "every", "day", "note")


def _path():
    return json_store.data_path("SIRISOS_HISTORY_PATH", "history.json")


def _load() -> dict[str, Any]:
    doc = json_store.read(_path(), {}) or {}
    doc.setdefault("changes", [])
    return doc


def record(kind: str, ref: str, label: str, changes: dict[str, tuple[Any, Any]], by: str = "you", why: str = "") -> list[dict[str, Any]]:
    """Write down field changes ({field: (before, after)}); unchanged fields are skipped."""
    rows = []
    at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for field, (before, after) in changes.items():
        if before == after:
            continue
        rows.append({"id": uuid.uuid4().hex[:10], "kind": kind, "ref": ref, "label": label[:120], "field": field,
                     "before": before, "after": after, "by": by, "why": why[:160], "at": at})
    if rows:
        doc = _load()
        doc["changes"] = [*doc["changes"], *rows][-KEEP:]
        json_store.write(_path(), doc)
    return rows


def task_change(before: Any, after: Any, by: str = "you", why: str = "") -> None:
    """A task before and after (store.Task, or None when it was added)."""
    ref = f"sirisos:{(after or before).id}"
    label = (after or before).title
    if before is None:
        record("task", ref, label, {"added": (None, after.title)}, by, why)
        return
    record("task", ref, label, {f: (getattr(before, f, None), getattr(after, f, None)) for f in TASK_FIELDS}, by, why)


def budget_change(old: dict[str, Any], new: dict[str, Any], by: str = "you") -> None:
    """Each budget line added, removed or changed between two budgets."""
    def lines(doc: dict[str, Any]) -> dict[str, tuple[str, dict[str, Any]]]:
        out = {f"income:{i.get('id')}": ("income", i) for i in doc.get("income") or []}
        for section, items in (doc.get("sections") or {}).items():
            out.update({f"{section}:{i.get('id')}": (section, i) for i in items or []})
        return out

    a, b = lines(old or {}), lines(new or {})
    for key in sorted(set(a) | set(b)):
        before, after = (a.get(key) or (None, None))[1], (b.get(key) or (None, None))[1]
        label = (after or before or {}).get("name") or "A budget line"
        ref = f"budget:{key}"
        if before is None:
            record("budget", ref, label, {"added": (None, after.get("amount"))}, by)
        elif after is None:
            record("budget", ref, label, {"removed": (before.get("amount"), None)}, by)
        else:
            record("budget", ref, label, {f: (before.get(f), after.get(f)) for f in LINE_FIELDS}, by)


def changes(ref: str | None = None, kind: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    rows = [c for c in _load()["changes"] if (ref is None or c["ref"] == ref) and (kind is None or c["kind"] == kind)]
    return [{**c, "undoable": _undoable(c)} for c in reversed(rows)][:limit]


def _undoable(c: dict[str, Any]) -> bool:
    return c["kind"] in ("task", "budget") and c["field"] not in ("added", "removed")


def undo(change_id: str) -> dict[str, Any]:
    """Put the old value back. Undoing is itself a change, by you."""
    c = next((x for x in _load()["changes"] if x["id"] == change_id), None)
    if c is None or not _undoable(c):
        raise KeyError(change_id)
    if c["kind"] == "task":
        from app.tasks import service, store

        doc = store.load()
        try:
            t = service._own(doc, c["ref"])  # noqa: SLF001
        except service.NotFound:
            raise KeyError(change_id) from None  # the task itself has gone since
        before = t.model_copy()
        setattr(t, c["field"], c["before"])
        store.save(doc)
        task_change(before, t, "you", "undo")
        return {"text": f"{c['label']}: {c['field']} back to {c['before'] if c['before'] not in (None, '') else 'nothing'}"}
    from app.budget import service as budget

    section, _, line_id = c["ref"].split(":", 1)[1].partition(":")
    doc = budget.get()
    items = doc.get("income") if section == "income" else (doc.get("sections") or {}).get(section) or []
    line = next((i for i in items if str(i.get("id")) == line_id), None)
    if line is None:
        raise KeyError(change_id)
    line[c["field"]] = c["before"]
    budget.save(doc)  # recorded by save
    return {"text": f"{c['label']}: {c['field']} back to {c['before']}"}
