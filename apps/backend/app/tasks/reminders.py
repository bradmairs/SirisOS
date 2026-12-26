"""Apple Reminders as the one task list (NEXT_VERSION).

Only the iPhone can read and change Reminders, so the SirisOS app does it: it sends everything in Reminders
(`sync`), gets back what to change there, does it, and sends everything again, until there's nothing left to do. SirisOS's
own list (tasks.json) is the copy the rest of SirisOS reads, so Home, the wrap-up, the reviews and the projects work
as before.

**How a change finds its way.** For each task, `links` remembers which reminder it is and what it looked like the last
time the two agreed (`base`). Whatever differs from that has changed since: on the phone it's taken in, here it's sent
to the phone. Both at once: Reminders wins, except that done is done. So nothing that changes a task needs to know
about Reminders.

**Never doubled or lost, even cut off half way.**
- A reminder SirisOS makes carries its task's id (`mark`), so one made just before the connection dropped is recognised.
- One you already had with the same name and date is used, not made again.
- A task goes from here only when its reminder has really gone; if many go at once (iCloud signed out, a new phone),
  they stay until you say (`held`).
- Every task open at the move is kept as it was in tasks-before-reminders.json, to check it against and to undo it.

**Reminders you made are left alone**: only ticking or changing one yourself in SirisOS changes it. Which project it's
in is SirisOS's own (sorting.py) and never sent.

**Alerts**: Reminders gives them. `reached` says a task's time is there; SirisOS only alerts for one that isn't.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field

from app import quiet
from app.services import json_store
from app.tasks import store

FIELDS = ("title", "notes", "due", "time", "repeat", "every_days")
MAX_OPS = 200
HOLD_MORE_THAN = 5  # this many gone at once, and a fifth of them all, looks like a fault, not you
NEW_MINUTES = 10
COPIES = 5
MAX_ASKS = 12  # a tick the phone says it made but that never shows is not made again and again
_DAY = r"^\d{4}-\d{2}-\d{2}$"
_lock = threading.RLock()


class Reminder(BaseModel):
    """One reminder, as the app reads it. Times are the phone's own."""

    id: str = Field(min_length=1, max_length=200)
    ext: str | None = Field(default=None, max_length=300, description="iCloud's own id: the same on every device.")
    list: str = Field(default="", max_length=200, description="The list's id.")
    title: str = Field(default="", max_length=5000)
    notes: str = Field(default="", max_length=100_000)
    due: str | None = Field(default=None, pattern=_DAY)
    time: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    repeat: Literal["none", "daily", "weekdays", "weekly", "fortnightly", "monthly", "every", "custom"] = "none"
    every_days: int | None = Field(default=None, ge=1, le=730)
    words: str | None = Field(default=None, max_length=80, description="A repeat SirisOS has no name for, in words.")
    done: bool = False
    done_at: datetime | None = None
    mark: str | None = Field(default=None, max_length=40, description="The task SirisOS made it for.")


class ReminderList(BaseModel):
    id: str = Field(min_length=1, max_length=200)
    name: str = Field(max_length=200)
    default: bool = False


class Result(BaseModel):
    """How one change went on the phone."""

    kind: str = Field(max_length=20)
    task: str = Field(max_length=40)
    ok: bool = True
    id: str | None = Field(default=None, max_length=200)
    ext: str | None = Field(default=None, max_length=300)
    error: str | None = Field(default=None, max_length=300)


class Snapshot(BaseModel):
    lists: list[ReminderList] = Field(default=[], max_length=500)
    reminders: list[Reminder] = Field(default=[], max_length=20_000)
    results: list[Result] = Field(default=[], max_length=1000)
    connect: bool = Field(default=False, description="Start (or start again): you allowed Reminders on this iPhone.")
    take_over: bool = Field(default=False, description="Use this iPhone instead of the one that does it now.")


# -- what's kept ------------------------------------------------------------------------------------------------------


