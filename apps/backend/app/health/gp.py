"""A one-page report for the GP (12.66): sleep, heart rate, weight and symptoms for the dates you pick, as a PDF.

Each figure is the period's average and range, beside the average of the same length of time just before it, with a small
chart of the main ones by week. Symptoms and medicines are the ones logged with SirisAI; you choose which go in, and
anything you want to say or ask goes at the top. It's made when asked for and not kept. Guidance for a conversation,
not a diagnosis: it says so at the foot.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from app.health import period
from app.hub import sirisai_api
from app.hub.service import Hub
from app.services.pdf_sheet import MARGIN, PAGE_W, Sheet, wrap

# (metric, label, unit, decimals)
ROWS: list[tuple[str, str, str, int]] = [
    ("sleep_hours", "Sleep a night", "h", 1),
    ("resting_heart_rate", "Resting heart rate", "bpm", 0),
    ("heart_rate_variability", "Heart rate variability (SDNN)", "ms", 0),
    ("walking_heart_rate", "Walking heart rate", "bpm", 0),
    ("respiratory_rate", "Breaths a minute, asleep", "", 1),
    ("blood_oxygen", "Blood oxygen", "%", 0),
    ("blood_pressure_systolic", "Blood pressure, systolic", "mmHg", 0),
    ("blood_pressure_diastolic", "Blood pressure, diastolic", "mmHg", 0),
    ("weight_kg", "Weight", "kg", 1),
    ("steps", "Steps a day", "", 0),
    ("exercise_minutes", "Exercise a day", "min", 0),
    ("alcohol_drinks", "Drinks a day", "", 1),
]
CHARTS = ("sleep_hours", "resting_heart_rate", "weight_kg")
KINDS = {"symptom": "Symptom", "medication": "Medicine", "supplement": "Supplement", "feeling": "How I felt"}
TICKED = ("symptom", "medication")
NOTES_BACK = 365  # as far as SirisAI lists notes


def _drinks(data: dict[str, dict[str, float]]) -> dict[str, dict[str, float]]:
    """NEXT_VERSION: each day's drinks by SirisAI's rule for readiness: the Alcohol tag turned off is none, whatever was
    logged, and on with no number counts as two."""
    out = {}
    for day, m in data.items():
        if (tag := m.get("tag_alcohol")) is not None:
            m = {**m, "alcohol_drinks": 0.0 if not tag else m.get("alcohol_drinks") or 2.0}
        out[day] = m
    return out


def _weekly(points: list[tuple[str, float]], start: date, end: date) -> list[tuple[int, float]]:
    """Averages by week (by day under 5 weeks): (days from the start, value)."""
    step = 7 if (end - start).days >= 35 else 1
    groups: dict[int, list[float]] = {}
    for d, v in points:
        groups.setdefault((date.fromisoformat(d) - start).days // step, []).append(v)
    return [(g * step, sum(v) / len(v)) for g, v in sorted(groups.items())]


async def build(hub: Hub, start: date, end: date, today: date) -> dict[str, Any] | None:
    length = (end - start).days + 1
    before = start - timedelta(days=length)
    got = await period.days(hub, before.isoformat(), end.isoformat())
    if got is None:
        return None
    data, workouts = _drinks(got[0]), got[1]
    a, b = start.isoformat(), end.isoformat()
    rows = []
    for key, label, unit, places in ROWS:
        points = period.values(data, key, a, b)
        if not points or (key == "alcohol_drinks" and not any(v for _, v in points)):
            continue
        vals = [v for _, v in points]
        prior = [v for _, v in period.values(data, key, before.isoformat(), (start - timedelta(days=1)).isoformat())]
        rows.append({"key": key, "label": label, "unit": unit, "places": places, "average": sum(vals) / len(vals), "low": min(vals), "high": max(vals),
                     "days": len(vals), "before": sum(prior) / len(prior) if len(prior) >= max(3, length // 10) else None,
                     "points": _weekly(points, start, end) if key in CHARTS else []})
    trained = [w for w in workouts if a <= w["workout_date"] <= b]
    notes: list[dict[str, Any]] = []
    notes_from = a
    if (today - end).days < NOTES_BACK:
        try:
            body = await sirisai_api.get(hub, "/siris/health/notes", params={"days": max(1, min(NOTES_BACK, (today - start).days))}, timeout=20.0)
        except sirisai_api.SirisAIError:
            body = None
        notes = [{"id": n["id"], "day": n["day"], "kind": n["kind"], "text": n["text"], "ticked": n["kind"] in TICKED}
                 for n in (body or {}).get("notes") or [] if n.get("kind") in KINDS and a <= n.get("day", "") <= b]
        notes.sort(key=lambda n: n["day"], reverse=True)
        notes_from = max(a, (today - timedelta(days=NOTES_BACK)).isoformat())
    return {"start": a, "end": b, "days": length, "rows": rows, "workouts": len(trained),
            "workout_minutes": round(sum(float(w.get("minutes") or 0) for w in trained)), "notes": notes, "notes_from": notes_from}


def number(v: float, places: int) -> str:
    return f"{v:,.{places}f}"


def _chart(s: Sheet, x: float, top: float, w: float, h: float, row: dict[str, Any], days: int) -> None:
    pts = row["points"]
    low, high = min(v for _, v in pts), max(v for _, v in pts)
    pad = (high - low) * 0.15 or 1
    low, high = low - pad, high + pad
    unit = f" {row['unit']}" if row["unit"] else ""
    y = s.y
    s.y = top
    s.text(row["label"], 8.5, bold=True, x=x, advance=False)
    s.y = top - 11
    s.text(f"{number(min(v for _, v in pts), row['places'])} to {number(max(v for _, v in pts), row['places'])}{unit}, {'weekly' if days >= 36 else 'daily'}", 7.5, x=x, grey=True, advance=False)
    s.y = y
    base = top - 20 - h
    s.ops.append(b"0.82 0.85 0.88 RG 0.6 w %.2f %.2f m %.2f %.2f l S" % (x, base, x + w, base))
    span = max(1, days - 1)
    line = [(x + d / span * w, base + (v - low) / (high - low) * h) for d, v in pts]
    path = b" ".join(b"%.2f %.2f %s" % (px, py, b"m" if i == 0 else b"l") for i, (px, py) in enumerate(line))
    s.ops.append(b"0.10 0.36 0.62 RG 1.4 w 1 J 1 j " + path + b" S")
    px, py = line[-1]
    s.ops.append(b"0.10 0.36 0.62 rg %.2f %.2f 3.2 3.2 re f" % (px - 1.6, py - 1.6))


def pdf(r: dict[str, Any], picked: set[int] | None = None, about: str = "", name: str = "", today: date | None = None) -> bytes:
    """`picked` note ids (None for the ones ticked to begin with)."""
    fmt = lambda iso: f"{date.fromisoformat(iso):%-d %B %Y}"  # noqa: E731
    s = Sheet()
    s.text("Health summary", 18, bold=True)
    s.text(f"{name + ' · ' if name else ''}{fmt(r['start'])} to {fmt(r['end'])} ({r['days']} days)", 10.5)
    s.text(f"Prepared {fmt((today or date.today()).isoformat())}", 8.5, grey=True)
    if about.strip():
        s.heading("What I'd like to talk about")
        s.space(8)
        lines = wrap(about.strip(), 10, PAGE_W - 2 * MARGIN)
        for line in lines[:8]:
            s.text(line, 10)
        if len(lines) > 8:
            s.text("(cut to fit one page)", 8.5, grey=True)

    s.heading("Measurements")
    s.space(8)
    cols = (MARGIN, 232.0, 318.0, 414.0, 496.0)
    for x, head in zip(cols, ("", "Average", "Range", "Before that", "Days")):
        s.text(head, 8.5, grey=True, x=x, advance=False)
    s.space(14)
    for row in r["rows"]:
        unit = f" {row['unit']}" if row["unit"] else ""
        p = row["places"]
        change = f"{number(row['before'], p)}{unit}" if row["before"] is not None else "-"
        for x, cell, bold in zip(cols, (row["label"], number(row["average"], p) + unit, f"{number(row['low'], p)} - {number(row['high'], p)}", change, str(row["days"])),
                                 (False, True, False, False, False)):
            s.text(cell, 9.5, bold=bold, x=x, advance=False)
        s.space(14)
    if not r["rows"]:
        s.text("No measurements for these dates.", 9.5)
    s.text(f"\"Before that\" is the average of the {r['days']} days before. " + (f"Workouts: {r['workouts']}, {r['workout_minutes']:,} minutes in all." if r["workouts"] else ""), 8.5, grey=True)

    charts = [row for row in r["rows"] if len(row["points"]) >= 3]
    if charts:
        s.space(12)
        gap, h = 18.0, 48.0
        w = (PAGE_W - 2 * MARGIN - gap * (len(CHARTS) - 1)) / len(CHARTS)
        for i, row in enumerate(charts):
            _chart(s, MARGIN + i * (w + gap), s.y, w, h, row, r["days"])
        s.space(h + 40)

    notes = [n for n in r["notes"] if (n["id"] in picked if picked is not None else n["ticked"])]
    s.heading("Symptoms and medicines")
    s.space(8)
    if not notes:
        s.text("None included.", 9.5, grey=True)
    left = len(notes)
    floor = MARGIN + 34  # the foot of the page
    for n in notes:
        lines = wrap(n["text"].strip(), 9.5, PAGE_W - MARGIN - 200)[:3]
        if s.y - len(lines) * 13.8 < floor + (14 if left > 1 else 0):
            break
        s.text(f"{date.fromisoformat(n['day']):%-d %b %Y}", 9.5, x=MARGIN, advance=False)
        s.text(KINDS[n["kind"]], 9.5, x=MARGIN + 72, grey=True, advance=False)
        for line in lines:
            s.text(line, 9.5, x=MARGIN + 144)
        left -= 1
    if left and notes:
        s.text(f"And {left} more, not shown to keep this to one page.", 8.5, grey=True)
    s.footer(["From an Apple Watch and iPhone, and what I logged myself. Not a medical record, and a watch can be wrong:",
              "a starting point for a conversation, not a diagnosis."])
    return s.pdf(f"Health summary {r['start']} to {r['end']}")
