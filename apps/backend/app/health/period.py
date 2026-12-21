"""Health figures for any dates (12.66), from SirisAI's export: the year in review and the report for the GP both look
back further than the 400 days the hub's day list goes."""

from __future__ import annotations

import csv
import io

from app.hub import sirisai_api
from app.hub.service import Hub

# SirisAI's names, and older ones still in some histories.
ALSO = {"weight_kg": ("body_mass", "weight"), "heart_rate_variability": ("hrv",)}


async def days(hub: Hub, start: str, end: str) -> tuple[dict[str, dict[str, float]], list[dict[str, str]]] | None:
    """({day: {metric: value}}, workouts), or None when SirisAI can't be reached."""
    try:
        r = await sirisai_api.raw(hub, "GET", "/siris/health/export.csv", params={"start": start, "end": end}, timeout=30.0)
    except sirisai_api.SirisAIError:
        return None
    return parse(r.text) if r.status_code == 200 else None


def parse(text: str) -> tuple[dict[str, dict[str, float]], list[dict[str, str]]]:
    out: dict[str, dict[str, float]] = {}
    workouts: list[dict[str, str]] = []
    head: list[str] | None = None
    for row in csv.reader(io.StringIO(text)):
        if not row:
            continue
        if row[0] == "workout_date":
            head = row
        elif head:
            workouts.append(dict(zip(head, row)))
        elif len(row) == 3 and row[0] != "date":
            try:
                out.setdefault(row[0], {})[row[1]] = float(row[2])
            except ValueError:
                continue
    for m in out.values():
        for name, others in ALSO.items():
            if name not in m:
                value = next((m[o] for o in others if o in m), None)
                if value is not None:
                    m[name] = value
    return out, workouts


def values(data: dict[str, dict[str, float]], key: str, start: str, end: str) -> list[tuple[str, float]]:
    return [(d, m[key]) for d, m in sorted(data.items()) if start <= d <= end and key in m]


def average(data: dict[str, dict[str, float]], key: str, start: str, end: str) -> float | None:
    got = [v for _, v in values(data, key, start, end)]
    return sum(got) / len(got) if got else None