def _path():
    return json_store.data_path("SIRISOS_REMINDERS_PATH", "reminders.json")


def _copy_path():
    return json_store.data_path("SIRISOS_REMINDERS_COPY_PATH", "tasks-before-reminders.json")


def _load() -> dict[str, Any]:
    doc = json_store.read(_path(), {})
    doc = doc if isinstance(doc, dict) else {}
    for key in ("links", "gone", "creating", "errors", "sorted"):
        doc.setdefault(key, {})
    doc.setdefault("lists", [])
    doc.setdefault("copies", [])
    return doc


def loaded() -> dict[str, Any]:
    """What `reached` looks in, read once for a list of tasks."""
    return _load()


def _save(doc: dict[str, Any]) -> None:
    json_store.write(_path(), doc)


def _copies() -> list[dict[str, Any]]:
    return json_store.read(_copy_path(), {}).get("copies") or []


def _now() -> datetime:
    return datetime.now(timezone.utc)


def on(doc: dict[str, Any] | None = None) -> bool:
    return (doc or _load()).get("state") == "on"


def _mine(t: store.Task) -> dict[str, Any]:
    """A task as Reminders can hold it: no time without a date, and tidy ends."""
    return {"title": t.title.strip()[:300], "notes": t.notes.strip()[:2000], "due": t.due, "time": t.time if t.due else None,
            "repeat": t.repeat, "every_days": t.every_days if t.repeat == "every" else None}


def _theirs(r: Reminder) -> dict[str, Any]:
    repeat = "none" if r.repeat == "custom" else r.repeat
    return {"title": r.title.strip()[:300] or "Untitled reminder", "notes": r.notes.strip()[:2000], "due": r.due, "time": r.time if r.due else None,
            "repeat": repeat, "every_days": r.every_days if repeat == "every" else None}


def _same_name(title: str) -> str:
    return re.sub(r"\W+", " ", title).strip().lower()


def _stamp(r: Reminder) -> str:
    return (r.done_at or _now()).astimezone(timezone.utc).isoformat(timespec="seconds")


# -- what the rest of SirisOS tells it --------------------------------------------------------------------------------


def deleted(task_ids: list[str]) -> None:
    """You deleted these in SirisOS, so their reminders go too."""
    with _lock:
        doc = _load()
        if not on(doc):
            return
        for task_id in task_ids:
            link = doc["links"].pop(task_id, None)
            if link:
                doc["gone"][task_id] = {"id": link["id"], "ext": link.get("ext")}
            elif task_id in doc["creating"]:  # sent to the phone, not heard back: its mark finds it
                doc["gone"][task_id] = {"id": None, "ext": None}
            doc["creating"].pop(task_id, None)
            doc["errors"].pop(task_id, None)
        _ended(task_ids, "deleted")
        _save(doc)


def undone(task_ids: list[str]) -> None:
    """An added task taken back with Undo. One that's your own reminder just comes in again: Undo never deletes yours."""
    doc = _load()
    deleted([t for t in task_ids if (doc["links"].get(t) or {}).get("origin") not in ("apple", "matched")])


def ticked(task_id: str) -> None:
    """A repeating task was done here: its reminder is ticked, not only moved to the next date."""
    with _lock:
        doc = _load()
        link = doc["links"].get(task_id)
        if on(doc) and link:
            link["ticks"] = int(link.get("ticks") or 0) + 1
            _save(doc)


def reached(t: store.Task, doc: dict[str, Any] | None = None) -> bool:
    """Its date and time are in Reminders, so Reminders gives the alert."""
    doc = doc or _load()
    link = doc["links"].get(t.id)
    if not on(doc) or not link or link.get("missing"):
        return False
    base = link.get("base") or {}
    return not base.get("done") and base.get("due") == t.due and base.get("time") == (t.time if t.due else None)


