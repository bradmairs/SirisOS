"""12.63: two changes at once both keep, and nothing is saved that a screen can't read back."""

import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from app.auth import require_user
from app.entrypoint import app
from app.services import json_merge, json_store


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_DATA_DIR", str(tmp_path))
    app.dependency_overrides[require_user] = lambda: "brad"
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def slow_reads(monkeypatch):
    """Every read takes long enough that changes sent together really overlap."""
    real = json_store.read

    def read(path, default):
        value = real(path, default)
        time.sleep(0.01)
        return value

    monkeypatch.setattr(json_store, "read", read)


def _together(calls):
    with ThreadPoolExecutor(8) as pool:
        return list(pool.map(lambda c: c(), calls))


def test_changes_sent_together_are_all_kept(client, slow_reads):
    out = _together([lambda i=i: client.post("/api/v1/tasks", json={"title": f"Task {i}"}) for i in range(24)])
    assert {r.status_code for r in out} == {200}
    from app.tasks import store

    assert {t.title for t in store.load().tasks} == {f"Task {i}" for i in range(24)}
    _together([lambda i=i: client.post("/api/v1/maintenance/jobs", json={"title": f"Job {i}", "room": "kitchen", "every_days": 30}) for i in range(24)])
    titles = [j["title"] for j in client.get("/api/v1/maintenance").json()["jobs"]]
    assert sum(t.startswith("Job ") for t in titles) == 24
    assert len(titles) == len(set(titles))  # the starting jobs came once, though every request arrived first


def test_changes_to_different_things_in_one_file_both_keep(tmp_path):
    path = tmp_path / "doc.json"
    json_store.write(path, {"items": [{"id": "a", "n": 1}, {"id": "b", "n": 1}], "on": True})
    here, there = threading.Barrier(2), threading.Barrier(2)

    def edit(item, field, value):
        with json_store.scope():
            doc = json_store.read(path, {})
            here.wait()
            doc["items"][item][field] = value
            there.wait()
            json_store.write(path, doc)

    threads = [threading.Thread(target=edit, args=a) for a in ((0, "n", 5), (1, "n", 7))]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert json_store.read(path, None) == {"items": [{"id": "a", "n": 5}, {"id": "b", "n": 7}], "on": True}


def test_a_write_without_a_read_or_with_merge_off_replaces(tmp_path):
    path = tmp_path / "doc.json"
    path.write_text(json.dumps({"a": 1}))
    with json_store.scope():
        json_store.write(path, {"b": 2})
    assert json.loads(path.read_text()) == {"b": 2}
    with json_store.scope():
        doc = json_store.read(path, {})
        path.write_text(json.dumps({"b": 2, "c": 3}))
        json_store.write(path, {**doc, "d": 4}, merge=False)
    assert json.loads(path.read_text()) == {"b": 2, "d": 4}


def test_a_change_made_from_an_older_read_keeps_what_came_between(tmp_path):
    path = tmp_path / "doc.json"
    json_store.write(path, {"items": [{"id": "a"}]})
    with json_store.scope():
        doc = json_store.read(path, {})
        path.write_text(json.dumps({"items": [{"id": "a"}, {"id": "b"}]}))
        json_store.read(path, {})  # something else in the same request looks again
        doc["items"].append({"id": "c"})
        json_store.write(path, doc)
    assert [i["id"] for i in json.loads(path.read_text())["items"]] == ["a", "b", "c"]


def test_a_failed_write_leaves_the_old_file_and_no_litter(tmp_path):
    path = tmp_path / "doc.json"
    json_store.write(path, {"a": 1})
    with pytest.raises(TypeError):
        json_store.write(path, {"a": object()})
    assert json.loads(path.read_text()) == {"a": 1}
    assert [p.name for p in tmp_path.iterdir()] == ["doc.json"]


def _rows(*ids):
    return [{"id": i, "v": 0} for i in ids]


@pytest.mark.parametrize(("base", "mine", "theirs", "out"), [
    (_rows("a", "b"), _rows("a", "b", "c"), _rows("a", "b", "d"), ["a", "b", "d", "c"]),
    (_rows("a", "b"), _rows("a"), _rows("a", "b", "d"), ["a", "d"]),                       # mine deleted, theirs added
    (_rows("a", "b"), _rows("c", "a", "b"), _rows("d", "a", "b"), ["c", "d", "a", "b"]),   # newest first
    (_rows("a", "b", "c"), _rows("c", "a", "b"), _rows("a", "b", "c", "d"), ["c", "a", "b", "d"]),  # mine reordered
    (_rows("a", "b", "c"), _rows("b", "c", "x"), _rows("b", "c", "y"), ["c", "y", "x"]),   # a rolling list keeps its length
    (["a", "b"], ["a", "b", "x"], ["b"], ["b", "x"]),
])
def test_lists_merge(base, mine, theirs, out):
    got = json_merge.merge({"l": base}, {"l": mine}, {"l": theirs})["l"]
    assert [i["id"] if isinstance(i, dict) else i for i in got] == out


