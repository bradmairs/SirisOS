"""A readiness score SirisAI worked out without last night's sleep says so wherever SirisOS writes the score."""

from __future__ import annotations

from app.brief import service as brief
from app.gym import api as gym
from app.health import service as health
from app.training import service as training

LOW = {"score": 38, "band": "Recover", "advice": "Go easy.", "summary": "HRV down"}
LABEL = {"label": "Without last night's sleep", "text": "No sleep was recorded last night, so readiness is worked out without it.", "waiting": False}


def test_only_that_score_is_labelled() -> None:
    assert health.without_sleep({**LOW, "without_sleep": LABEL}) == ", without last night's sleep"
    assert health.without_sleep(LOW) == health.without_sleep(None) == health.without_sleep({**LOW, "without_sleep": None}) == ""


def test_the_gym_and_training_say_it() -> None:
    assert gym._ready({**LOW, "without_sleep": LABEL}) == {"score": 38, "band": "Recover", "without_sleep": True}
    assert gym._ready(LOW) == {"score": 38, "band": "Recover"} and gym._ready(None) is None
    from datetime import date

    def notes(ready):
        return training.recovery([], date(2026, 12, 29), ready, None, None)["notes"]

    assert notes({**LOW, "without_sleep": LABEL}) == ["Readiness 38, without last night's sleep: HRV down"] and notes(LOW) == ["Readiness 38: HRV down"]


def test_the_briefs_line_says_it(monkeypatch) -> None:
    import asyncio
    from datetime import datetime

    async def today(_hub):
        return {"readiness": {**LOW, "without_sleep": LABEL}}

    monkeypatch.setattr(health, "today", today)
    monkeypatch.setattr(brief, "_gym_today", lambda day, ready: None)
    got = asyncio.run(brief.BriefService()._fresh_readiness(None, datetime(2026, 12, 29, 9), {"readiness": LOW, "headline": ["Readiness 38, recover: Go easy.", "Nothing on."]}))
    assert got["headline"] == ["Readiness 38, recover, without last night's sleep: Go easy.", "Nothing on."]