def _ended(task_ids: list[str], how: str) -> None:
    """Note on the copy of the move that a task was done or deleted since, so undoing the move doesn't bring it back."""
    copies = _copies()
    if not copies:
        return
    known = {t["id"] for t in copies[-1]["tasks"]}
    ended = copies[-1].setdefault("ended", {})
    new = {i: how for i in task_ids if i in known and i not in ended}
    if new:
        ended.update(new)
        json_store.write(_copy_path(), {"copies": copies})


# -- the sync ---------------------------------------------------------------------------------------------------------


class _Phone:
    """What's in Reminders just now, and which reminders are spoken for."""

    def __init__(self, reminders: list[Reminder]) -> None:
        self.all = reminders
        self.by_id = {r.id: r for r in reminders}
        self.by_ext: dict[str, Reminder] = {}
        self.by_mark: dict[str, list[Reminder]] = {}
        self.by_name: dict[str, list[Reminder]] = {}
        for r in sorted(reminders, key=lambda r: r.done):  # open ones first: a repeat's ticked copy can share its iCloud id
            if r.ext:
                self.by_ext.setdefault(r.ext, r)
            if r.mark:
                self.by_mark.setdefault(r.mark, []).append(r)
            if not r.done:
                self.by_name.setdefault(_same_name(r.title), []).append(r)
        self.taken: set[str] = set()

    def find(self, key: dict[str, Any]) -> Reminder | None:
        found = self.by_id.get(key.get("id") or "") or self.by_ext.get(key.get("ext") or "")
        return found if found and found.id not in self.taken else None

    def take(self, r: Reminder) -> Reminder:
        self.taken.add(r.id)
        return r

    def marked(self, task_id: str) -> Reminder | None:
        return next((r for r in self.by_mark.get(task_id, []) if r.id not in self.taken), None)

    def named(self, title: str) -> list[Reminder]:
        return [r for r in self.by_name.get(_same_name(title), []) if r.id not in self.taken]


def sync(body: Snapshot, device: str, label: str = "") -> dict[str, Any]:
    """Everything in Reminders comes in; what to change there goes back, until `ops` is empty."""
    with _lock:
        doc = _load()
        state = doc.get("state")
        owner = doc.get("device")
        if state in ("on", "undoing") and owner and owner != device and not body.take_over and _paired(owner):
            return {"connected": False, "reason": "other", "other": doc.get("label") or "another iPhone", "ops": []}
        if not body.lists:  # no list at all is no access, or Reminders not loaded yet: never "everything was deleted"
            return {"connected": state == "on", "reason": "empty", "ops": []}
        if state == "undoing":
            return _undoing(doc, body)
        if state != "on":
            if not body.connect:
                return {"connected": False, "reason": "off" if state == "off" else "new", "ops": []}
            _start(doc)
        doc.update(device=device, label=label or doc.get("label") or "iPhone", problem=None)
        doc["lists"] = [entry.model_dump() for entry in body.lists]
        ops = _merge(doc, body)
        doc["last_sync"] = _now().isoformat(timespec="seconds")
        _save(doc)
        return {"connected": True, "ops": ops, "waiting": len(ops), "tasks": len(doc["links"]), "held": len(doc.get("held") or [])}


def _paired(device: str) -> bool:
    from app.devices import service as devices

    return any(d.id == device for d in devices.devices())


def lost(device: str) -> None:
    """The phone was refused Reminders (turned off in iOS Settings). SirisOS alerts for what can't get there."""
    with _lock:
        doc = _load()
        if on(doc) and doc.get("device") == device:
            doc["problem"] = "SirisOS isn't allowed to use Reminders on your iPhone. Turn it on in iOS Settings → Apps → SirisOS → Reminders."
            _save(doc)


