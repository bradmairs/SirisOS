"""12.64: changes and undo, and speed."""

import json

import pytest
from fastapi.testclient import TestClient

from app import changes, speed
from app.auth import require_user
from app.entrypoint import app
from app.services import json_store


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SIRISOS_BACKUP_DIR", str(tmp_path / "backups"))
    monkeypatch.setenv("SIRISOS_CHANGES", "1")
    (tmp_path / "data").mkdir()
    monkeypatch.setattr(speed, "_days", None)
    app.dependency_overrides[require_user] = lambda: "brad"
    yield TestClient(app, raise_server_exceptions=False)
    changes.settle()
    app.dependency_overrides.clear()


# -- changes ---------------------------------------------------------------------------------------------


def _saves(client, **q):
    return client.get("/api/v1/changes", params=q).json()["saves"]


def test_adding_changing_and_deleting_a_task_all_show_and_undo(client):
    a = client.post("/api/v1/tasks", json={"title": "Pay the rego", "due": None}).json()
    b = client.post("/api/v1/tasks", json={"title": "Mow", "due": None}).json()
    client.patch(f"/api/v1/tasks/sirisos:{a['id']}", json={"title": "Pay the rego today"})
    client.delete(f"/api/v1/tasks/sirisos:{a['id']}")
    saves = _saves(client)
    assert [s["changes"][0]["action"] for s in saves] == ["removed", "changed", "added", "added"]
    assert saves[1]["changes"][0]["detail"] == ["title: Pay the rego → Pay the rego today"] and saves[0]["who"] == "you" and saves[0]["area"] == "Tasks"

    assert client.post(f"/api/v1/changes/{saves[0]['id']}/undo").status_code == 200
    tasks = json_store.read(json_store.data_path("SIRISOS_TASKS_PATH", "tasks.json"), {})["tasks"]
    assert [t["title"] for t in tasks] == ["Pay the rego today", "Mow"]  # back, and in its place
    assert client.post(f"/api/v1/changes/{saves[0]['id']}/undo").status_code == 404  # once is enough
    client.patch(f"/api/v1/tasks/sirisos:{a['id']}", json={"notes": "bring the letter"})
    client.post(f"/api/v1/changes/{saves[1]['id']}/undo")
    t = next(t for t in json_store.read(json_store.data_path("SIRISOS_TASKS_PATH", "tasks.json"), {})["tasks"] if t["id"] == a["id"])
    assert t["title"] == "Pay the rego" and t["notes"] == "bring the letter"  # what changed since is kept
    assert _saves(client)[0]["area"] == "Tasks"  # undoing is a change too
    assert b["id"] in json.dumps(tasks)


def test_changes_can_be_found_by_list_person_and_words(client):
    client.post("/api/v1/tasks", json={"title": "Pay 100% of it", "due": None})
    json_store.write(json_store.data_path("SIRISOS_BINS_PATH", "bins.json"), {"bins": [{"id": "r", "name": "Recycling"}]})
    assert [s["area"] for s in _saves(client, area="Bins")] == ["Bins"]
    assert [s["who"] for s in _saves(client, by="SirisOS")] == ["SirisOS"]
    assert [s["area"] for s in _saves(client, by="me")] == ["Tasks"]
    assert len(_saves(client, q="100%")) == 1 and _saves(client, q="100x") == []
    first = client.get("/api/v1/changes", params={"limit": 1}).json()
    assert first["more"] and len(_saves(client, before=first["more"])) == 1


def test_the_journal_is_listed_without_its_words(client):
    path = json_store.data_path("SIRISOS_MIND_PATH", "mind.json")
    json_store.write(path, {"journal": [{"id": "1", "text": "a hard day"}], "habits": [{"id": "h", "name": "Read"}]})
    text = client.get("/api/v1/changes").text
    assert "hard day" not in text and "Read" in text and "Something private" in text
    assert _saves(client, q="hard day") == []


def test_a_batch_undoes_together_and_one_can_go_alone(client):
    path = json_store.data_path("SIRISOS_GIFTS_PATH", "gifts.json")
    json_store.write(path, {"list": [{"id": n, "name": n} for n in "abcde"]})
    json_store.write(path, {"list": [{"id": "c", "name": "c"}]})
    whole = _saves(client)[0]
    assert whole["total"] == 4
    client.post(f"/api/v1/changes/{whole['changes'][0]['id']}/undo")
    assert [i["id"] for i in json_store.read(path, {})["list"]] == ["a", "c"]
    client.post(f"/api/v1/changes/{whole['id']}/undo")
    assert [i["id"] for i in json_store.read(path, {})["list"]] == list("abcde")


def test_keys_are_never_kept(client):
    json_store.write(json_store.data_path("SIRISOS_PASSKEYS_PATH", "passkeys.json"), {"keys": [{"id": "k"}]})
    assert _saves(client) == []


def test_a_restore_keeps_the_changes(client):
    client.post("/api/v1/tasks", json={"title": "One", "due": None})
    made = client.post("/api/v1/backups").json()
    changes.settle()
    client.post("/api/v1/tasks", json={"title": "Two", "due": None})
    client.post(f"/api/v1/backups/{made['name']}/restore", json={"confirm": "restore"})
    assert len(_saves(client)) == 2


# -- speed -----------------------------------------------------------------------------------------------


def test_requests_screens_and_errors_are_counted(client):
    client.get("/api/v1/tasks/nothing-here-get")
    client.post("/api/v1/tasks", json={"title": "x"})
    client.delete("/api/v1/tasks/some-private-name")
    client.post("/api/v1/speed/report", json={"screens": [{"screen": "/budget", "ms": 1800}, {"screen": "/budget", "ms": 2200}],
                                              "errors": [{"screen": "/gym", "what": "TypeError: x is undefined"}, {"screen": "/gym", "what": "TypeError: x is undefined"}]})
    body = client.get("/api/v1/speed").json()
    assert body["screens"][0]["name"] == "/budget" and body["screens"][0]["average_ms"] == 2000 and body["screens"][0]["slow_ms"] == 2200
    assert body["errors"][0]["n"] == 2 and body["errors"][0]["on"] == "screen" and body["requests"] >= 3
    speed.flush()
    kept = json_store.data_path("SIRISOS_SPEED_PATH", "speed.json").read_text()
    assert "DELETE /api/v1/tasks/{task_id}" in kept and "some-private-name" not in kept
    assert client.post("/api/v1/speed/report", json={"screens": [{"screen": "/projects/Some Name?x=1", "ms": 5}]}).status_code == 422


def test_a_crash_is_an_error_on_the_page(client, monkeypatch):
    from app.tasks import store

    monkeypatch.setattr(store, "load", lambda: 1 / 0)
    assert client.post("/api/v1/tasks", json={"title": "x"}).status_code == 500
    e = client.get("/api/v1/speed").json()["errors"][0]
    assert e["what"] == "ZeroDivisionError" and e["where"] == "POST /api/v1/tasks"