def test_what_both_changed_keeps_the_later_save_and_work_beats_a_delete():
    assert json_merge.merge({"n": 1}, {"n": 2}, {"n": 3}) == {"n": 2}
    changed = {"id": "a", "v": 9}
    assert json_merge.merge({"l": _rows("a")}, {"l": []}, {"l": [changed]}) == {"l": [changed]}
    assert json_merge.merge({"p": [20, 10]}, {"p": [20, 15]}, {"p": [25, 10]}) == {"p": [20, 15]}


# -- saved data always reads back --------------------------------------------------------------------------------

def test_an_empty_title_never_stops_maintenance_loading(client):
    job = client.get("/api/v1/maintenance").json()["jobs"][0]
    r = client.patch(f"/api/v1/maintenance/jobs/{job['id']}", json={"title": None, "room": None, "notes": None, "every_days": 45})
    assert r.status_code == 200
    now = next(j for j in client.get("/api/v1/maintenance").json()["jobs"] if j["id"] == job["id"])
    assert (now["title"], now["room"], now["notes"], now["every_days"]) == (job["title"], job["room"], "", 45)


def test_maintenance_stops_at_its_limit_rather_than_breaking(client, monkeypatch):
    from app.maintenance import service

    monkeypatch.setattr(service, "MOST", 12)
    r = client.post("/api/v1/maintenance/jobs", json={"title": "One more", "room": "kitchen", "every_days": 7})
    assert r.status_code == 422 and "12 jobs" in r.json()["detail"]
    assert client.get("/api/v1/maintenance").status_code == 200


@pytest.mark.parametrize("day", ["2026-02-31", "2026-13-45", "9999-12-31", "0001-01-01"])
def test_a_day_that_does_not_exist_is_turned_away(client, day):
    assert client.post("/api/v1/tasks", json={"title": "x", "due": day}).status_code == 422
    assert client.post("/api/v1/maintenance/jobs/starter-1/done", json={"on": day}).status_code == 422


def test_a_block_start_that_is_not_a_date_counts_as_not_started(client):
    routine = client.post("/api/v1/gym/routines", json={"routine": {"name": "Push", "active": True, "deload_every": 4, "block_started": "soon", "days": []}})
    assert routine.status_code == 200, routine.text
    assert client.get("/api/v1/gym").status_code == 200
    assert client.get("/api/v1/gym/next-block").status_code == 200


@pytest.mark.parametrize("amount", [77.59, "77.59", "$77.59"])
def test_an_apple_pay_tap_takes_a_number_or_words(client, amount):
    key = client.post("/api/v1/budget/tap-key").json()["key"]
    r = client.post("/api/v1/budget-tap", json={"merchant": "Coles", "amount": amount}, headers={"X-SirisOS-Key": key})
    assert r.status_code == 200 and r.json()["logged"], r.text


def test_an_endless_balance_is_turned_away(client):
    r = client.post("/api/v1/budget/balances", content='{"account": "Everyday", "balance": 1e999}', headers={"Content-Type": "application/json"})
    assert r.status_code == 422


def test_a_figure_that_is_not_a_number_shows_as_empty_not_an_error(client, tmp_path):
    from app.main import app as core
    from app.services.responses import SafeJSONResponse

    assert core.router.default_response_class is SafeJSONResponse
    assert json.loads(SafeJSONResponse({"a": [float("nan"), 1.5], "b": {"c": float("inf")}}).body) == {"a": [None, 1.5], "b": {"c": None}}


def test_saving_twice_in_one_request_keeps_what_was_merged_in(tmp_path):
    path = tmp_path / "doc.json"
    json_store.write(path, {"items": [{"id": "a"}]})
    with json_store.scope():
        doc = json_store.read(path, {})
        path.write_text(json.dumps({"items": [{"id": "a"}, {"id": "b"}]}))
        doc["items"].append({"id": "c"})
        json_store.write(path, doc)
        doc["items"].append({"id": "d"})
        json_store.write(path, doc)
    assert {i["id"] for i in json.loads(path.read_text())["items"]} == {"a", "b", "c", "d"}


def test_a_frozen_app_is_not_waited_for_again_and_again(monkeypatch):
    import asyncio

    import httpx

    from app.hub import frozen

    asked, up = [], [False]

    def handle(request):
        asked.append(request.url.path)
        if not up[0]:
            raise httpx.ReadTimeout("no reply", request=request)
        return httpx.Response(200, json={})

    async def go():
        async with frozen.PatientClient(transport=httpx.MockTransport(handle), base_url="http://ai") as c:
            async def ask(path, method="GET"):
                try:
                    return (await c.request(method, path)).status_code
                except httpx.TimeoutException:
                    return None

            assert [await ask("/slow"), await ask("/slow"), await ask("/other")] == [None, None, None]
            assert len(asked) == 3
            assert await ask("/a") is None and await ask("/b") is None
            assert len(asked) == 3  # not even tried
            assert await ask("/do", "POST") is None and asked[-1] == "/do"  # what you ask for always goes
            up[0] = True
            assert await ask("/a") is None
            monkeypatch.setattr(frozen.time, "monotonic", lambda now=frozen.time.monotonic(): now + 60)
            assert await ask("/a") == 200 and await ask("/b") == 200  # it's back

    asyncio.run(go())