def _start(doc: dict[str, Any]) -> None:
    """Keep a copy of every open task, on disk before anything moves."""
    at = _now().isoformat(timespec="seconds")
    tasks = store.load()
    open_tasks = [t.model_dump() for t in tasks.tasks if not t.done_at]
    json_store.write(_copy_path(), {"copies": [*_copies(), {"at": at, "tasks": open_tasks, "ended": {}}][-COPIES:]})
    for t in tasks.tasks:  # a project page's tasks said so in their notes, which Reminders would show
        if not t.done_at and (m := re.search(r"(?:^| · )Project: ([^·\n]+)$", t.notes)):
            t.notes = t.notes[:m.start()]
            if t.project_by != "you":
                t.project, t.project_by = m.group(1).strip()[:200], "you"
    store.save(tasks)
    doc.update(state="on", connected_at=at, links={}, gone={}, creating={}, errors={}, held=[], checked=False, undone_at=None)


def _link(r: Reminder, origin: str, base: dict[str, Any] | None = None) -> dict[str, Any]:
    out = {"origin": origin, "ticks": 0, "at": _now().isoformat(timespec="seconds")}
    _follow(out, r)
    out["base"] = base or {**_theirs(r), "done": r.done}
    return out


def _follow(link: dict[str, Any], r: Reminder) -> None:
    """The reminder a link points to: its ids, its list, and a repeat in words when SirisOS has no name for it."""
    link.update(id=r.id, ext=r.ext, list=r.list, words=(r.words or "Repeats") if r.repeat == "custom" else None)
    link.pop("missing", None)


def _merge(doc: dict[str, Any], body: Snapshot) -> list[dict[str, Any]]:
    phone = _Phone(body.reminders)
    tasks = store.load()
    ops: list[dict[str, Any]] = []
    told: list[tuple[store.Task | None, store.Task]] = []  # for each task's own history
    finished: list[store.Task] = []
    links, creating = doc["links"], doc["creating"]
    connected = datetime.fromisoformat(doc["connected_at"])
    just_made: dict[str, dict[str, Any]] = {}

    for res in body.results:
        if not res.ok:
            doc["errors"][res.task] = res.error or "The phone couldn't."
            continue
        doc["errors"].pop(res.task, None)
        if res.kind == "create" and res.id:
            just_made[res.task] = {"id": res.id, "ext": res.ext}

    # Deleted here: their reminders go, and are never brought back in.
    for task_id, key in list(doc["gone"].items()):
        r = phone.find(key) if key.get("id") else phone.marked(task_id)
        if r is None or r.done:
            del doc["gone"][task_id]
            continue
        phone.take(r)
        ops.append({"kind": "delete", "task": task_id, "id": r.id, "ext": r.ext})

    by_id = {t.id: t for t in tasks.tasks}
    missing: list[store.Task] = []

    # Tasks whose reminder is known.
    for task_id, link in list(links.items()):
        t = by_id.get(task_id)
        r = phone.find(link)
        if t is None:  # gone here without being deleted (an old copy of the list put back): Reminders still has it
            if r is None:
                del links[task_id]
            elif r.done:
                phone.take(r)
            else:
                phone.take(r)
                t = store.Task(id=task_id, created_at=store.now(), **_theirs(r))
                tasks.tasks.append(t)
                link["base"] = {**_theirs(r), "done": False}
                _follow(link, r)
            continue
        if r is not None and r.done and (link["base"].get("repeat") != "none" or link.get("words")) and not link["base"].get("done"):
            # A repeat ticked, where the next one is a new reminder: follow it. (No next one: the repeat ended.)
            nxt = _next_of(phone, link, r)
            if nxt is not None:
                r = nxt
        if r is None:
            r = _twin(phone, link["base"])  # moved to another account: the same reminder with new ids
        if r is None:
            if t.done_at:
                if not link["base"].get("done"):
                    del links[task_id]  # done here, gone there: done
                else:
                    link["missing"] = True
            else:
                missing.append(t)
            continue
        phone.take(r)
        _agree(t, link, r, ops, told, finished)

    _missing(doc, tasks, missing, told)

    # Tasks whose reminder isn't known: made and not heard about, already there, or to be made.
    in_move = {t["id"] for t in _copies()[-1]["tasks"]} if _copies() else set()
    for t in tasks.tasks:
        if t.id in links:
            continue
        origin = "move" if t.id in in_move else "new"
        r = phone.marked(t.id) or phone.find(just_made.get(t.id) or {})
        if r is not None:
            phone.take(r)
            sent = creating.pop(t.id, None)
            links[t.id] = _link(r, origin, {**sent, "done": False} if sent else None)
            _agree(t, links[t.id], r, ops, told, finished)
            continue
        if t.done_at:
            creating.pop(t.id, None)
            continue
        want = _mine(t)
        r = next((x for x in phone.named(t.title) if (x.due, x.time if x.due else None) == (want["due"], want["time"]) or not want["due"]), None)
        if r is not None:
            phone.take(r)
            creating.pop(t.id, None)
            links[t.id] = _link(r, "matched")
            before = t.model_copy()
            _set(t, _theirs(r))
            if _mine(before) != _mine(t):
                told.append((before, t))
            continue
        creating[t.id] = want
        ops.append({"kind": "create", "task": t.id, **want})
    for task_id in [i for i in creating if i not in by_id]:
        del creating[task_id]

    # Everything else in Reminders comes in.
    have = {t.id for t in tasks.tasks}
    for r in body.reminders:
        if r.id in phone.taken:
            continue
        made = links.get(r.mark or "")
        if not r.done and made and _fresh(made) and _theirs(r) == {k: made["base"].get(k) for k in FIELDS}:
            ops.append({"kind": "delete", "task": r.mark, "id": r.id, "ext": r.ext})  # made twice when a sync was cut off
            continue
        if r.done and (r.done_at is None or r.done_at.astimezone(timezone.utc) < connected):
            continue  # done before SirisOS was listening
        task_id = r.mark if r.mark and re.fullmatch(r"[0-9a-f]{12}", r.mark) and r.mark not in have and not r.done else None
        t = store.Task(**({"id": task_id} if task_id else {}), created_at=store.now(), done_at=_stamp(r) if r.done else None, **_theirs(r))
        if r.done:
            t.repeat, t.every_days = "none", None  # a repeat's ticked copy
            if not _ticked_here(doc, r):
                finished.append(t)
        tasks.tasks.append(t)
        have.add(t.id)
        links[t.id] = _link(r, "new" if task_id else "apple")
        phone.take(r)

    store.save(tasks)
    _tell(told, finished)
    return ops[:MAX_OPS]


