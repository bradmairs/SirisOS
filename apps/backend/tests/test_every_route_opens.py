"""12.67.4: every page's data opens, on a new install with nothing set up and with workouts saved. A 503 is fine
("SirisAI isn't connected"); a crash isn't. New routes are covered by themselves."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api import engineering_standards, sirishydro
from app.entrypoint import app
from app.gym import store
from app.hub import service as hub_service
from tests.test_hub import AUTH

# These never finish: they're streams, kept open for changes.
STREAMS = {"/api/v1/access/stream", "/api/v1/attention/stream", "/api/v1/live"}


def plain_gets() -> list[str]:
    """Every GET that needs nothing in its address."""
    out = []
    for path, ops in app.openapi()["paths"].items():
        op = ops.get("get")
        if op is None or "{" in path or path in STREAMS:
            continue
        if any(p.get("required") and p["in"] == "query" for p in op.get("parameters", [])):
            continue
        out.append(path)
    return sorted(out)


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_GYM_PATH", str(tmp_path / "gym.json"))
    monkeypatch.setattr(hub_service, "_hub", hub_service.Hub({}))  # nothing set up: not a SirisAI an earlier test made

    # A folder that isn't there and can't be made: looking at the standards must not need to make it.
    for module in (engineering_standards, sirishydro):
        monkeypatch.setattr(module, "LIBRARY_ROOT", Path("/proc/no-such-folder/standards"))

    async def offline(self, request):  # no test goes out to the internet
        raise httpx.ConnectError("offline", request=request)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", offline)
    return TestClient(app, raise_server_exceptions=False)


@pytest.mark.parametrize("workouts", [0, 30])
def test_every_route_opens(client, workouts):
    if workouts:
        doc = store.load()
        now = datetime.now(timezone.utc)
        doc.sessions = [store.Session.model_validate(
            {"id": f"s{i}", "title": "Push", "started_at": (at := now - timedelta(days=2 * (workouts - i))).isoformat(),
             "ended_at": (at + timedelta(hours=1)).isoformat(),
             "entries": [{"exercise": "bench-press", "sets": [{"weight": 60 + i, "reps": 8}, {"weight": 60, "reps": None}]},
                         {"exercise": "pull-up", "sets": [{"reps": 6}]},
                         {"exercise": "an-exercise-since-deleted", "sets": [{"weight": 20, "reps": 10}]},
                         {"exercise": "squat", "sets": []}]}) for i in range(workouts)]
        store.save(doc)
    paths = plain_gets()
    assert len(paths) > 200, "the list of routes has gone missing"
    crashed = [f"{p}: {r.status_code}" for p in paths if (r := client.get(p, headers=AUTH)).status_code >= 500 and r.status_code != 503]
    assert not crashed, "\n".join(crashed)
