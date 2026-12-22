"""Workouts, transactions, tasks and habits in a database (12.65, NEXT_VERSION), underneath json_store.

They were one JSON file each, rewritten whole for every set logged or purchase sorted, so each save got slower as the
years went on. Now each of them is a row in a small SQLite database next to the file (gym.db, budget-actuals.db,
tasks.db, mind.db), and a save writes only the rows that changed. Nothing else had to change: json_store.read and write
take and give the same documents as before.

**Nothing is lost.**
- The first read brings the JSON file in. The file stays where it is and is kept as a copy: written again within
  MIRROR_S of a change, before every backup and when SirisOS stops. So backups hold it as they always have, an older
  SirisOS can still be put back, and it can still be read by eye.
- If the file changes by any other hand (a backup restored, an older SirisOS running for a while), it's brought in
  again. What the database had is saved first as `<name>.before-import.<time>.json`.
- A damaged database is set aside, never deleted, and made again from the file.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import sqlite3
import tempfile
import threading
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# (setting, file): {list kept as rows: what it's in order of}. The rest of the document is one row of its own.
# () is the order the list itself is in: habits can be moved up and down.
SPECS: dict[tuple[str, str], dict[str, tuple[str, ...]]] = {
    ("SIRISOS_GYM_PATH", "gym.json"): {"sessions": ("started_at",)},
    ("SIRISOS_BUDGET_ACTUALS_PATH", "budget-actuals.json"): {"transactions": ("date", "id")},
    ("SIRISOS_TASKS_PATH", "tasks.json"): {"tasks": ()},
    ("SIRISOS_MIND_PATH", "mind.json"): {"habits": ()},
}
Mark = tuple[int, int, int]


def spec_for(path: Path) -> dict[str, tuple[str, ...]] | None:
    from app.services.json_store import data_path

    for (env, name), spec in SPECS.items():
        if (path.name == name or os.getenv(env)) and data_path(env, name) == path:
            return spec
    return None


def mirror_seconds() -> float:
    try:
        return float(os.getenv("SIRISOS_MIRROR_S", "60"))
    except ValueError:
        return 60.0


def _mark(path: Path) -> Mark | None:
    try:
        st = path.stat()
    except FileNotFoundError:
        return None
    return st.st_ino, st.st_mtime_ns, st.st_size


@dataclass
class Row:
    value: dict[str, Any]
    text: str
    seq: int


@dataclass
class State:
    """One version of the document. Never changed once made, so a request can hold on to the one it read."""
    rev: int
    rest: dict[str, Any]
    rest_text: str
    lists: dict[str, dict[str, Row]]
    spec: dict[str, tuple[str, ...]]
    _ordered: dict[str, list[Row]] = field(default_factory=dict)

    def rows(self, name: str) -> list[Row]:
        if name not in self._ordered:
            keys = self.spec[name]
            self._ordered[name] = sorted(self.lists[name].values(), key=lambda r: (*(str(r.value.get(k) or "") for k in keys), r.seq))
        return self._ordered[name]

    def view(self) -> dict[str, Any]:
        """The document, for looking at only: its rows are shared."""
        return {**self.rest, **{n: [r.value for r in self.rows(n)] for n in self.lists}}

    def text(self) -> str:
        """The document as JSON, a row to a line."""
        parts = [f"{json.dumps(k, ensure_ascii=False)}: {json.dumps(v, ensure_ascii=False)}" for k, v in self.rest.items()]
        parts += [f"{json.dumps(n)}: [\n" + ",\n".join(r.text for r in self.rows(n)) + "\n]" for n in self.lists]
        return "{\n" + ",\n".join(parts) + "\n}\n"


class RowDoc:
    def __init__(self, path: Path, spec: dict[str, tuple[str, ...]]) -> None:
        self.path, self.spec = path, spec
        self.db = path.with_suffix(".db")
        self.lock = threading.RLock()
        self.state: State | None = None
        self.db_mark: Mark | None = None
        self.file_mark: Mark | None = None  # the JSON file as we last wrote it or brought it in
        self.stale = False  # the JSON file is behind the database
        self.timer: threading.Timer | None = None

    # -- the database ------------------------------------------------------------------------------------

    def _open(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.db, timeout=20)
        db.execute("PRAGMA synchronous=FULL")
        db.execute("CREATE TABLE IF NOT EXISTS rows (list TEXT NOT NULL, id TEXT NOT NULL, seq INTEGER NOT NULL, body TEXT NOT NULL, PRIMARY KEY (list, id))")
        db.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        return db

    def _split(self, doc: dict[str, Any]) -> tuple[dict[str, Any], dict[str, list[dict[str, Any]]]]:
        """The rows, and everything else. A list whose items don't each have their own id stays with everything else."""
        rest, lists = dict(doc), {}
        for name in self.spec:
            items = doc.get(name)
            if isinstance(items, list) and all(isinstance(i, dict) and isinstance(i.get("id"), str) for i in items) and len({i["id"] for i in items}) == len(items):
                lists[name] = items
                del rest[name]
        return rest, lists

    @staticmethod
    def _keep_order(name: str, rows: dict[str, Row], put: list[tuple[str, str, int, str]]) -> bool:
        """The list was put in another order (`rows` is in it): number again the rows that moved."""
        seqs = [r.seq for r in rows.values()]
        if all(a < b for a, b in zip(seqs, seqs[1:])):
            return False
        for (key, r), seq in zip(list(rows.items()), sorted(seqs)):
            if r.seq != seq:
                rows[key] = Row(r.value, r.text, seq)  # a new Row: earlier versions of the document share the old one
                put[:] = [p for p in put if p[:2] != (name, key)] + [(name, key, seq, r.text)]
        return True

    def _save(self, doc: dict[str, Any], was: State | None, sha: str | None = None) -> tuple[State, dict[str, Any], dict[str, Any]]:
        """Write what differs from `was`. The new state, and only the changed parts of each version."""
        rest, lists = self._split(doc)
        rest_text = json.dumps(rest, ensure_ascii=False)
        before: dict[str, Any] = {}
        after: dict[str, Any] = {}
        put: list[tuple[str, str, int, str]] = []
        gone: list[tuple[str, str]] = []
        new_lists: dict[str, dict[str, Row]] = {}
        for name, items in lists.items():
            old = was.lists.get(name, {}) if was else {}
            seq = max((r.seq for r in old.values()), default=0)
            rows: dict[str, Row] = {}
            for item in items:
                had = old.get(item["id"])
                if had is not None and had.value == item:
                    rows[item["id"]] = had
                    continue
                text = json.dumps(item, ensure_ascii=False)
                if had is not None and had.text == text:
                    rows[item["id"]] = had
                    continue
                if had is None:
                    seq += 1
                rows[item["id"]] = Row(json.loads(text), text, had.seq if had else seq)
                put.append((name, item["id"], rows[item["id"]].seq, text))
                after.setdefault(name, []).append(rows[item["id"]].value)
                if had is not None:
                    before.setdefault(name, []).append(had.value)
            for key, r in old.items():
                if key not in rows:
                    gone.append((name, key))
                    before.setdefault(name, []).append(r.value)
            if not self.spec[name] and (self._keep_order(name, rows, put) or name in before or name in after):
                # Where each one stood matters here (undoing a delete puts it back in its place): both lists in full.
                before[name] = [r.value for r in was.rows(name)] if was and name in was.lists else []
                after[name] = [r.value for r in rows.values()]
            new_lists[name] = rows
        for name in (was.lists if was else {}):
            if name not in new_lists:
                gone += [(name, k) for k in was.lists[name]]  # type: ignore[union-attr]
        for name in {*before, *after}:
            before.setdefault(name, [])
            after.setdefault(name, [])
        new_rest = was is None or rest_text != was.rest_text
        if new_rest:
            before.update(was.rest if was else {})
            after.update(json.loads(rest_text))
        state = State((was.rev if was else 0) + 1, json.loads(rest_text) if new_rest else was.rest, rest_text, new_lists, self.spec)  # type: ignore[union-attr]
        with closing(self._open()) as db, db:
            if was is None:
                db.execute("DELETE FROM rows")
            db.executemany("DELETE FROM rows WHERE list = ? AND id = ?", gone)
            db.executemany("INSERT INTO rows (list, id, seq, body) VALUES (?,?,?,?) ON CONFLICT (list, id) DO UPDATE SET body = excluded.body, seq = excluded.seq", put)
            meta = {"rev": str(state.rev), "lists": json.dumps(list(new_lists))}
            if new_rest:
                meta["rest"] = rest_text
            if sha is not None:
                meta["file"] = sha
            db.executemany("INSERT INTO meta (key, value) VALUES (?,?) ON CONFLICT (key) DO UPDATE SET value = excluded.value", meta.items())
        self.state, self.db_mark = state, _mark(self.db)
        return state, before, after

    def _from_db(self) -> tuple[State | None, str | None]:
        with closing(self._open()) as db:
            meta = dict(db.execute("SELECT key, value FROM meta").fetchall())
            if "rest" not in meta:
                return None, None
            lists: dict[str, dict[str, Row]] = {n: {} for n in json.loads(meta["lists"])}
            for name, key, seq, body in db.execute("SELECT list, id, seq, body FROM rows ORDER BY seq"):
                if name in lists:
                    lists[name][key] = Row(json.loads(body), body, seq)
        return State(int(meta["rev"]), json.loads(meta["rest"]), meta["rest"], lists, self.spec), meta.get("file")

    # -- keeping it and the file in step ------------------------------------------------------------------

    def current(self) -> State | None:
        """The newest version, having checked nothing else changed the file. None when there's neither. Hold the lock."""
        on_disk = _mark(self.db)
        if self.state is not None and (on_disk is None or on_disk != self.db_mark):
            self.state = None
        sha: str | None = None
        if self.state is None:
            self.file_mark = None
            if on_disk is not None:
                try:
                    self.state, sha = self._from_db()
                    self.db_mark = _mark(self.db)
                except (sqlite3.DatabaseError, ValueError, KeyError):
                    aside = self.db.with_name(f"{self.db.stem}.broken.{_stamp()}.db")
                    logger.exception("%s couldn't be read; it's kept as %s and made again from %s", self.db.name, aside.name, self.path.name)
                    self.db.replace(aside)
                    self.state = None
        mark = _mark(self.path)
        if mark == self.file_mark and self.state is not None:
            return self.state
        if mark is None:
            if self.state is not None:
                self._soon()
            return self.state
        raw = self.path.read_bytes()
        found = hashlib.sha256(raw).hexdigest()
        if self.state is not None:
            if found == (sha if sha is not None else self._file_sha()):
                self.file_mark = mark
                return self.state
            try:
                doc = json.loads(raw)
            except ValueError:
                doc = None
            if not isinstance(doc, dict):
                logger.error("%s isn't readable; the database is used, and the file is written again", self.path.name)
                self.file_mark = mark
                self._soon()
                return self.state
            if doc != self.state.view():
                kept = self.path.with_name(f"{self.path.stem}.before-import.{_stamp()}.json")
                _write(kept, self.state.text())
                logger.warning("%s was changed outside SirisOS: brought in, with what was there before kept as %s", self.path.name, kept.name)
            self._save(doc, self.state, found)
        else:
            doc = json.loads(raw)
            if not isinstance(doc, dict):
                raise ValueError(f"{self.path.name} isn't a SirisOS file")
            self._save(doc, None, found)
            logger.info("%s moved into %s", self.path.name, self.db.name)
        self.file_mark, self.stale = mark, False
        return self.state

    def _file_sha(self) -> str | None:
        with closing(self._open()) as db:
            row = db.execute("SELECT value FROM meta WHERE key = 'file'").fetchone()
        return row[0] if row else None

    def write(self, doc: dict[str, Any]) -> tuple[State, dict[str, Any], dict[str, Any]]:
        out = self._save(doc, self.current())
        self._later()
        return out

    def _later(self) -> None:
        self._soon()
        if mirror_seconds() <= 0:
            self.settle()

    def _soon(self) -> None:
        self.stale = True
        wait = mirror_seconds()
        if wait > 0 and (self.timer is None or not self.timer.is_alive()):
            self.timer = threading.Timer(wait, self._due)
            self.timer.daemon = True
            self.timer.start()

    def _due(self) -> None:
        self.timer = None
        try:
            self.settle()
        except Exception:  # noqa: BLE001 - tried again at the next change, backup or stop
            logger.exception("%s couldn't be brought up to date; the database has everything", self.path.name)

    def settle(self) -> None:
        """Bring the JSON file up to date now."""
        with self.lock:
            self.current()  # if the file was changed by another hand meanwhile, that's brought in, not written over
            if not self.stale or self.state is None:
                return
            text = self.state.text()
            _write(self.path, text)  # first the file, then the note of it: cut off in between, it's only brought in again
            self.file_mark = _mark(self.path)
            with closing(self._open()) as db, db:
                db.execute("INSERT INTO meta (key, value) VALUES ('file', ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                           (hashlib.sha256(text.encode()).hexdigest(),))
            self.db_mark, self.stale = _mark(self.db), False


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")


def _write(path: Path, text: str) -> None:
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, prefix=f".{path.stem}-", suffix=".tmp", delete=False) as handle:
        temp = Path(handle.name)
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    temp.replace(path)


_docs: dict[str, RowDoc] = {}
_guard = threading.Lock()


def doc_at(path: Path) -> RowDoc | None:
    spec = spec_for(path)
    if spec is None:
        return None
    with _guard:
        if len(_docs) > 64:  # tests, each with its own folder
            for key in [k for k, d in _docs.items() if not d.stale]:
                del _docs[key]
        return _docs.setdefault(str(path), RowDoc(path, spec))


def settle_all() -> None:
    """Every JSON file up to date: before a backup, and when SirisOS stops."""
    with _guard:
        docs = list(_docs.values())
    for d in docs:
        d.settle()