def _next_of(phone: _Phone, link: dict[str, Any], done: Reminder) -> Reminder | None:
    base = link["base"]
    return next((x for x in phone.named(base["title"]) if x.list == done.list and x.repeat != "none" and (x.due or "") > (base.get("due") or "")), None)


def _twin(phone: _Phone, base: dict[str, Any]) -> Reminder | None:
    return next((x for x in phone.named(base.get("title") or "") if (x.due, x.time if x.due else None) == (base.get("due"), base.get("time"))), None)


def _fresh(link: dict[str, Any], minutes: int = 24 * 60) -> bool:
    return datetime.fromisoformat(link["at"]) > _now() - timedelta(minutes=minutes)


def _set(t: store.Task, values: dict[str, Any]) -> None:
    for k, v in values.items():
        setattr(t, k, v)


def _agree(t: store.Task, link: dict[str, Any], r: Reminder, ops: list[dict[str, Any]], told: list, finished: list[store.Task]) -> None:
    """One task and its reminder: what changed on the phone comes in, what changed here goes out."""
    base, theirs, before = link["base"], _theirs(r), t.model_copy()
    was_custom = bool(link.get("words"))
    _follow(link, r)
    ref = {"task": t.id, "id": r.id, "ext": r.ext}
    rolled = theirs["due"] != base.get("due")

    if link.get("ticks") and t.due == base.get("due") and t.repeat == base.get("repeat"):
        link["ticks"] = 0  # ticked here, then undone
    if t.done_at and not t.dropped and was_custom and not base.get("done") and not r.done and rolled:
        # A repeat only Reminders knows how to work out: ticked, and on to its next date.
        t.done_at = None
        _note_tick(link, t.title)
    more_ticks = False
    if link.get("ticks") and rolled:
        link["asked"] = 0
        link["ticks"] -= 1  # the tick landed: Reminders worked out the next date
        _note_tick(link, t.title)
        more_ticks = bool(link["ticks"])

    change: dict[str, Any] = {}
    for f in FIELDS:
        here, there, old = _mine(t)[f], theirs[f], base.get(f)
        if here == there or (more_ticks and f in ("due", "time")):
            continue
        if there != old:  # changed on the phone (or on both)
            if f == "due" and before.due and there and there > before.due and base.get("repeat") == "none":
                t.snoozes += 1
            setattr(t, f, there)
            if f == "due" and there is None:
                t.time = None
        elif not (link.get("ticks") and f in ("due", "time")):
            change[f] = here

    if r.done and not t.done_at and not base.get("done"):
        t.done_at = _stamp(r)
        link["ticks"] = 0
        finished.append(t)
    elif base.get("done") and not r.done and t.done_at:
        t.done_at = None  # unticked on the phone
    if (t.done_at or link.get("ticks")) and not r.done:
        # `end`: let go of, so a repeat stops rather than moving to its next date.
        link["asked"] = int(link.get("asked") or 0) + 1
        if link["asked"] <= MAX_ASKS:
            ops.append({"kind": "complete", **ref, "end": bool(t.done_at) and (t.dropped or t.repeat != "none")})
    else:
        link["asked"] = 0
        if r.done and not t.done_at:
            ops.append({"kind": "reopen", **ref})
    if change and not t.done_at:
        if "due" in change or "time" in change:  # the two go together
            change.update(due=_mine(t)["due"], time=_mine(t)["time"])
        if "repeat" in change or "every_days" in change:
            change.update(repeat=_mine(t)["repeat"], every_days=_mine(t)["every_days"])
        ops.append({"kind": "change", **ref, **change})
    link["base"] = {**theirs, "done": r.done}
    if before != t:
        told.append((before, t))


