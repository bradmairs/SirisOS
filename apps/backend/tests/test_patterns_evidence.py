"""12.10: a pattern comes with its evidence, and noise isn't called a pattern."""

import random
from datetime import date, timedelta

from app.assist import patterns


def _days(n=120):
    start = date(2026, 6, 1)
    return [(start + timedelta(days=i)).isoformat() for i in range(n)]


def test_a_real_difference_comes_with_its_evidence() -> None:
    days = _days()
    rng = random.Random(1)
    walked = {d: 1.0 if i % 3 == 0 else 0.0 for i, d in enumerate(days)}
    sleep = {}
    for i, d in enumerate(days):
        before = days[i - 1] if i else None
        sleep[d] = 7.0 + (0.6 if before and walked[before] else 0) + rng.uniform(-0.3, 0.3)
    found = {p["id"]: p for p in patterns.find({"walked": walked, "sleep_hours": sleep}, days)}
    p = found["walk-sleep"]
    assert p["chance"] < 0.01 and p["hi"] > p["lo"] and p["n"][0] >= 30 and all(h > 0 for h in p["halves"])
    assert p["text"].startswith("After a walk of an hour or more, you slept 7.") and p["unit"] == "h"


def test_noise_is_not_a_pattern() -> None:
    days = _days()
    rng = random.Random(7)
    found = []
    for seed in range(20):  # twenty unrelated pairs of numbers: none should come out as a pattern
        r = random.Random(seed)
        walked = {d: float(r.random() < 0.3) for d in days}
        sleep = {d: 7 + rng.gauss(0, 0.5) for d in days}
        found += patterns.find({"walked": walked, "sleep_hours": sleep}, days)
    assert len(found) <= 1
