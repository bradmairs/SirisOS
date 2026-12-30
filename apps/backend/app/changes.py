"""History for every list (12.64): what changed in the last 30 days, who changed it, and a way back.

Every save of a list you keep (tasks, budget, transactions, goals, meals, habits, workouts, trips, renewals, bins,
gifts, the car's logbook…) goes through json_store.write, which hands the old and new versions here. They're compared
item by item, away from the request that made the change so nothing gets slower, and each item added, changed or
removed is kept in changes.db for KEEP_DAYS.

**Undo** puts the item back as it was: a deleted one returns, an added one goes, a changed one gets its old values, with
anything else changed on it since left alone. It's a normal save, so it shows here too and can be undone itself.

Not kept: keys, passkeys, devices, notifications, and what SirisOS works out for itself. The Mental health journal's
changes are listed without a word of what they say.

app/smart/history.py is the older one: a task's or budget line's own history, on its sheet.
"""

from __future__ import annotations

import json
import logging
import os
import queue
import re
import sqlite3
import threading
import uuid
from contextlib import closing
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import jwt

from app.services import json_merge, json_store

logger = logging.getLogger(__name__)
KEEP_DAYS = 30
_GONE = object()

# file: (the setting that can move it, what it's called on the page, where it is in SirisOS)
FILES: dict[str, tuple[str, str, str]] = {
    "tasks.json": ("SIRISOS_TASKS_PATH", "Tasks", "/tasks"),
    "budget.json": ("SIRISOS_BUDGET_PATH", "Budget", "/budget"),
    "budget-actuals.json": ("SIRISOS_BUDGET_ACTUALS_PATH", "Spending", "/budget"),
    "gym.json": ("SIRISOS_GYM_PATH", "SETSTRA", "/gym"),
    "goals.json": ("SIRISOS_GOALS_PATH", "Goals", "/goals"),
    "mind.json": ("SIRISOS_MIND_PATH", "Habits & mind", "/health?view=mind"),
    "meals.json": ("SIRISOS_MEALS_PATH", "Meals", "/meals"),
    "renewals.json": ("SIRISOS_RENEWALS_PATH", "Renewals", "/life"),
    "maintenance.json": ("SIRISOS_MAINTENANCE_PATH", "Home maintenance", "/life"),
    "appliances.json": ("SIRISOS_APPLIANCES_PATH", "Appliances", "/things"),
    "trips.json": ("SIRISOS_TRIPS_PATH", "Trips", "/travel"),
    "gifts.json": ("SIRISOS_GIFTS_PATH", "Gift ideas", "/gifts"),
    "garden.json": ("SIRISOS_GARDEN_PATH", "Garden", "/week"),
    "plants.json": ("SIRISOS_PLANTS_PATH", "Plants", "/plants"),
    "shoes.json": ("SIRISOS_SHOES_PATH", "Shoes and boots", "/shoes"),
    "bins.json": ("SIRISOS_BINS_PATH", "Bins", "/week"),
    "weekend.json": ("SIRISOS_WEEKEND_PATH", "Weekend", "/week"),
    "decisions.json": ("SIRISOS_DECISIONS_PATH", "Decisions", "/life"),
    "returns.json": ("SIRISOS_RETURNS_PATH", "Returns", "/life"),
    "read-later.json": ("SIRISOS_READ_LATER_PATH", "Read later", "/"),
    "work.json": ("SIRISOS_WORK_PATH", "Work", "/work"),
    "register.json": ("SIRISOS_REGISTER_PATH", "Work register", "/register"),
    "timesheet.json": ("SIRISOS_TIMESHEET_PATH", "Timesheet", "/work"),
    "tax.json": ("SIRISOS_TAX_PATH", "Tax", "/tax"),
    "tax-car.json": ("SIRISOS_TAX_CAR_PATH", "Car logbook", "/tax/car"),
    "car.json": ("SIRISOS_CAR_PATH", "Car", "/car"),
    "running-costs.json": ("SIRISOS_RUNNING_COSTS_PATH", "Home running costs", "/costs"),
    "training.json": ("SIRISOS_TRAINING_PATH", "Training", "/training"),
    "site-visits.json": ("SIRISOS_SITE_VISITS_PATH", "Site visits", "/site-visit"),
    "house.json": ("SIRISOS_HOUSE_PATH", "House", "/house"),
    "homelab.json": ("SIRISOS_HOMELAB_PATH", "Home Lab", "/homelab"),
    "home-layout.json": ("SIRISOS_HOME_LAYOUT_PATH", "Home layout", "/"),
    "home-schedule.json": ("SIRISOS_HOME_SCHEDULE_PATH", "Home layout", "/"),
}
# Bookkeeping on an item that isn't worth a line of its own.
QUIET = {"reminded_for", "snoozes", "triaged", "updated_at", "updated", "seen_at", "ai_pending", "synced", "synced_at", "checked_at", "line_id", "rev", "project_by"}
QUIET_KEYS = {"_marks", "deduped", "dupes_removed", "seeded", "pushed", "notes_seen", "running", "counts", "updated_at", "cleaned_empty", "import_times_local",
              "import_titles", "muscles_filled", "rained_on", "made", "gps", "trip_days", "seen", "gone", "answers"}
