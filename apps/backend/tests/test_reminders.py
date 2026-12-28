"""Apple Reminders as the one task list: a pretend iPhone (as EventKit behaves, both ways it's known to) syncing with
SirisOS, cut off part way, with changes on both sides, and with reminders vanishing."""

from __future__ import annotations

import copy
import random
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.brief.service import zone
from app.devices import service as devices
from app.entrypoint import app
from app.security import service as security
from app.services import json_store
from app.tasks import reminders, service, sorting, store
from tests.test_hub import AUTH

TODAY = date(2026, 12, 26)


def day(n: int) -> str:
    return (TODAY + timedelta(days=n)).isoformat()


class Cut(Exception):
    pass


class Phone:
    """Reminders on an iPhone and the app's side of the sync."""

    def __init__(self, new_id_on_repeat: bool = False, keeps_marks: bool = True) -> None:
        self.items: dict[str, dict] = {}
        self.new_id_on_repeat = new_id_on_repeat
        self.keeps_marks = keeps_marks
        self.n = 0
        self.known: dict[str, str] = {}  # the app's own note of reminder -> task
        self.results: list[dict] = []
        self.cut_after: int | None = None  # changes made before the app is stopped
        self.cut_reply = False  # stopped before the app hears back at all
        self.touched: list[str] = []
        self.lists = [{"id": "L1", "name": "Reminders", "default": True}, {"id": "L2", "name": "Groceries"}, {"id": "L3", "name": "Kitchen Renovation"}]

    def put(self, title: str, **more) -> str:
        self.n += 1
        rid = f"r{self.n}"
        self.items[rid] = {"id": rid, "ext": f"x{self.n}", "list": "L1", "title": title, "notes": "", "due": None, "time": None, "repeat": "none",
                           "every_days": None, "words": None, "done": False, "done_at": None, "mark": None, **more}
        return rid

    def tick(self, rid: str) -> None:
        i = self.items[rid]
        now = datetime.now(timezone.utc).isoformat()
        if i["repeat"] == "none":
            i.update(done=True, done_at=now)
            return
        nxt = store.next_due(date.fromisoformat(i["due"]), "monthly" if i["repeat"] == "custom" else i["repeat"], i["every_days"]).isoformat()
        if self.new_id_on_repeat:
            i.update(done=True, done_at=now)
            self.put(**{k: v for k, v in i.items() if k not in ("id", "ext", "done", "done_at", "due")}, due=nxt)
        else:
            self.put(**{k: v for k, v in i.items() if k not in ("id", "ext", "done", "done_at")}, done=True, done_at=now)
            i["due"] = nxt

    def do(self, op: dict) -> None:
        if self.cut_after is not None:
            if self.cut_after == 0:
                raise Cut
            self.cut_after -= 1
        kind = op["kind"]
        if kind == "create":
            fields = {k: op[k] for k in ("title", "notes", "due", "time", "repeat", "every_days")}
            rid = self.put(**fields, mark=op["task"] if self.keeps_marks else None)
            self.known[rid] = op["task"]
            self.results.append({"kind": kind, "task": op["task"], "ok": True, "id": rid, "ext": self.items[rid]["ext"]})
            return
        self.touched.append(op["id"])
        item = self.items.get(op["id"])
        if item is None:
            self.results.append({"kind": kind, "task": op["task"], "ok": False, "error": "gone"})
            return
        if kind == "delete":
            del self.items[op["id"]]
        elif kind == "complete":
            if op["end"]:
                item.update(repeat="none", words=None)
            self.tick(op["id"])
        elif kind == "reopen":
            item.update(done=False, done_at=None)
        else:
            item.update({k: v for k, v in op.items() if k in ("title", "notes", "due", "time", "repeat", "every_days")})
        self.results.append({"kind": kind, "task": op["task"], "ok": True})

    def body(self, **more) -> dict:
        shown = [{**i, "mark": i["mark"] or self.known.get(i["id"])} for i in copy.deepcopy(list(self.items.values()))]
        return {"lists": self.lists, "reminders": shown, "results": self.results, **more}

    def sync(self, send, **more) -> int:
        """All the rounds; how many it took."""
        for n in range(1, 12):
            body = self.body(**more)
            out = send(body)
            self.results = []
            if self.cut_reply:
                raise Cut
            for op in out["ops"]:
                self.do(op)
            if not out["ops"]:
                return n
        raise AssertionError(f"it never settled: {out['ops']}")

    def open(self) -> list[tuple]:
        return sorted((i["title"], i["due"], i["time"], i["repeat"]) for i in self.items.values() if not i["done"])


