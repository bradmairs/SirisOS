"""Small JSON documents kept in the data directory, written atomically
(a temp file renamed over the old one), so a crash never leaves half a file.

**Two changes at once** (12.63). Every change is read, edit, write back, so two arriving together (the phone and
the browser, or a tap during a background job) both started from the same copy, and the second write silently undid
the first. Now each request or job remembers what it read (`scope`), and a write that finds the file changed since
merges the two: its own changes go on top of the other's (app/services/json_merge.py). Pass `merge=False` where the
newest copy must simply win.

Workouts, transactions, tasks and habits are kept in a database (app/services/row_store.py, 12.65) behind the same read and write.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import threading
from collections import defaultdict
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any, Callable, Iterator

from app.services import json_merge, row_store

logger = logging.getLogger(__name__)
_locks: dict[str, threading.Lock] = defaultdict(threading.Lock)  # one per file: a slow write never holds up another
_locks_guard = threading.Lock()

watchers: list[Callable[[Path, str | None, str], None]] = []  # 12.64: told of each save (path, before, after), after it's safe

Mark = tuple[int, int, int]  # a file's version: what stat says about it
VERSIONS_KEPT = 4


class _Reads:
    """What one request (or one background loop) has read: per file, the versions it saw, newest last."""

    def __init__(self, keep: int) -> None:
        self.keep = keep
        self.looking = False  # a GET: it only looks
        self.files: dict[str, list[tuple[Mark | None, str]]] = {}
        self.rows: dict[str, list[Any]] = {}  # documents kept as rows: the versions themselves

    def saw(self, path: Path, mark: Mark | None, text: str) -> None:
        seen = self.files.get(str(path), [])
        if not seen or seen[-1][0] != mark:
            self.files[str(path)] = [*seen, (mark, text)][-self.keep:]


_reads: ContextVar[_Reads | None] = ContextVar("json_store_reads", default=None)


def _current() -> _Reads:
    reads = _reads.get()
    if reads is None:  # a background loop: only its latest read matters, so little is held
        reads = _Reads(1)
        _reads.set(reads)
    return reads


@contextmanager
def scope(looking: bool = False) -> Iterator[None]:
    """One request: what it reads is remembered until it ends (ReadScopeMiddleware)."""
    reads = _Reads(VERSIONS_KEPT)
    reads.looking = looking
    token = _reads.set(reads)
    try:
        yield
    finally:
        _reads.reset(token)


class ReadScopeMiddleware:
    def __init__(self, app) -> None:  # noqa: ANN001 - any ASGI app
        self.app = app

    async def __call__(self, scope_, receive, send) -> None:  # noqa: ANN001
        if scope_["type"] != "http":
            return await self.app(scope_, receive, send)
        with scope(looking=scope_["method"] in ("GET", "HEAD")):
            await self.app(scope_, receive, send)


def _lock(path: Path) -> threading.Lock:
    with _locks_guard:
        return _locks[str(path)]


def _load(path: Path) -> tuple[Mark, str]:
    """The text and the version it belongs to: read from one open file, so a write in between can't mix them up."""
    with path.open(encoding="utf-8") as handle:
        st = os.fstat(handle.fileno())
        return (st.st_ino, st.st_mtime_ns, st.st_size), handle.read()


def data_path(env: str, filename: str) -> Path:
    """`env` overrides one file's location; SIRISOS_DATA_DIR moves them all
    (the default is /app/data, the container's data volume)."""
    return Path(os.getenv(env) or Path(os.getenv("SIRISOS_DATA_DIR", "/app/data")) / filename)


def only_looking() -> bool:
    """Is this a GET, so what it reads can be shared rather than copied (12.65)?"""
    reads = _reads.get()
    return reads is not None and reads.looking


def snapshot(path: Path) -> row_store.State | None:
    """The newest version of a document kept as rows, noted as read. Shared: never change it."""
    doc = row_store.doc_at(path)
    if doc is None:
        return None
    with doc.lock:
        state = doc.current()
    _saw_rows(path, state if state is not None else {})  # nothing there yet is also what was read: two first saves at once merge
    return state