PRIVATE = {"mind.json": ("journal", "sessions", "clarity")}
_DATE = re.compile(r"^\d{4}(-\d{2}){0,2}$")
_NAMES = ("title", "name", "what", "description", "label", "exercise", "item", "purpose", "text", "date")

who: ContextVar[str] = ContextVar("changes_who", default="SirisOS")
_queue: queue.Queue[tuple[str, str, str, str, str]] = queue.Queue()
_worker: threading.Thread | None = None
_start = threading.Lock()
_pruned = 0.0


def enabled() -> bool:
    return os.getenv("SIRISOS_CHANGES", "1") not in ("0", "false", "no")


# -- who did it ------------------------------------------------------------------------------------------


class WhoMiddleware:
    """You, a paired app, or SirisAI; anything outside a request is SirisOS itself. For show only: the route's own
    checks decide what's allowed."""

    def __init__(self, app) -> None:  # noqa: ANN001 - any ASGI app
        self.app = app

    async def __call__(self, scope, receive, send) -> None:  # noqa: ANN001
        if scope["type"] != "http" or scope["method"] in ("GET", "HEAD", "OPTIONS"):
            return await self.app(scope, receive, send)
        auth = next((v.decode("latin-1") for k, v in scope.get("headers") or [] if k == b"authorization"), "")
        by = "you"
        try:
            claims = jwt.decode(auth.removeprefix("Bearer ").strip(), options={"verify_signature": False})
            by = "SirisAI" if claims.get("via") == "service-key" else "your phone" if claims.get("device") else "you"
        except jwt.PyJWTError:
            pass
        from app.live import client_id

        token = who.set(by)
        client_id.set(next((v.decode("latin-1")[:40] for k, v in scope.get("headers") or [] if k == b"x-sirisos-client"), ""))
        try:
            await self.app(scope, receive, send)
        finally:
            who.reset(token)


# -- comparing two versions ------------------------------------------------------------------------------


def _with_ids(items: list[Any]) -> bool:
    return bool(items) and all(isinstance(i, dict) and isinstance(i.get("id"), (str, int)) for i in items)


def _is_item(key: str, value: Any) -> bool:
    return isinstance(value, dict) and (bool(_DATE.match(key)) or any(isinstance(value.get(n), str) for n in ("title", "name")))


def _loud(item: Any) -> Any:
    return {k: v for k, v in item.items() if k not in QUIET} if isinstance(item, dict) else item


