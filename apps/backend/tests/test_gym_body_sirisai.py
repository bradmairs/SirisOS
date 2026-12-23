"""NEXT_VERSION: SirisAI is sent every measurement and body goal, as soon as one changes."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.entrypoint import app
from app.gym import api as gym_api
from tests.test_hub import AUTH


@pytest.fixture
def sent(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_GYM_PATH", str(tmp_path / "gym.json"))
    got: list[dict] = []

    async def post(hub, path, json=None, **kw):
        if path == "/siris/health/gym":
            got.append(json["body"])

    monkeypatch.setattr(gym_api.sirisai_api, "post", post)
    return got


def test_a_measurement_or_goal_goes_to_sirisai_when_it_changes(sent):
    with TestClient(app) as client:
        client.post("/api/v1/gym/measurements", headers=AUTH, json={"id": "a", "date": "2026-12-20", "waist": 84, "left_arm": 37.5})
        assert sent[-1] == {"parts": {"waist": [{"date": "2026-12-20", "value": 84}], "left_arm": [{"date": "2026-12-20", "value": 37.5}]}, "goals": {}}
        client.post("/api/v1/gym/setstra/sync", headers=AUTH, json={
            "measurements": [{"id": "b", "date": "2026-12-01", "waist": 86}], "body_goals": {"waist": {"target": 80, "set": "2026-12-01"}}})
        client.get("/api/v1/gym/body", headers=AUTH)
        assert [p["value"] for p in sent[-1]["parts"]["waist"]] == [86, 84]  # oldest first
        assert sent[-1]["goals"]["waist"]["target"] == 80
        n = len(sent)
        client.post("/api/v1/gym/setstra/sync", headers=AUTH, json={"exercise_notes": {}})
        client.get("/api/v1/gym/body", headers=AUTH)
        assert len(sent) == n  # nothing about the body, nothing sent
        client.delete("/api/v1/gym/measurements/a", headers=AUTH)
        assert "left_arm" not in sent[-1]["parts"]
