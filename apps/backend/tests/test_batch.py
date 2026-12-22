"""NEXT_VERSION: many reads in one request, each as if it had come by itself."""

import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from app import batch, speed
from app.entrypoint import app
from tests.test_hub import AUTH


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_DATA_DIR", str(tmp_path))
    return TestClient(app, raise_server_exceptions=False)


def ask(client, *paths, headers=AUTH):
    r = client.post("/api/v1/batch", json={"paths": list(paths)}, headers=headers)
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/x-ndjson"), r.text
    lines = [json.loads(x) for x in r.text.splitlines()]
    assert sorted(x["i"] for x in lines) == list(range(len(paths)))
    return [(x["status"], x["body"]) for x in sorted(lines, key=lambda x: x["i"])]


def test_each_answer_is_what_it_would_be_by_itself(client):
    paths = ["/api/v1/tasks", "/api/v1/mind/habits", "/api/v1/meals", "/api/v1/nothing-here", "/api/v1/changes?limit=2"]
    alone = [client.get(p, headers=AUTH) for p in paths]
    assert ask(client, *paths) == [(r.status_code, r.json()) for r in alone]


def test_it_needs_a_sign_in(client):
    assert client.post("/api/v1/batch", json={"paths": ["/api/v1/tasks"]}).status_code == 401
    assert client.post("/api/v1/batch", json={"paths": ["/api/v1/tasks"]}, headers={"Authorization": "Bearer nope"}).status_code == 401


def test_only_reads_of_the_api_that_answer_in_json(client):
    got = ask(client, "/etc/passwd", "https://example.com/api/x", "/api/v1/batch", "/api/v1/%62atch", "/docs", "/api/v1/live")
    assert [s for s, _ in got] == [0] * 6  # the browser asks for these itself, or not at all
    assert client.post("/api/v1/batch", json={"paths": []}, headers=AUTH).status_code == 422
    assert client.post("/api/v1/batch", json={"paths": ["/api/v1/tasks"] * 121}, headers=AUTH).status_code == 422


def test_one_that_crashes_is_only_its_own(client, monkeypatch):
    from app.tasks import store

    monkeypatch.setattr(store, "load", lambda: 1 / 0)
    broken, fine = ask(client, "/api/v1/tasks", "/api/v1/mind/habits")
    assert broken[0] == 500 and fine[0] == 200


def test_a_quick_one_doesnt_wait_for_a_slow_one(monkeypatch):
    """Lines come as they're ready, not in the order asked."""
    async def ask_one(request, path):
        await asyncio.sleep(0.2 if path == "/api/slow" else 0)
        return 200, b'{"a":\n "x\\ny"}'

    monkeypatch.setattr(batch, "_ask", ask_one)

    async def go():
        response = await batch.batch(batch.Batch(paths=["/api/slow", "/api/quick"]), None)  # type: ignore[arg-type]
        return [json.loads(line) async for line in response.body_iterator]

    got = asyncio.run(go())
    assert [x["i"] for x in got] == [1, 0] and got[0]["body"] == {"a": "x\ny"}


def test_the_speed_page_times_each_read_and_not_the_list(client, monkeypatch):
    seen = []
    monkeypatch.setattr(speed, "timed", lambda kind, name, ms, failed=False: seen.append(name))
    ask(client, "/api/v1/tasks", "/api/v1/mind/habits")
    assert sorted(seen) == ["GET /api/v1/mind/habits", "GET /api/v1/tasks"]