def compare(before: Any, after: Any, path: list[Any] | None = None) -> list[tuple[list[Any], Any, Any]]:
    """[(where, before, after)]: one per item, or per setting where there are no items. None means it wasn't there."""
    path = path or []
    if before == after:
        return []
    if isinstance(before, dict) and isinstance(after, dict) and len(path) < 6:
        out = []
        for key in [*before, *(k for k in after if k not in before)]:
            if key in QUIET_KEYS or key in QUIET:
                continue
            a, b = before.get(key), after.get(key)
            if a == b:
                continue
            if _is_item(str(key), a if a is not None else b):
                if _loud(a) != _loud(b):
                    out.append(([*path, key], a, b))
            else:
                a = type(b)() if a is None and isinstance(b, (dict, list)) else a
                b = type(a)() if b is None and isinstance(a, (dict, list)) else b
                out += compare(a, b, [*path, key])
        return out
    if isinstance(before, list) and isinstance(after, list) and (_with_ids(before) or not before) and (_with_ids(after) or not after):
        a = {str(i["id"]): (n, i) for n, i in enumerate(before)}
        b = {str(i["id"]): (n, i) for n, i in enumerate(after)}
        out = []
        for key in [*a, *(k for k in b if k not in a)]:
            x, y = a.get(key), b.get(key)
            if x and y and _loud(x[1]) == _loud(y[1]):
                continue
            at = (x or y)[0]  # type: ignore[index]
            out.append(([*path, {"id": (x or y)[1]["id"], "at": at}], x and x[1], y and y[1]))  # type: ignore[index]
        return out
    return [(path, before, after)] if path else []


# -- keeping them ----------------------------------------------------------------------------------------


def _db_path() -> Path:
    return json_store.data_path("SIRISOS_CHANGES_PATH", "changes.db")


def _open() -> sqlite3.Connection:
    path = _db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("""CREATE TABLE IF NOT EXISTS changes (id TEXT PRIMARY KEY, batch TEXT NOT NULL, at TEXT NOT NULL, file TEXT NOT NULL,
        who TEXT NOT NULL, place TEXT NOT NULL, before TEXT, after TEXT, undone_at TEXT)""")
    db.execute("CREATE INDEX IF NOT EXISTS changes_at ON changes (at)")
    return db


def file_of(path: Path) -> str | None:
    return next((f for f, (env, _, _) in FILES.items() if (path.name == f or os.getenv(env)) and json_store.data_path(env, f) == path), None)


def saved(path: Path, before: str | None, after: str) -> None:
    """json_store calls this after each save. Only puts it in the queue."""
    if not enabled():
        return
    file = file_of(path)
    if file is None:
        return
    global _worker
    _queue.put((file, before or "{}", after, who.get(), datetime.now(timezone.utc).isoformat(timespec="microseconds")))
    with _start:
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_work, name="changes", daemon=True)
            _worker.start()


def _work() -> None:
    while True:
        job = _queue.get()
        try:
            _keep(*job)
        except Exception:  # noqa: BLE001 - a change that can't be noted never stops the next
            logger.exception("A change to %s couldn't be kept", job[0])
        finally:
            _queue.task_done()


def settle() -> None:
    """Wait for everything saved so far to be written down."""
    _queue.join()


def _keep(file: str, before: str, after: str, by: str, at: str) -> None:
    global _pruned
    found = compare(json.loads(before), json.loads(after))
    if not found:
        return
    batch = uuid.uuid4().hex[:12]
    with closing(_open()) as db, db:
        db.executemany("INSERT INTO changes (id, batch, at, file, who, place, before, after) VALUES (?,?,?,?,?,?,?,?)",
                       [(uuid.uuid4().hex[:12], batch, at, file, by, json.dumps(where), _text(a), _text(b)) for where, a, b in found])
        now = datetime.now(timezone.utc)
        if now.timestamp() - _pruned > 3600:
            _pruned = now.timestamp()
            db.execute("DELETE FROM changes WHERE at < ?", ((now - timedelta(days=KEEP_DAYS)).isoformat(),))


def _text(value: Any) -> str | None:
    return None if value is None else json.dumps(value, ensure_ascii=False)


# -- reading them back -----------------------------------------------------------------------------------


def _private(file: str, place: list[Any]) -> bool:
    return bool(place) and place[0] in PRIVATE.get(file, ())


