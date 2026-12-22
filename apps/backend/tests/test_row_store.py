"""12.65: workouts and transactions in a database, with nothing lost whatever happens to either file."""

import json
import sqlite3
import threading

import pytest

from app import changes
from app.backup import service as backup
from app.services import json_store, row_store


def tx(i, day="2026-12-01", amount=-5.0):
    return {"id": f"t{i:04}", "date": day, "amount": amount, "description": f"Shop {i}"}


def doc(n=3):
    return {"transactions": [tx(i) for i in range(n)], "rules": {"shop": "food"}, "accounts": [], "balances": [], "imports": [], "deduped": 1}


@pytest.fixture
def path(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SIRISOS_BACKUP_DIR", str(tmp_path / "backups"))
    (tmp_path / "data").mkdir()
    monkeypatch.delenv("SIRISOS_BUDGET_ACTUALS_PATH", raising=False)
    yield tmp_path / "data" / "budget-actuals.json"


def fresh():
    """As after a restart."""
    row_store._docs.clear()


def rows(path):
    with sqlite3.connect(path.with_suffix(".db")) as db:
        return dict(db.execute("SELECT id, body FROM rows").fetchall())


def test_the_file_is_brought_in_and_only_changed_rows_are_written(path, monkeypatch):
    path.write_text(json.dumps(doc(500)))
    got = json_store.read(path, None)
    assert got == doc(500)
    seen = []
    real = sqlite3.connect

    def watch(*a, **k):
        db = real(*a, **k)
        db.set_trace_callback(lambda q: seen.append(q) if q.startswith(("INSERT INTO rows", "DELETE FROM rows")) else None)
        return db

    monkeypatch.setattr(row_store.sqlite3, "connect", watch)
    got["transactions"][7]["category"] = "food"
    del got["transactions"][9]
    json_store.write(path, got)
    assert len(seen) == 2
    fresh()
    assert json_store.read(path, None) == got


def test_what_is_read_is_yours_to_change(path):
    json_store.write(path, doc())
    json_store.read(path, None)["transactions"][0]["amount"] = 99
    assert json_store.read(path, None)["transactions"][0]["amount"] == -5.0


def test_the_file_follows_and_a_stop_before_it_does_loses_nothing(path, monkeypatch):
    json_store.write(path, doc(2))
    monkeypatch.setenv("SIRISOS_MIRROR_S", "600")
    json_store.write(path, doc(5))
    assert len(json.loads(path.read_text())["transactions"]) == 2  # not yet
    for d in row_store._docs.values():
        d.timer and d.timer.cancel()
    fresh()  # killed there
    assert len(json_store.read(path, None)["transactions"]) == 5
    json_store.write(path, doc(6))
    row_store.settle_all()
    assert json.loads(path.read_text()) == json_store.read(path, None)
    assert not list(path.parent.glob("*.before-import.*"))
    for d in row_store._docs.values():
        d.timer and d.timer.cancel()


def test_a_file_changed_by_another_hand_is_brought_in_and_the_old_kept(path):
    json_store.write(path, doc(5))
    path.write_text(json.dumps(doc(2)))  # an older SirisOS, or a restore
    assert len(json_store.read(path, None)["transactions"]) == 2
    kept = list(path.parent.glob("budget-actuals.before-import.*.json"))
    assert len(kept) == 1 and len(json.loads(kept[0].read_text())["transactions"]) == 5
    fresh()
    assert len(json_store.read(path, None)["transactions"]) == 2


def test_a_change_waiting_to_be_copied_never_writes_over_a_restored_file(path, monkeypatch):
    json_store.write(path, doc(2))
    monkeypatch.setenv("SIRISOS_MIRROR_S", "600")
    json_store.write(path, doc(5))
    path.write_text(json.dumps(doc(9)))
    row_store.settle_all()
    assert len(json.loads(path.read_text())["transactions"]) == 9 == len(json_store.read(path, None)["transactions"])
    for d in row_store._docs.values():
        d.timer and d.timer.cancel()


def test_a_damaged_file_or_database_falls_back_on_the_other(path):
    json_store.write(path, doc(4))
    path.write_text("{ half a fi")
    assert len(json_store.read(path, None)["transactions"]) == 4
    fresh()
    assert len(json_store.read(path, None)["transactions"]) == 4
    json_store.write(path, doc(4) | {"rules": {}})
    assert json.loads(path.read_text())["rules"] == {}
    fresh()
    path.with_suffix(".db").write_bytes(b"not a database at all, sadly" * 50)
    assert len(json_store.read(path, None)["transactions"]) == 4
    assert list(path.parent.glob("budget-actuals.broken.*.db"))
    path.unlink()
    assert len(json_store.read(path, None)["transactions"]) == 4


def test_a_backup_has_the_newest_and_restores(path, monkeypatch):
    json_store.write(path, doc(2))
    monkeypatch.setenv("SIRISOS_MIRROR_S", "600")
    json_store.write(path, doc(5))
    made = backup.create("manual")
    names = [f["path"] for f in backup.manifest(made["name"])["files"]]
    assert "budget-actuals.json" in names and not [n for n in names if n.endswith(".db")]
    json_store.write(path, doc(1))
    undo = backup.restore(made["name"])["undo"]
    assert len(json_store.read(path, None)["transactions"]) == 5
    backup.restore(undo)
    assert len(json_store.read(path, None)["transactions"]) == 1
    for d in row_store._docs.values():
        d.timer and d.timer.cancel()


def test_changes_made_together_all_stay(path):
    json_store.write(path, doc(0))

    def add(n):
        for i in range(8):
            with json_store.scope():
                d = json_store.read(path, None)
                d["transactions"].append(tx(n * 100 + i))
                json_store.write(path, d)

    threads = [threading.Thread(target=add, args=(n,)) for n in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(json_store.read(path, None)["transactions"]) == 48
    fresh()
    assert len(json_store.read(path, None)["transactions"]) == 48 == len(rows(path))


def test_two_edits_to_one_workout_merge(monkeypatch, tmp_path):
    p = tmp_path / "gym.json"
    monkeypatch.setenv("SIRISOS_GYM_PATH", str(p))
    json_store.write(p, {"sessions": [{"id": "a", "started_at": "2026-01-01", "note": "", "title": "A"}]})
    with json_store.scope():
        mine = json_store.read(p, None)
        with json_store.scope():
            theirs = json_store.read(p, None)
            theirs["sessions"][0]["note"] = "theirs"
            json_store.write(p, theirs)
        mine["sessions"][0]["title"] = "mine"
        json_store.write(p, mine)
    assert json_store.read(p, None)["sessions"] == [{"id": "a", "started_at": "2026-01-01", "note": "theirs", "title": "mine"}]


def test_items_without_ids_of_their_own_still_keep(path):
    odd = doc(0) | {"transactions": [{"id": "same", "n": 1}, {"id": "same", "n": 2}, {"n": 3}]}
    json_store.write(path, odd)
    fresh()
    assert json_store.read(path, None) == odd
    json_store.write(path, doc(2))
    assert json_store.read(path, None) == doc(2)


def test_history_and_undo_work_on_rows(path, monkeypatch):
    monkeypatch.setenv("SIRISOS_CHANGES", "1")
    json_store.write(path, doc(3))
    d = json_store.read(path, None)
    del d["transactions"][1]
    json_store.write(path, d)
    changes.settle()
    newest = changes.listing()["saves"][0]
    assert newest["area"] == "Spending" and newest["total"] == 1 and newest["changes"][0]["label"] == "Shop 1"
    changes.undo(newest["id"])
    assert json_store.read(path, None) == doc(3)
    changes.settle()


# -- live updates and several tasks at once (12.65) --------------------------------------------------------


@pytest.fixture
def client(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from app.auth import require_user
    from app.entrypoint import app

    monkeypatch.setenv("SIRISOS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SIRISOS_CHANGES", "1")
    (tmp_path / "data").mkdir()
    app.dependency_overrides[require_user] = lambda: "brad"
    yield TestClient(app)
    changes.settle()
    app.dependency_overrides.clear()


def test_a_change_is_told_to_other_screens_and_says_who_made_it(client):
    import asyncio

    from app import live

    async def listen():
        me = live.Listener()
        live._listeners.add(me)
        try:
            await asyncio.to_thread(client.post, "/api/v1/tasks", json={"title": "x"}, headers={"X-Sirisos-Client": "phone1"})
            await asyncio.wait_for(me.ready.wait(), 5)
            return me.lists, me.by
        finally:
            live._listeners.discard(me)

    lists, by = asyncio.run(listen())
    assert lists == {"tasks"} and by == {"phone1"}
    now = f"{live._boot}-{live._count}"
    assert live.missed(now) == [] and live.missed("older-3") == ["*"] and live.missed("junk") == ["*"]
    json_store.write(json_store.data_path("SIRISOS_PASSKEYS_PATH", "passkeys.json"), {})
    assert live.missed(now) == []  # not a list anyone's shown
    client.post("/api/v1/tasks", json={"title": "y"})
    assert live.missed(now) == ["tasks"]


def test_the_stream_needs_signing_in():
    from fastapi.testclient import TestClient

    from app.entrypoint import app

    assert TestClient(app).get("/api/v1/live").status_code == 401


def _tasks(client):
    return {t["title"]: t for g in client.get("/api/v1/tasks?all=true").json()["groups"].values() for t in g}


def test_several_tasks_move_finish_and_delete_together_and_undo(client):
    for n in "abcd":
        client.post("/api/v1/tasks", json={"title": n, "due": "2026-12-01"})
    client.post("/api/v1/tasks", json={"title": "bins", "due": "2026-12-01", "repeat": "weekly"})
    ids = {k: v["id"] for k, v in _tasks(client).items()}
    r = client.post("/api/v1/tasks/many", json={"ids": [ids["a"], ids["b"], "sirisos:gone"], "action": "move", "until": "2027-03-04"}).json()
    assert r["changed"] == 2 and r["missing"] == 1 and _tasks(client)["a"]["due"] == _tasks(client)["b"]["due"] == "2027-03-04"
    assert client.post(f"/api/v1/changes/{r['undo']}/undo").json()["undone"] == 2 and _tasks(client)["a"]["due"] == "2026-12-01"
    client.post("/api/v1/tasks/many", json={"ids": [ids["a"]], "action": "move", "until": None})
    assert _tasks(client)["a"]["due"] is None
    client.post("/api/v1/tasks/many", json={"ids": [ids["c"], ids["bins"]], "action": "done"})
    assert "c" not in _tasks(client) and _tasks(client)["bins"]["due"] > "2026-12-20"  # a repeat rolls on
    gone = client.post("/api/v1/tasks/many", json={"ids": [ids["a"], ids["b"], ids["d"]], "action": "delete"}).json()
    assert set(_tasks(client)) == {"bins"}
    client.post(f"/api/v1/changes/{gone['undo']}/undo")
    assert set(_tasks(client)) == {"a", "b", "d", "bins"}
    assert client.post("/api/v1/tasks/many", json={"ids": ["sirisos:zzz"], "action": "done"}).status_code == 404
    assert client.post("/api/v1/tasks/many", json={"ids": [ids["a"]], "action": "area"}).status_code == 422
    assert client.post("/api/v1/tasks/many", json={"ids": [ids["a"]], "action": "move", "until": "2027-02-31"}).status_code == 422


# -- tasks and habits (NEXT_VERSION): kept in the list's own order ---------------------------------------------------


def habit(i, **more):
    return {"id": f"h{i}", "name": f"Habit {i}", "done": [], "archived": False, **more}


@pytest.fixture
def mind(path, monkeypatch):
    monkeypatch.delenv("SIRISOS_MIND_PATH", raising=False)
    monkeypatch.setenv("SIRISOS_CHANGES", "1")
    if changes.saved not in json_store.watchers:
        monkeypatch.setattr(json_store, "watchers", [*json_store.watchers, changes.saved])
    p = path.parent / "mind.json"
    p.write_text(json.dumps({"journal": [{"id": "j1", "text": "Mine"}], "habits": [habit(i) for i in range(5)], "clarity": {}}))
    return p


def order(p):
    return [h["id"] for h in json_store.read(p, None)["habits"]]


def test_habits_stay_in_the_order_you_put_them(mind):
    d = json_store.read(mind, None)
    d["habits"][0], d["habits"][3] = d["habits"][3], d["habits"][0]
    d["habits"].insert(2, habit(9))
    json_store.write(mind, d)
    want = ["h3", "h1", "h9", "h2", "h0", "h4"]
    assert order(mind) == want
    fresh()
    assert order(mind) == want
    row_store.settle_all()
    kept = json.loads(mind.read_text())
    assert [h["id"] for h in kept["habits"]] == want and kept["journal"] == [{"id": "j1", "text": "Mine"}]


def test_ticking_a_habit_writes_only_that_habit(mind, monkeypatch):
    d = json_store.read(mind, None)
    seen = []
    real = sqlite3.connect

    def watch(*a, **k):
        db = real(*a, **k)
        db.set_trace_callback(lambda q: seen.append(q) if q.startswith(("INSERT INTO rows", "DELETE FROM rows")) else None)
        return db

    monkeypatch.setattr(row_store.sqlite3, "connect", watch)
    d["habits"][2]["done"].append("2026-12-23")
    json_store.write(mind, d)
    assert len(seen) == 1 and "h2" in seen[0]


def test_undoing_a_deleted_habit_puts_it_back_in_its_place(mind):
    d = json_store.read(mind, None)
    del d["habits"][2]
    json_store.write(mind, d)
    assert order(mind) == ["h0", "h1", "h3", "h4"]
    changes.undo(changes.latest("mind.json"))
    assert order(mind) == ["h0", "h1", "h2", "h3", "h4"]
    fresh()
    assert order(mind) == ["h0", "h1", "h2", "h3", "h4"]


def test_a_new_order_isnt_listed_as_a_change_to_each_habit(mind):
    d = json_store.read(mind, None)
    d["habits"].reverse()
    json_store.write(mind, d)
    changes.settle()
    assert changes.latest("mind.json") is None and order(mind) == ["h4", "h3", "h2", "h1", "h0"]


def test_tasks_are_rows_too(path, monkeypatch):
    from app.tasks import store

    monkeypatch.delenv("SIRISOS_TASKS_PATH", raising=False)
    store.save(store.TasksDocument(tasks=[store.Task(title="Bins"), store.Task(title="Call Mum")], overlays={"x": store.Overlay(snoozed_until="2026-12-30")}))
    fresh()
    got = store.load()
    assert [t.title for t in got.tasks] == ["Bins", "Call Mum"] and got.overlays["x"].snoozed_until == "2026-12-30"
    assert (path.parent / "tasks.db").exists()


def test_the_first_saves_of_all_made_together_all_stay(path):
    """Before there's any file, both read "nothing": the second must not replace the first."""
    ready = threading.Barrier(4)

    def add(n):
        with json_store.scope():
            d = json_store.read(path, None) or {"transactions": []}
            ready.wait()
            d["transactions"].append(tx(n))
            json_store.write(path, d)

    threads = [threading.Thread(target=add, args=(n,)) for n in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert [t["id"] for t in json_store.read(path, None)["transactions"]] == [f"t{n:04}" for n in range(4)]