def _note_tick(link: dict[str, Any], title: str) -> None:
    link["ticked"] = [*(link.get("ticked") or []), _same_name(title)][-10:]


def _ticked_here(doc: dict[str, Any], r: Reminder) -> bool:
    """A repeat's ticked copy, for a tick SirisOS already counted."""
    name = _same_name(r.title)
    for link in doc["links"].values():
        if name in (link.get("ticked") or []):
            link["ticked"].remove(name)
            return True
    return False


def _missing(doc: dict[str, Any], tasks: store.TasksDocument, missing: list[store.Task], told: list) -> None:
    """Their reminders aren't there any more. A few: you deleted them, so they go here. Many at once: ask."""
    links = doc["links"]
    ripe = [t for t in missing if not _fresh(links[t.id], NEW_MINUTES) or links[t.id]["origin"] == "apple"]
    known = sum(1 for link in links.values() if not link["base"].get("done"))
    if len(ripe) > HOLD_MORE_THAN and len(ripe) * 5 > known or len(ripe) > 1 and len(ripe) == known:
        for t in missing:
            links[t.id]["missing"] = True
        doc["held"] = [t.id for t in missing]
        return
    doc["held"] = []
    gone = {t.id for t in ripe}
    if gone:
        tasks.tasks = [t for t in tasks.tasks if t.id not in gone]
        for task_id in gone:
            del links[task_id]
        _ended(list(gone), "deleted")


def _tell(told: list[tuple[store.Task | None, store.Task]], finished: list[store.Task]) -> None:
    from app.trends import log

    try:
        from app.smart import history

        for before, after in told:
            history.task_change(before, after, "Reminders")
    except Exception:  # noqa: BLE001 - a history line never stops the sync
        quiet.note()
    for t in finished:
        log.task_done(datetime.fromisoformat(t.done_at).astimezone(_zone()).date() if t.done_at else None)
    if finished:
        _ended([t.id for t in finished], "done")