def _saw_rows(path: Path, state: row_store.State | dict[str, Any]) -> None:
    reads = _current()
    seen = reads.rows.get(str(path), [])
    if not seen or seen[-1] is not state:
        reads.rows[str(path)] = [*seen, state][-reads.keep:]


def _write_rows(doc: row_store.RowDoc, path: Path, value: Any, merge: bool) -> tuple[str, str]:
    seen = _current().rows.get(str(path)) if merge else None
    with doc.lock:
        now = doc.current()
        mine = value
        if seen and now is not None and not (len(seen) == 1 and seen[0] is now):
            made = json.loads(json.dumps(mine))
            theirs = now.view()
            base = min((s if isinstance(s, dict) else s.view() for s in reversed(seen)), key=lambda b: json_merge.distance(b, made))
            value = made if base == theirs else json_merge.merge(base, made, theirs)
        state, before, after = doc.write(value)
    # As with files: where something was merged in, the caller still holds its own copy, without it.
    _current().rows[str(path)] = [state if value is mine or value == mine else json.loads(json.dumps(mine))]
    return json.dumps(before, ensure_ascii=False), json.dumps(after, ensure_ascii=False)


def read(path: Path, default: Any) -> Any:
    if row_store.spec_for(path) is not None:
        state = snapshot(path)
        return default if state is None else json.loads(state.text())
    try:
        mark, text = _load(path)
    except FileNotFoundError:
        _current().saw(path, None, "")
        return default
    value = json.loads(text)
    _current().saw(path, mark, text)
    return value


def _merged(path: Path, value: Any) -> Any:
    """`value`, plus whatever else was saved since this request read the file."""
    seen = _current().files.get(str(path))
    if not seen:
        return value  # written without reading: it's meant to replace what's there
    try:
        mark, text = _load(path)
    except FileNotFoundError:
        return value
    if len(seen) == 1 and seen[0][0] == mark:
        return value
    try:
        theirs = json.loads(text)
        mine = json.loads(json.dumps(value))
        bases = [json.loads(t) if t else type(theirs)() for _, t in seen]
    except ValueError:
        return value
    # Read more than once: the copy this change was made from is the one it differs from least.
    base = min(reversed(bases), key=lambda b: json_merge.distance(b, mine))
    return value if base == theirs else json_merge.merge(base, mine, theirs)


def _tell(path: Path, before: str | None, after: str) -> None:
    for watcher in watchers:
        try:
            watcher(path, before, after)
        except Exception:  # noqa: BLE001 - a watcher never spoils a save that worked
            logger.exception("Something watching %s failed", path.name)


def write(path: Path, value: Any, *, merge: bool = True) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = row_store.doc_at(path) if isinstance(value, dict) else None
    if rows is not None:
        before, text = _write_rows(rows, path, value, merge)
        _tell(path, before, text)
        return
    with _lock(path):
        mine = value
        if merge:
            value = _merged(path, value)
        before: str | None = None
        if watchers:
            try:
                before = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                before = None
        text = json.dumps(value, indent=2, ensure_ascii=False) + "\n"
        temp = None
        try:
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, prefix=f".{path.stem}-", suffix=".tmp", delete=False) as handle:
                temp = Path(handle.name)
                handle.write(text)
                handle.flush()
                os.fsync(handle.fileno())  # on the disk before it replaces the old one, so a power cut can't leave it empty
                st = os.fstat(handle.fileno())
            temp.replace(path)
        except BaseException:
            if temp is not None:
                temp.unlink(missing_ok=True)
            raise
    _tell(path, before, text)
    mark: Mark | None = (st.st_ino, st.st_mtime_ns, st.st_size)
    if value is not mine:  # the caller still holds its own copy, without what was merged in: go from that next time
        mark, text = None, json.dumps(mine)
    _current().files[str(path)] = [(mark, text)]