def _plain(value: Any) -> str:
    if value is None or value == "":
        return "nothing"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float):
        return f"{value:g}"
    if isinstance(value, (str, int)):
        return str(value)[:80]
    return f"{len(value)} item{'' if len(value) == 1 else 's'}" if isinstance(value, list) else "details"


def _words(key: Any) -> str:
    return str(key).replace("_", " ").replace("-", " ").strip()


def _describe(row: sqlite3.Row) -> dict[str, Any]:
    place, before, after = json.loads(row["place"]), json.loads(row["before"] or "null"), json.loads(row["after"] or "null")
    last = place[-1]
    is_item = isinstance(last, dict) or isinstance(before if before is not None else after, dict)
    action = "added" if before is None else "removed" if after is None else "changed"
    hidden = _private(row["file"], place)
    item = after if isinstance(after, dict) else before if isinstance(before, dict) else {}
    label = next((str(item[n]) for n in _NAMES if isinstance(item.get(n), str) and item[n].strip()), "")
    if not label:
        label = next((_words(p) for p in reversed(place) if isinstance(p, str)), "An item")
    if hidden:
        return {"id": row["id"], "action": action, "label": "Something private in Mental health", "detail": [], "undone": bool(row["undone_at"])}
    detail = []
    if action == "changed":
        if is_item and isinstance(before, dict) and isinstance(after, dict):
            keys = [k for k in {**before, **after} if k not in QUIET and before.get(k) != after.get(k)]
            detail = [f"{_words(k)}: {_plain(before.get(k))} → {_plain(after.get(k))}" for k in keys[:4]]
            if len(keys) > 4:
                detail.append(f"and {len(keys) - 4} more")
        else:
            detail = [f"{_plain(before)} → {_plain(after)}"]
    elif isinstance(item.get("amount"), (int, float)):
        detail = [f"${abs(item['amount']):,.2f}" + (f" on {item['date']}" if item.get("date") else "")]
    elif isinstance(item.get("date"), str) and item["date"] != label:
        detail = [item["date"]]
    return {"id": row["id"], "action": action, "label": label[:120], "detail": detail, "undone": bool(row["undone_at"])}


def listing(area: str | None = None, by: str | None = None, q: str | None = None, before: str | None = None, limit: int = 40) -> dict[str, Any]:
    """Saves, newest first, each with up to 8 of its changes."""
    where, args = ["at >= ?"], [(datetime.now(timezone.utc) - timedelta(days=KEEP_DAYS)).isoformat()]
    if area:
        files = [f for f, (_, label, _) in FILES.items() if label == area]
        where.append(f"file IN ({','.join('?' * len(files)) or 'NULL'})")
        args += files
    if by:
        where.append("who = ?" if by != "me" else "who IN (?, 'your phone')")
        args.append("you" if by == "me" else by)
    if before:
        where.append("at < ?")
        args.append(before)
    if q and q.strip():
        like = "%" + re.sub(r"([%_\\])", r"\\\1", q.strip()) + "%"
        where.append("(before LIKE ? ESCAPE '\\' OR after LIKE ? ESCAPE '\\') AND file NOT IN ('mind.json')")
        args += [like, like]
    with closing(_open()) as db:
        saves = db.execute(f"SELECT batch, at, file, who, COUNT(*) n, SUM(undone_at IS NULL) left_ FROM changes WHERE {' AND '.join(where)} "  # noqa: S608 - the pieces are all ours
                           "GROUP BY batch ORDER BY at DESC, MAX(rowid) DESC LIMIT ?", (*args, limit + 1)).fetchall()
        out = []
        for s in saves[:limit]:
            rows = db.execute("SELECT * FROM changes WHERE batch = ? ORDER BY rowid LIMIT 8", (s["batch"],)).fetchall()
            total = db.execute("SELECT COUNT(*) FROM changes WHERE batch = ?", (s["batch"],)).fetchone()[0]
            _, label, url = FILES.get(s["file"], ("", s["file"], "/"))
            out.append({"id": s["batch"], "at": s["at"], "area": label, "url": url, "who": s["who"], "total": total, "undoable": bool(s["left_"]),
                        "changes": [_describe(r) for r in rows]})
        areas = sorted({FILES[r[0]][1] for r in db.execute("SELECT DISTINCT file FROM changes") if r[0] in FILES})
    return {"saves": out, "more": saves[limit - 1]["at"] if len(saves) > limit else None, "areas": areas, "keep_days": KEEP_DAYS}