def _zone():
    from app.brief.service import zone

    return zone()


# -- undoing the move, and ones held back -----------------------------------------------------------------------------


def undo() -> dict[str, Any]:
    """Back to SirisOS's own list. Reminders you made stay in Reminders and leave SirisOS; ones SirisOS made leave
    Reminders at the app's next sync, so nothing is in both."""
    with _lock:
        doc = _load()
        if not on(doc):
            raise ValueError("Tasks aren't in Reminders.")
        tasks = store.load()
        links = doc["links"]
        yours = {i for i, link in links.items() if link["origin"] == "apple"}
        still_to_tick = [i for i in yours if any(t.id == i and t.done_at for t in tasks.tasks) and not links[i]["base"].get("done")]
        tasks.tasks = [t for t in tasks.tasks if t.id not in yours or t.done_at]
        copy = _copies()[-1] if _copies() else {"tasks": [], "ended": {}}
        have = {t.id for t in tasks.tasks}
        back = [store.Task.model_validate(t) for t in copy["tasks"] if t["id"] not in have and t["id"] not in (copy.get("ended") or {})]
        tasks.tasks += back
        store.save(tasks)
        doc.update(state="undoing", held=[], undone_at=_now().isoformat(timespec="seconds"), finish=still_to_tick)
        _save(doc)
        return {"back": len(back), "text": "Tasks are SirisOS's own again. The reminders it made go from your iPhone when the SirisOS app next opens."}


def _undoing(doc: dict[str, Any], body: Snapshot) -> dict[str, Any]:
    phone = _Phone(body.reminders)
    ops = [{"kind": "complete", "task": i, "id": r.id, "ext": r.ext, "end": False} for i in doc.get("finish") or []
           if (r := phone.find(doc["links"].get(i) or {})) and not r.done]
    for task_id, link in doc["links"].items():
        if link["origin"] in ("move", "new") and (r := phone.find(link)) and not r.done:
            ops.append({"kind": "delete", "task": task_id, "id": phone.take(r).id, "ext": r.ext})
    for task_id in {*doc["creating"], *doc["gone"]}:
        if (r := phone.marked(task_id)) and not r.done:
            ops.append({"kind": "delete", "task": task_id, "id": phone.take(r).id, "ext": r.ext})
    if ops:
        return {"connected": True, "reason": "undoing", "ops": ops[:MAX_OPS], "waiting": len(ops)}
    doc.update(state="off", links={}, gone={}, creating={}, errors={}, finish=[], sorted={})
    _save(doc)
    return {"connected": False, "reason": "off", "ops": []}


def settle_held(action: Literal["remove", "restore"]) -> dict[str, Any]:
    """Many reminders went at once: they were deleted (remove them here), or they shouldn't have (make them again)."""
    with _lock:
        doc = _load()
        held = [i for i in doc.get("held") or [] if i in doc["links"]]
        for task_id in held:
            del doc["links"][task_id]
        doc["held"] = []
        if action == "remove":
            tasks = store.load()
            tasks.tasks = [t for t in tasks.tasks if t.id not in held or t.done_at]
            store.save(tasks)
            _ended(held, "deleted")
        _save(doc)
        n = f"{len(held)} task{'' if len(held) == 1 else 's'}"
        return {"tasks": len(held), "text": f"{n} removed." if action == "remove" else f"{n} will go back into Reminders when the app next syncs."}


def sorted_now(asked: dict[str, str]) -> None:
    """sorting.py has asked about these."""
    with _lock:
        doc = _load()
        doc["sorted"].update(asked)
        _save(doc)


def checked() -> None:
    """You've seen that the move went well: its card goes. The copy stays."""
    with _lock:
        doc = _load()
        doc["checked"] = True
        _save(doc)


# -- for the Tasks page and the push loop ------------------------------------------------------------------------------