def send(body: dict) -> dict:
    with json_store.scope():  # as one request
        return reminders.sync(reminders.Snapshot.model_validate(body), "phone", "iPhone")


def ours() -> list[tuple]:
    return sorted((t.title, t.due, t.time if t.due else None, t.repeat) for t in store.load().tasks if not t.done_at)


def task(title: str) -> store.Task:
    return next(t for t in store.load().tasks if t.title == title)


def later(minutes: int = 60) -> None:
    """As if the links were made a while ago."""
    doc = reminders._load()
    for link in doc["links"].values():
        link["at"] = (datetime.fromisoformat(link["at"]) - timedelta(minutes=minutes)).isoformat()
    reminders._save(doc)


@pytest.fixture(autouse=True)
def _day(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(service, "today", lambda: TODAY)
    monkeypatch.setattr(reminders, "_paired", lambda device: True)
    reminders._pinged = ("", 0.0)


@pytest.fixture
def list_of_four():
    store.save(store.TasksDocument(tasks=[
        store.Task(title="Pay rego", due=day(2), time="09:00", notes="At Service Vic"), store.Task(title="Bins", due=day(1), repeat="weekly"),
        store.Task(title="Someday thing"), store.Task(title="Old one", due=day(-1), done_at=store.now())]))


def test_the_move_copies_open_tasks_once_and_brings_every_list_in(list_of_four):
    phone = Phone()
    phone.put("Milk", list="L2")
    phone.put("Call Mum", due=day(0), time="17:00")
    phone.put("Ages ago", done=True, done_at="2026-01-01T00:00:00+00:00")
    before = copy.deepcopy(phone.items)
    assert send(phone.body())["reason"] == "new"  # nothing until you say
    phone.sync(send, connect=True)
    assert phone.open() == ours() == sorted([("Pay rego", day(2), "09:00", "none"), ("Bins", day(1), None, "weekly"), ("Someday thing", None, None, "none"),
                                             ("Milk", None, None, "none"), ("Call Mum", day(0), "17:00", "none")])
    assert {k: v for k, v in phone.items.items() if k in before} == before and not phone.touched, "yours are untouched"
    assert [t.title for t in store.load().tasks if t.done_at] == ["Old one"]
    s = reminders.status()
    assert s["move"]["total"] == s["move"]["arrived"] == 3 and s["waiting"] == 0 and s["default_list"] == "Reminders"
    assert reminders.marks()[task("Milk").id]["list"] == "Groceries"
    n = len(phone.items)
    assert phone.sync(send) == 1 and len(phone.items) == n and not phone.touched, "a second sync changes nothing"


def test_one_you_already_had_is_used_not_doubled():
    store.save(store.TasksDocument(tasks=[store.Task(title="Call Mum", due=day(0)), store.Task(title="buy milk"), store.Task(title="Book dentist", due=day(3))]))
    phone = Phone()
    phone.put("Call mum ", due=day(0))
    phone.put("Buy milk", due=day(4))
    phone.put("Book dentist", due=day(9))  # another day: not the same thing, so both are kept
    before = copy.deepcopy(phone.items)
    phone.sync(send, connect=True)
    assert len(phone.open()) == 4 and len(ours()) == 4
    assert {k: v for k, v in phone.items.items() if k in before} == before
    assert [r["how"] for r in reminders.status()["move"]["tasks"]] == ["there", "there", "moved"]


@pytest.mark.parametrize("marks", [True, False])
@pytest.mark.parametrize("cut", [0, 1, 2])
def test_cut_off_part_way_nothing_is_lost_or_doubled(list_of_four, cut, marks):
    phone = Phone(keeps_marks=marks)
    phone.put("Milk")
    phone.cut_after = cut
    with pytest.raises(Cut):
        phone.sync(send, connect=True)
    phone.cut_after, phone.results = None, []  # the app starts again, not knowing how it went
    if not marks:
        phone.known = {}  # not even its own note of what it made
    phone.sync(send)
    assert phone.open() == ours() and len(ours()) == 4


def test_cut_off_before_the_answer_arrives(list_of_four):
    phone = Phone()
    phone.cut_reply = True
    with pytest.raises(Cut):
        phone.sync(send, connect=True)
    phone.cut_reply = False
    phone.sync(send)
    assert phone.open() == ours() and len(ours()) == 3
    assert len(reminders._copies()) == 1


def test_done_in_one_place_is_done_in_both(list_of_four):
    phone = Phone()
    mum = phone.put("Call Mum", due=day(0))
    phone.put("Milk")
    phone.sync(send, connect=True)
    phone.tick(mum)
    service.many([f"sirisos:{task('Milk').id}"], "done")
    phone.sync(send)
    assert task("Call Mum").done_at and task("Milk").done_at
    assert "Milk" not in [t[0] for t in phone.open()]
    assert [t["title"] for t in service.done_today(datetime.now(zone()).date())].count("Call Mum") == 1
    assert phone.sync(send) == 1
    # Unticked again, each way.
    phone.items[mum].update(done=False, done_at=None)
    doc = store.load()
    next(t for t in doc.tasks if t.title == "Milk").done_at = None
    store.save(doc)
    phone.sync(send)
    assert not task("Call Mum").done_at and phone.open() == ours()


@pytest.mark.parametrize("new_id", [True, False])
def test_a_repeat_ticked_either_side_moves_on_once(new_id):
    store.save(store.TasksDocument(tasks=[store.Task(title="Bins", due=day(1), repeat="weekly")]))
    phone = Phone(new_id_on_repeat=new_id)
    phone.sync(send, connect=True)
    bins = f"sirisos:{task('Bins').id}"
    service.many([bins], "done")
    phone.sync(send)
    assert phone.open() == ours() == [("Bins", day(8), None, "weekly")]
    phone.tick(next(i["id"] for i in phone.items.values() if not i["done"]))
    phone.sync(send)
    assert phone.open() == ours() == [("Bins", day(15), None, "weekly")]
    service.many([bins], "done")
    service.many([bins], "done")  # twice before the phone hears
    phone.sync(send)
    assert phone.open() == ours() == [("Bins", day(29), None, "weekly")]
    assert sum(i["done"] for i in phone.items.values()) == 4
    assert next(t for t in store.load().tasks if not t.done_at).id == bins.split(":")[1]


@pytest.mark.parametrize("new_id", [True, False])
def test_a_repeat_only_reminders_can_work_out(new_id):
    phone = Phone(new_id_on_repeat=new_id)
    phone.put("Water filter", due=day(1), repeat="custom", words="Every 3 months")
    phone.sync(send, connect=True)
    assert reminders.marks()[task("Water filter").id]["repeat_words"] == "Every 3 months"
    service.many([f"sirisos:{task('Water filter').id}"], "done")
    phone.sync(send)
    assert [t[:2] for t in ours()] == [("Water filter", "2027-01-27")] == [t[:2] for t in phone.open()]


def test_letting_go_of_a_repeat_stops_it():
    from app.smart import stale

    store.save(store.TasksDocument(tasks=[store.Task(title="Bins", due=day(1), repeat="weekly")]))
    phone = Phone()
    phone.sync(send, connect=True)
    stale.triage(f"sirisos:{task('Bins').id}", "drop", on=TODAY)
    phone.sync(send)
    assert not phone.open() and not ours()


def test_changes_go_both_ways_and_the_phone_wins_a_clash(list_of_four):
    phone = Phone()
    phone.sync(send, connect=True)
    rego = next(i for i in phone.items.values() if i["title"] == "Pay rego")
    service.update(f"sirisos:{task('Pay rego').id}", {"due": day(5), "time": "10:00"})
    rego["title"] = "Pay the rego"
    phone.sync(send)
    assert (rego["title"], rego["due"], rego["time"]) == ("Pay the rego", day(5), "10:00") and phone.open() == ours()
    service.update(f"sirisos:{task('Pay the rego').id}", {"title": "Here"})
    rego["title"] = "There"
    phone.sync(send)
    assert "There" in [t[0] for t in ours()] and phone.open() == ours()
    service.snooze(f"sirisos:{task('There').id}", TODAY + timedelta(days=9))
    phone.sync(send)
    assert rego["due"] == day(9)


def test_deleted_on_either_side(list_of_four):
    phone = Phone()
    phone.put("Milk")
    phone.sync(send, connect=True)
    later()
    del phone.items[next(k for k, i in phone.items.items() if i["title"] == "Pay rego")]
    service.delete(f"sirisos:{task('Someday thing').id}")
    phone.sync(send)
    assert phone.open() == ours() == [("Bins", day(1), None, "weekly"), ("Milk", None, None, "none")]


def test_many_gone_at_once_are_kept_until_you_say():
    phone = Phone()
    for n in range(12):
        phone.put(f"Thing {n}")
    phone.sync(send, connect=True)
    kept, phone.items = phone.items, {k: v for k, v in phone.items.items() if k in ("r1", "r2")}
    phone.sync(send)
    assert len(ours()) == 12 and len(reminders.status()["held"]) == 10
    phone.items = kept  # iCloud came back
    phone.sync(send)
    assert not reminders.status()["held"] and len(phone.items) == 12
    phone.items = {}
    phone.sync(send)
    assert len(ours()) == 12, "all of them: held too"
    reminders.settle_held("restore")
    phone.sync(send)
    assert len(phone.open()) == 12 == len(ours())
    later()
    phone.items = {}
    phone.sync(send)
    reminders.settle_held("remove")
    phone.sync(send)
    assert not ours() and not phone.items


def test_no_lists_means_no_access_not_nothing_there(list_of_four):
    phone = Phone()
    phone.sync(send, connect=True)
    out = send({"lists": [], "reminders": []})
    assert out["ops"] == [] and len(ours()) == 3 and not reminders.status()["held"]


def test_a_new_phone_with_new_ids_is_the_same_reminders(list_of_four):
    phone = Phone()
    phone.put("Milk")
    phone.sync(send, connect=True)
    for n, i in enumerate(list(phone.items.values())):
        i["id"] = f"new{n}"
    phone.items = {i["id"]: i for i in phone.items.values()}
    before = [t.id for t in store.load().tasks]
    phone.sync(send)
    assert [t.id for t in store.load().tasks] == before and len(phone.items) == 4
    for n, i in enumerate(phone.items.values()):  # moved to another account: nothing the same but the reminder itself
        i.update(ext=f"other{n}", mark=None)
    phone.items = {f"z{i['id']}": {**i, "id": f"z{i['id']}"} for i in phone.items.values()}
    phone.known = {}
    phone.sync(send)
    assert [t.id for t in store.load().tasks] == before and len(phone.items) == 4


def test_an_old_copy_of_the_list_put_back_never_deletes_reminders(list_of_four):
    old = store.load()
    phone = Phone()
    phone.put("Milk")
    phone.sync(send, connect=True)
    store.save(old)
    phone.sync(send)
    assert phone.open() == ours() and len(ours()) == 4
    reminders._save({**reminders._load(), "state": None})  # and its own notes lost
    phone.sync(send, connect=True)
    assert phone.open() == ours() and len(ours()) == 4


def test_undo_puts_everything_back(list_of_four):
    phone = Phone()
    milk = phone.put("Milk")
    phone.put("Call Mum")
    before = copy.deepcopy(phone.items)
    was = ours()
    phone.sync(send, connect=True)
    service.many([f"sirisos:{task('Milk').id}"], "done")  # not on the phone yet
    reminders.undo()
    assert ours() == was
    assert reminders.status()["state"] == "undoing"
    phone.sync(send)
    assert set(phone.items) == set(before) and phone.items[milk]["done"]
    assert reminders.status()["state"] == "off" and send(phone.body())["reason"] == "off"
    phone.sync(send, connect=True)  # and again, later
    assert phone.open() == ours() and len(ours()) == 4


def test_undo_never_brings_back_what_you_finished(list_of_four):
    phone = Phone()
    phone.sync(send, connect=True)
    phone.tick(next(k for k, i in phone.items.items() if i["title"] == "Pay rego"))
    phone.sync(send)
    doc = store.load()
    doc.tasks = [t for t in doc.tasks if t.title == "Bins"]  # tidied away since, and one lost
    store.save(doc)
    assert reminders.undo()["back"] == 1
    assert [t[0] for t in ours()] == ["Bins", "Someday thing"]


def test_undoing_an_import_never_deletes_your_reminders(monkeypatch):
    from app import changes

    monkeypatch.setenv("SIRISOS_CHANGES", "1")
    phone = Phone()
    phone.put("Milk")
    store.save(store.TasksDocument(tasks=[store.Task(title="Mine")]))
    phone.sync(send, connect=True)
    changes.undo(changes.latest("tasks.json"))
    phone.sync(send)
    assert "Milk" in [t[0] for t in phone.open()] and "Milk" in [t[0] for t in ours()]
    added = service.add(store.Task(title="Oops"))
    phone.sync(send)
    service.delete(f"sirisos:{added.id}", undoing=True)
    phone.sync(send)
    assert "Oops" not in [t[0] for t in phone.open()]


def test_one_deleted_here_goes_from_the_phone_and_undo_brings_it_back(monkeypatch):
    from app import changes

    monkeypatch.setenv("SIRISOS_CHANGES", "1")
    for synced in (True, False):   # undone after the phone heard, and before
        phone = Phone()
        store.save(store.TasksDocument(tasks=[store.Task(title="Ring Sam", notes="About Saturday", due=day(2), time="09:00"), store.Task(title="Bins", due=day(1), repeat="weekly")]))
        reminders._save({})
        phone.sync(send, connect=True)
        for title in ("Ring Sam", "Bins"):
            service.delete(f"sirisos:{task(title).id}")
            if synced:
                phone.sync(send)
                assert title not in [t[0] for t in phone.open()]
            changes.undo(changes.latest("tasks.json"))
            phone.sync(send)
            assert phone.open() == ours() == [("Bins", day(1), None, "weekly"), ("Ring Sam", day(2), "09:00", "none")], (title, synced)
        assert task("Ring Sam").notes == "About Saturday"


def test_only_reminders_alerts_once_a_time_is_there():
    now = datetime.combine(TODAY, datetime.min.time(), zone()).replace(hour=9, minute=1)
    store.save(store.TasksDocument(tasks=[store.Task(title="Ring", due=day(0), time="09:00", area="personal")]))
    assert [t.title for t in service.due_now(now)] == ["Ring"]
    phone = Phone()
    phone.sync(send, connect=True)
    assert service.due_now(now) == []
    service.add(store.Task(title="Just added", due=day(0), time="09:00", area="personal"))
    service.update(f"sirisos:{task('Ring').id}", {"time": "09:01"})
    assert sorted(t.title for t in service.due_now(now)) == ["Just added", "Ring"], "neither time has reached Reminders"
    phone.sync(send)
    assert service.due_now(now) == []


def test_the_morning_and_free_time_nudges_leave_reminders_to_reminders():
    import asyncio

    from app.push import events

    phone = Phone()
    phone.put("From the phone", due=day(0))
    phone.sync(send, connect=True)
    morning = datetime.combine(TODAY, datetime.min.time(), zone()).replace(hour=8)
    assert asyncio.run(events.tasks_today(None, morning)) == []
    service.add(store.Task(title="Not there yet", due=day(0), area="personal"))
    assert [m["title"] for m in asyncio.run(events.tasks_today(None, morning))] == ["Not there yet"]


def test_the_phone_is_woken_once_for_each_change(monkeypatch):
    from app.push import appfeed

    woken = []
    monkeypatch.setattr(appfeed, "wake", lambda device: woken.append(device) or True)
    phone = Phone()
    phone.sync(send, connect=True)
    assert not reminders.wake_phone(0)
    service.add(store.Task(title="One"))
    assert reminders.wake_phone(0) and not reminders.wake_phone(60)
    service.add(store.Task(title="Two"))
    assert reminders.wake_phone(120) and reminders.wake_phone(120 + 1801) and woken == ["phone"] * 3
    phone.sync(send)
    assert not reminders.wake_phone(9999)


# -- projects ----------------------------------------------------------------------------------------------------------

PROJECTS = [{"title": "Kitchen Renovation", "aliases": [], "status": "active", "path": "01-Projects/Kitchen Renovation.md"},
            {"title": "Home Lab", "aliases": ["NAS"], "status": "active", "path": "01-Projects/Home Lab.md"},
            {"title": "Home Lab Rebuild", "aliases": [], "status": "active", "path": "01-Projects/Home Lab Rebuild.md"}]


def sort(monkeypatch, answer: str | None) -> list[str]:
    import asyncio

    from app.everyday import common
    from app.siris_projects import service as projects

    asked: list[str] = []

    async def listed(hub):
        return PROJECTS

    async def llm(hub, prompt, task, timeout=0):
        asked.append(prompt)
        return answer

    monkeypatch.setattr(projects, "_listed", listed)
    monkeypatch.setattr(common, "llm", llm)
    asyncio.run(sorting.sort(None))
    return asked


def test_sorting_into_projects_never_touches_reminders(monkeypatch):
    phone = Phone()
    phone.put("Choose tiles", list="L3")
    phone.put("Order drives for the NAS")
    phone.put("Plan the home lab rebuild")
    phone.put("Buy a new switch")
    phone.put("Buy milk")
    phone.sync(send, connect=True)
    before = copy.deepcopy(phone.items)
    asked = sort(monkeypatch, 'Sure: {"1": "home lab", "2": "Not a project", "9": "Home Lab"}')
    got = {t.title: t.project for t in store.load().tasks}
    assert got == {"Choose tiles": "Kitchen Renovation", "Order drives for the NAS": "Home Lab", "Plan the home lab rebuild": "Home Lab Rebuild",
                   "Buy a new switch": "Home Lab", "Buy milk": None}
    assert len(asked) == 1 and "Choose tiles" not in asked[0]
    assert phone.sync(send) == 1 and phone.items == before and not phone.touched
    assert sort(monkeypatch, "{}") == [], "asked once"
    # Yours to change, and it stays.
    service.update(f"sirisos:{task('Choose tiles').id}", {"project": None})
    service.many([f"sirisos:{task('Buy milk').id}"], "project", project="Kitchen Renovation")
    sort(monkeypatch, None)
    assert task("Choose tiles").project is None and task("Buy milk").project == "Kitchen Renovation"
    assert phone.sync(send) == 1 and phone.items == before
    phone.tick(next(k for k, i in phone.items.items() if i["title"] == "Buy milk"))  # ticking still counts in both
    phone.sync(send)
    assert task("Buy milk").done_at


def test_no_answer_is_asked_again(monkeypatch):
    store.save(store.TasksDocument(tasks=[store.Task(title="Thing")]))
    assert len(sort(monkeypatch, None)) == 1 and len(sort(monkeypatch, "no idea")) == 1 and len(sort(monkeypatch, "{}")) == 1 and sort(monkeypatch, "{}") == []


def test_a_project_pages_notes_become_its_project():
    store.save(store.TasksDocument(tasks=[store.Task(title="Levels", notes="Ring first · Project: Home Lab"), store.Task(title="B", notes="Project: Home Lab")]))
    phone = Phone()
    phone.sync(send, connect=True)
    assert (task("Levels").notes, task("Levels").project, task("B").notes) == ("Ring first", "Home Lab", "")
    assert sorted(i["notes"] for i in phone.items.values()) == ["", "Ring first"]


# -- anything at all, in any order ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("seed", range(60))
def test_whatever_happens_both_end_up_the_same(seed):
    """Random changes on both sides with syncs cut off at random. At the end the two lists agree, and every title ever
    added is still there unless it was ticked or deleted."""
    rnd = random.Random(seed)
    phone = Phone(new_id_on_repeat=rnd.random() < .5, keeps_marks=rnd.random() < .7)
    store.save(store.TasksDocument(tasks=[store.Task(title=f"S{n}", due=rnd.choice([None, day(n)]), repeat=rnd.choice(["none", "none", "weekly"]) if n % 2 else "none")
                                          for n in range(6)]))
    doc = store.load()
    for t in doc.tasks:
        if t.repeat != "none" and not t.due:
            t.due = day(1)
    store.save(doc)
    for n in range(4):
        phone.put(f"P{n}", due=rnd.choice([None, day(n)]))
    alive = {f"S{n}" for n in range(6)} | {f"P{n}" for n in range(4)}
    count = 0

    def attempt() -> None:
        phone.cut_after = rnd.choice([None, None, 0, 1, 2])
        phone.cut_reply = rnd.random() < .15
        try:
            phone.sync(send, connect=True)
        except Cut:
            phone.results = []
        phone.cut_after, phone.cut_reply = None, False

    attempt()
    for _ in range(25):
        what = rnd.choice(["add", "padd", "tick", "ptick", "move", "pmove", "rename", "del", "pdel", "sync", "sync"])
        mine = [t for t in store.load().tasks if not t.done_at]
        theirs = [i for i in phone.items.values() if not i["done"]]
        t, i = rnd.choice(mine) if mine else None, rnd.choice(theirs) if theirs else None
        count += 1
        if what == "add":
            service.add(store.Task(title=f"A{count}", due=rnd.choice([None, day(3)])))
            alive.add(f"A{count}")
        elif what == "padd":
            phone.put(f"B{count}")
            alive.add(f"B{count}")
        elif what == "tick" and t:
            service.many([f"sirisos:{t.id}"], "done")
            alive -= {t.title} if t.repeat == "none" else set()
        elif what == "ptick" and i:
            alive -= {i["title"]} if i["repeat"] == "none" else set()
            phone.tick(i["id"])
        elif what == "move" and t:
            service.snooze(f"sirisos:{t.id}", TODAY + timedelta(days=rnd.randint(1, 30)))
        elif what == "pmove" and i:
            i["due"] = day(rnd.randint(1, 30))
        elif what == "rename" and t and t.repeat == "none":
            service.update(f"sirisos:{t.id}", {"notes": f"n{count}"})
        elif what == "del" and t:
            service.delete(f"sirisos:{t.id}")
            alive.discard(t.title)
        elif what == "pdel" and i:
            del phone.items[i["id"]]
            alive.discard(i["title"])
        elif what == "sync":
            attempt()
    phone.sync(send, connect=True)
    if reminders.status().get("held"):
        reminders.settle_held("restore")
    later()
    phone.sync(send)
    if reminders.status().get("held"):
        reminders.settle_held("restore")
        phone.sync(send)
    assert phone.open() == ours()
    titles = [t[0] for t in ours()]
    assert len(titles) == len(set(titles)), f"doubled: {titles}"
    lost = alive - set(titles)
    assert not lost, f"lost: {lost}"


# -- the routes ----------------------------------------------------------------------------------------------------------


def test_only_the_app_syncs_and_the_page_shows_it(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_DEVICES_PATH", str(tmp_path / "devices.json"))
    devices.reset()
    security.reset()
    client = TestClient(app)
    phone = Phone()
    phone.put("Milk", list="L2")
    assert client.post("/api/v1/tasks/reminders/sync", headers=AUTH, json=phone.body()).status_code == 403
    code = client.post("/api/v1/devices/pair", headers=AUTH).json()["code"]
    token = client.post("/api/v1/devices/claim", json={"code": code, "name": "Test iPhone", "platform": "ios"}).json()["access_token"]
    mine = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/v1/tasks/reminders", headers=AUTH).json()["state"] == "new"
    phone.sync(lambda body: client.post("/api/v1/tasks/reminders/sync", headers=mine, json=body).json(), connect=True)
    body = client.get("/api/v1/tasks?all=true", headers=AUTH).json()
    assert body["reminders"] and [(t["title"], t["list"], t["waiting"]) for t in body["groups"]["someday"]] == [("Milk", "Groceries", False)]
    assert client.get("/api/v1/tasks/reminders", headers=AUTH).json()["phone"] == "Test iPhone"
    client.post("/api/v1/tasks/reminders/lost", headers=mine)
    assert "isn't allowed" in client.get("/api/v1/tasks/reminders", headers=AUTH).json()["problem"]
    assert client.post("/api/v1/tasks/reminders/checked", headers=AUTH).json()["checked"]
    assert client.post("/api/v1/tasks/reminders/held", headers=AUTH, json={"action": "remove"}).json()["tasks"] == 0
    assert client.post("/api/v1/tasks/reminders/undo", headers=AUTH).status_code == 200
    assert client.post("/api/v1/tasks/reminders/undo", headers=AUTH).status_code == 409
    devices.reset()
    security.reset()


def test_a_second_iphone_waits_unless_you_choose_it():
    phone = Phone()
    phone.sync(send, connect=True)
    other = {**phone.body(), "connect": True}
    out = reminders.sync(reminders.Snapshot.model_validate(other), "ipad", "iPad")
    assert (out["connected"], out["reason"], out["other"]) == (False, "other", "iPhone")
    assert reminders.sync(reminders.Snapshot.model_validate({**other, "take_over": True}), "ipad", "iPad")["connected"]


def test_a_task_added_or_changed_elsewhere_while_a_sync_is_running_is_kept(monkeypatch):
    phone = Phone()
    phone.put("Milk")
    service.add(store.Task(title="Pay rego"))
    phone.sync(send, connect=True)
    phone.put("Eggs")
    save, once = store.save, []

    def slow_save(doc):
        if not once:
            once.append(1)
            import threading

            def other():  # another request, part way through this one
                with json_store.scope():
                    service.add(store.Task(title="Call Sam"))
                    service.update(f"sirisos:{task('Milk').id}", {"project": "Shopping"})

            t = threading.Thread(target=other)
            t.start()
            t.join(10)
        save(doc)

    monkeypatch.setattr(store, "save", slow_save)
    phone.sync(send)
    phone.sync(send)
    assert [t[0] for t in ours()] == ["Call Sam", "Eggs", "Milk", "Pay rego"] == [i[0] for i in phone.open()]
    assert task("Milk").project == "Shopping"


def test_without_the_app_connected_tasks_are_as_they_were(monkeypatch):
    """Nothing changes for the list, alerts or ticks until the iPhone app connects."""
    t = service.add(store.Task(title="Call the plumber", due=day(0), time="09:00"))
    at = datetime(TODAY.year, TODAY.month, TODAY.day, 9, 1, tzinfo=zone())
    assert [x.id for x in service.due_now(at)] == [t.id]
    service.delete(f"sirisos:{t.id}")
    assert ours() == [] and reminders.status()["state"] == "new" and reminders._load()["links"] == {}