def latest(file: str) -> str | None:
    """The newest save of one list, to undo."""
    if not enabled():
        return None
    settle()
    with closing(_open()) as db:
        row = db.execute("SELECT batch FROM changes WHERE file = ? ORDER BY rowid DESC LIMIT 1", (file,)).fetchone()
    return row[0] if row else None


# -- undo ------------------------------------------------------------------------------------------------


def _find(box: Any, step: Any) -> Any:
    if isinstance(step, dict):
        return next((i for i in box if isinstance(i, dict) and i.get("id") == step["id"]), _GONE) if isinstance(box, list) else _GONE
    return box.get(step, _GONE) if isinstance(box, dict) else _GONE


def _put(box: Any, step: Any, value: Any) -> None:
    if isinstance(step, dict):
        at = next((n for n, i in enumerate(box) if isinstance(i, dict) and i.get("id") == step["id"]), None)
        if value is None:
            if at is not None:
                del box[at]
        elif at is None:
            box.insert(min(step.get("at", len(box)), len(box)), value)
        else:
            box[at] = value
    elif value is None:
        box.pop(step, None)
    else:
        box[step] = value


def _revert(doc: Any, place: list[Any], before: Any, after: Any) -> None:
    box = doc
    for i, step in enumerate(place[:-1]):
        nxt = _find(box, step)
        if nxt is _GONE:
            if isinstance(step, dict):
                raise KeyError("The list it was in has gone.")
            nxt = [] if isinstance(place[i + 1], dict) else {}
            box[step] = nxt
        box = nxt
    now = _find(box, place[-1])
    if before is None or after is None or now is _GONE:
        _put(box, place[-1], before)
    else:
        _put(box, place[-1], json_merge.merge(after, before, now))


def undo(change_id: str) -> dict[str, Any]:
    """Undo one change, or a whole save by its id. KeyError when it's gone or already undone."""
    settle()
    with closing(_open()) as db:
        rows = db.execute("SELECT * FROM changes WHERE (id = ? OR batch = ?) AND undone_at IS NULL ORDER BY rowid DESC", (change_id, change_id)).fetchall()
    if not rows:
        raise KeyError(change_id)
    file = rows[0]["file"]
    path = json_store.data_path(FILES[file][0], file)
    doc = json_store.read(path, None)
    if doc is None:
        raise KeyError(change_id)
    # Deleted ones go back lowest first, so each lands where it was.
    for r in [x for x in rows if x["after"] is not None] + [x for x in reversed(rows) if x["after"] is None]:
        _revert(doc, json.loads(r["place"]), json.loads(r["before"] or "null"), json.loads(r["after"] or "null"))
    before = [t.get("id") for t in (json_store.read(path, {}) or {}).get("tasks") or []] if file == "tasks.json" else []
    json_store.write(path, doc)
    if before:  # 12.91.0: an added task taken back leaves Apple Reminders too
        from app.tasks import reminders

        left = {t.get("id") for t in doc.get("tasks") or []}
        reminders.undone([i for i in before if i not in left])
    with closing(_open()) as db, db:
        db.executemany("UPDATE changes SET undone_at = ? WHERE id = ?", [(datetime.now(timezone.utc).isoformat(timespec="seconds"), r["id"]) for r in rows])
    first = _describe(rows[-1])
    return {"undone": len(rows), "text": f"{FILES[file][1]}: {first['label']} is back as it was" if len(rows) == 1 else f"{FILES[file][1]}: {len(rows)} changes undone"}