def waiting(doc: dict[str, Any] | None = None, tasks: store.TasksDocument | None = None) -> set[str]:
    """Tasks with something that hasn't reached Reminders yet."""
    doc = doc or _load()
    if not on(doc):
        return set()
    out = set(doc["gone"])
    for t in (tasks or store.load()).tasks:
        link = doc["links"].get(t.id)
        if link is None:
            if not t.done_at:
                out.add(t.id)
        elif not link.get("missing") and (link.get("ticks") or bool(t.done_at) != bool(link["base"].get("done"))
                                          or not t.done_at and _mine(t) != {k: link["base"].get(k) for k in FIELDS}):
            out.add(t.id)
    return out


def marks() -> dict[str, dict[str, Any]]:
    """For each task on the list: which Reminders list it's in, a repeat in words, and whether it's still to get there."""
    doc = _load()
    if not on(doc):
        return {}
    names = {entry["id"]: entry["name"] for entry in doc["lists"]}
    late = waiting(doc)
    out = {i: {"list": names.get(link.get("list") or ""), "repeat_words": link.get("words"), "waiting": i in late} for i, link in doc["links"].items()}
    out.update({i: {"list": None, "repeat_words": None, "waiting": True} for i in late if i not in out})
    return out


def status() -> dict[str, Any]:
    doc = _load()
    state = doc.get("state") or "new"
    out: dict[str, Any] = {"state": state, "last_sync": doc.get("last_sync"), "phone": doc.get("label"), "problem": doc.get("problem"),
                           "undone_at": doc.get("undone_at")}
    if state != "on":
        return out
    tasks = store.load()
    by_id = {t.id: t for t in tasks.tasks}
    late = waiting(doc, tasks)
    default = next((entry["name"] for entry in doc["lists"] if entry.get("default")), None)
    out.update(connected_at=doc.get("connected_at"), waiting=len(late), default_list=default,
               lists=[entry["name"] for entry in doc["lists"]], checked=bool(doc.get("checked")),
               errors=[{"title": by_id[i].title, "error": e} for i, e in doc["errors"].items() if i in by_id],
               held=[by_id[i].title for i in doc.get("held") or [] if i in by_id])
    copy = _copies()[-1] if _copies() else None
    if copy:
        ended = copy.get("ended") or {}

        def how(t: dict[str, Any]) -> str:
            link = doc["links"].get(t["id"])
            if ended.get(t["id"]):
                return ended[t["id"]]
            if link and link.get("missing"):
                return "missing"
            if link:
                return "there" if link["origin"] == "matched" else "moved"
            mine = by_id.get(t["id"])
            return "done" if mine and mine.done_at else "waiting" if mine else "missing"

        rows = [{"title": t["title"], "due": t.get("due"), "how": how(t)} for t in copy["tasks"]]
        out["move"] = {"at": copy["at"], "total": len(rows), "arrived": sum(r["how"] not in ("waiting", "missing") for r in rows), "tasks": rows}
    return out


_pinged: tuple[str, float] = ("", 0.0)


def wake_phone(now: float) -> bool:
    """Something's waiting for the phone: ask Apple to wake the app (quietly) to sync. Once per change, then every half
    hour; iOS decides whether it does. Without Apple's push key it goes when the app next runs."""
    global _pinged
    doc = _load()
    late = waiting(doc) if doc.get("state") == "on" else set(doc["links"]) if doc.get("state") == "undoing" else set()
    if not late or not doc.get("device"):
        return False
    tasks = {t.id: t for t in store.load().tasks}
    key = hashlib.sha1(json.dumps([[i, _mine(tasks[i]) if i in tasks else None, bool(i in tasks and tasks[i].done_at)] for i in sorted(late)]).encode()).hexdigest()
    if key == _pinged[0] and now - _pinged[1] < 1800:
        return False
    _pinged = (key, now)
    from app.push import appfeed

    return appfeed.wake(doc["device"])
