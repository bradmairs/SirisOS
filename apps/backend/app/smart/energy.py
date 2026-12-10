"""Home's energy story (12.14): the week's power in a few lines, once a week.

From what the power sampler already keeps each day (power/service.py: the day's kWh, each device's kWh and its
overnight minimum):

- the week's kWh against the week before, and its cost at SIRISOS_POWER_TARIFF ($ per kWh);
- the devices that used the most;
- one suggestion: the device that drew the most overnight on most nights ("the heater ran overnight: about
  1.2 kW, 8 kWh a night"), else the biggest riser on last week, else nothing.

A Home card from Sunday evening to Tuesday, and a notification on Sunday at 6pm.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from app.services import json_store

PUSH_DAY, PUSH_HOUR = 6, 18          # Sunday 6pm
NIGHT_WATTS = 60.0                   # a device drawing this much overnight is worth a word
NIGHT_HOURS = 7                      # the night the overnight floor stands for (11pm to 6am)


def _days(start: date, n: int) -> list[str]:
    return [(start + timedelta(days=i)).isoformat() for i in range(n)]


def story(today: date | None = None, doc: dict[str, Any] | None = None, tariff: float | None = None) -> dict[str, Any] | None:
    """The last 7 full days against the 7 before; None without power data for the week."""
    from app.power import service as power

    today = today or date.today()
    doc = doc or power.load()
    tariff = power.tariff() if tariff is None else tariff
    days = doc.get("days") or {}
    week = _days(today - timedelta(days=7), 7)
    before = _days(today - timedelta(days=14), 7)
    measured = [d for d in week if (days.get(d) or {}).get("kwh") is not None]
    if len(measured) < 4:
        return None
    kwh = sum(float(days[d]["kwh"]) for d in measured) * 7 / len(measured)
    prior = [d for d in before if (days.get(d) or {}).get("kwh") is not None]
    last = sum(float(days[d]["kwh"]) for d in prior) * 7 / len(prior) if len(prior) >= 4 else None
    names: dict[str, str] = {}
    use: dict[str, float] = {}
    use_before: dict[str, float] = {}
    night: dict[str, list[float]] = {}
    for d in week:
        day = days.get(d) or {}
        names.update(day.get("names") or {})
        for eid, k in (day.get("devices") or {}).items():
            use[eid] = use.get(eid, 0.0) + float(k)
        for eid, w in (day.get("night_devices") or {}).items():
            night.setdefault(eid, []).append(float(w))
    for d in before:
        for eid, k in ((days.get(d) or {}).get("devices") or {}).items():
            use_before[eid] = use_before.get(eid, 0.0) + float(k)
    top = [{"name": names.get(e, e), "kwh": round(k, 1), "share": round(k / kwh * 100) if kwh else None}
           for e, k in sorted(use.items(), key=lambda x: -x[1])[:5] if k > 0.05]
    tip = None
    nightly = [(e, sorted(ws)[len(ws) // 2]) for e, ws in night.items() if len(ws) >= 4]
    nightly = [(e, w) for e, w in nightly if w >= NIGHT_WATTS]
    if nightly:
        eid, watts = max(nightly, key=lambda x: x[1])
        a_night = watts * NIGHT_HOURS / 1000
        tip = (f"{names.get(eid, eid)} draws about {watts:,.0f} W overnight: {a_night:.1f} kWh a night"
               + (f", about ${a_night * 365 * tariff:,.0f} a year" if tariff else "") + ". Is it meant to?")
    else:
        risers = [(e, k - use_before.get(e, 0.0)) for e, k in use.items() if use_before.get(e) is not None]
        if risers:
            eid, more = max(risers, key=lambda x: x[1])
            if more >= 3:
                tip = f"{names.get(eid, eid)} used {more:.0f} kWh more than the week before."
    change = round((kwh - last) / last * 100) if last else None
    return {"from": week[0], "to": week[-1], "kwh": round(kwh, 1), "last_kwh": round(last, 1) if last is not None else None,
            "change_pct": change, "cost": round(kwh * tariff, 2) if tariff else None,
            "last_cost": round(last * tariff, 2) if tariff and last is not None else None,
            "top": top, "tip": tip, "estimated": len(measured) < 7}


def headline(s: dict[str, Any]) -> str:
    cost = f" (${s['cost']:,.2f})" if s.get("cost") is not None else ""
    if s.get("change_pct") is None:
        return f"{s['kwh']:g} kWh this week{cost}."
    way = "more" if s["change_pct"] > 0 else "less"
    return f"{s['kwh']:g} kWh this week{cost}, {abs(s['change_pct'])}% {way} than last week." if s["change_pct"] else f"{s['kwh']:g} kWh this week{cost}, the same as last week."


UNUSUAL_PCT = 15  # 12.28: Home and the push show the week's power only when it's this much above the week before


def unusual(s: dict[str, Any] | None) -> bool:
    """12.28: something worth a look: well up on last week, or a device drawing power overnight or using much more."""
    if not s:
        return False
    return (s.get("change_pct") is not None and s["change_pct"] >= UNUSUAL_PCT) or bool(s.get("tip"))


def show(local: datetime) -> bool:
    """Sunday from 6pm to the end of Tuesday (Home also needs the week to be unusual, 12.28)."""
    wd = local.weekday()
    return (wd == PUSH_DAY and local.hour >= PUSH_HOUR) or wd in (0, 1)


def _push_path():
    return json_store.data_path("SIRISOS_ENERGY_STORY_PATH", "energy-story.json")


async def push_messages(hub: Any, local: datetime) -> list[dict[str, Any]]:
    if local.weekday() != PUSH_DAY or local.hour < PUSH_HOUR:
        return []
    key = local.date().isoformat()
    sent = json_store.read(_push_path(), {}) or {}
    if sent.get("last") == key:
        return []
    s = story(local.date())
    json_store.write(_push_path(), {"last": key})
    if not unusual(s):  # 12.28: an ordinary week isn't worth a notification
        return []
    from app.push.notifier import message

    return [message(f"energy-story:{key}", "home", "Your week's power", headline(s) + (f" {s['tip']}" if s.get("tip") else ""), "/?view=energy")]
