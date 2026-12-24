"""Fix it on SirisOS's own inbox cards (app/attention/fixes.py, 12.13)."""

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.hub import service as hub_service
from app.main import app
from tests.test_hub import AUTH, reset_hub


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture
def world(monkeypatch, tmp_path):
    state = {"fixes": [], "fixed": True}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.url.host == "archive":
            if state.get("back"):
                return httpx.Response(200, json={"status": "ok"})
            raise httpx.ConnectError("refused", request=request)
        if path == "/siris/hub/v1/fix":
            state["fixes"].append(json.loads(request.content))
            if state["fixed"]:
                state["back"] = state.get("comes_back", True)
                return httpx.Response(200, json={"fixed": True, "message": "Ollama wasn't answering. Restarted ollama, and it answers again.",
                                                 "steps": ["restarted ollama"], "ask": None})
            return httpx.Response(200, json={"fixed": False, "message": "Tried: restarted ollama. It still isn't answering.",
                                             "steps": ["restarted ollama"], "ask": "Something needs fixing: ..."})
        if path == "/siris/hub/v1/attention":
            return httpx.Response(200, json={"items": [], "counts": {"open": 0, "urgent": 0}})
        return httpx.Response(404, json={"detail": "not found"})

    monkeypatch.setattr(hub_service, "transport", httpx.MockTransport(handler))
    monkeypatch.setenv("SIRISOS_ATTENTION_STATE_PATH", str(tmp_path / "attention.json"))
    monkeypatch.setenv("SIRISOS_DATA_DIR", str(tmp_path))
    reset_hub({"SIRISAI_URL": "http://sirisai:8000", "SIRISAI_API_KEY": "ai-key", "SIRISAI_USER": "brad",
               "ARCHIVE_URL": "http://archive:8091", "ARCHIVE_API_KEY": "ea_key"})
    monkeypatch.setattr("app.attention.fixes.RECHECK_AFTER_S", (0.0, 0.0))
    yield state
    reset_hub({})


def _archive(client: TestClient) -> dict:
    items = client.get("/api/v1/attention", headers=AUTH).json()["items"]
    return next(i for i in items if i["id"].startswith("os:app:archive:"))


def test_an_app_thats_down_offers_fix_it_and_sirisai_fixes_it(client, world):
    item = _archive(client)
    assert item["title"] == "Engineering Archive is down" and [a["id"] for a in item["actions"]] == ["fix"]
    assert "SirisAI checks" in item["actions"][0]["confirm"]
    out = client.post(f"/api/v1/attention/{item['id']}/act", json={"action": "fix"}, headers=AUTH).json()
    assert out["result"]["fixed"] is True and "answers again" in out["result"]["message"]
    assert world["fixes"][0]["title"] == item["title"] and world["fixes"][0]["app"] == item["app"]
    ids = [i["id"] for i in client.get("/api/v1/attention", headers=AUTH).json()["items"]]
    assert item["id"] not in ids   # put away until it breaks again


def test_sirisai_saying_its_fixed_is_checked_with_the_app_itself(client, world):
    """NEXT_VERSION: "Did that work?" The card only goes when the app answers."""
    world["comes_back"] = False
    item = _archive(client)
    out = client.post(f"/api/v1/attention/{item['id']}/act", json={"action": "fix"}, headers=AUTH).json()
    assert out["result"]["fixed"] is False and "still isn't working" in out["result"]["message"] and out["result"]["ask"]
    assert item["id"] in [i["id"] for i in client.get("/api/v1/attention", headers=AUTH).json()["items"]]


def test_a_fix_that_doesnt_work_keeps_the_card_with_a_question_for_sirisai(client, world):
    world["fixed"] = False
    item = _archive(client)
    out = client.post(f"/api/v1/attention/{item['id']}/act", json={"action": "fix"}, headers=AUTH).json()
    assert out["result"]["fixed"] is False and out["result"]["ask"] and "still isn't answering" in out["result"]["message"]
    assert item["id"] in [i["id"] for i in client.get("/api/v1/attention", headers=AUTH).json()["items"]]


def test_a_failed_backup_is_backed_up_from_the_card(client, world, monkeypatch, tmp_path):
    from app.attention import fixes
    from app.backup import service as backup

    monkeypatch.setenv("SIRISOS_BACKUP_DIR", str(tmp_path / "backups"))
    item = {"key": "backup:error:2026-12-04", "title": "SirisOS's backup failed", "body": "OSError: disk full"}
    assert [a["label"] for a in fixes.offer(item)] == ["Back up now"]
    out = fixes._backup(item["key"])  # noqa: SLF001
    assert out["fixed"] and out["message"].startswith("Backed up: sirisos-") and backup.backups()
    assert [a["id"] for a in fixes.offer({"key": "machine:disk:Root:alert:2026-12-04"})] == ["ask"]
    assert fixes.offer({"key": "push:failing:abc:2026-12-04"}) == []


def test_only_offered_fixes_run(client, world):
    item = _archive(client)
    assert client.post("/api/v1/attention/os:push:failing:x/act", json={"action": "fix"}, headers=AUTH).status_code == 404
    assert client.post(f"/api/v1/attention/{item['id']}/act", json={"action": "lockdown"}, headers=AUTH).status_code == 422
