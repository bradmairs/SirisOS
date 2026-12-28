"""Home's energy story (12.14): the week's power in a few lines, once a week.

From what the power sampler already keeps each day (power/service.py: the day's kWh, each device's kWh and its
overnight minimum):

- the week's kWh against the week before, and its cost (SIRISOS_POWER_TARIFF, else SirisAI's electricity price);
- what that covers: the whole house, or only the devices that measure their power (NEXT_VERSION);
- the devices that used the most;
- one suggestion: the device that drew the most overnight on most nights ("the heater ran overnight: about
  1.2 kW, 8 kWh a night"), else the biggest riser on last week, else nothing.

Nothing at all when next to nothing was measured, and no comparison between weeks that measured different things: an idle
plug's "0 kWh, 367% more than last week" was true and told you nothing (NEXT_VERSION).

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


MIN_DAYS = 4
MORE_KWH = 2.0  # and at least this much more, or a percentage is only a big share of very little


def _week(days: dict[str, Any], isos: list[str]) -> dict[str, Any] | None:
    """The measured days of a week, made up to seven. None without enough of them."""
    from app.power import service as power

    got = [days[d] for d in isos if (days.get(d) or {}).get("kwh") is not None]
    if len(got) < MIN_DAYS:
        return None
    use: dict[str, float] = {}
    seen: dict[str, int] = {}
    night: dict[str, list[float]] = {}
    for day in got:
        names = day.get("names") or {}
        today: dict[str, float] = {}
        for eid, k in (day.get("devices") or {}).items():
            name = names.get(eid, eid)
            today[name] = today.get(name, 0.0) + float(k)
        for name, k in today.items():
            use[name], seen[name] = use.get(name, 0.0) + k, seen.get(name, 0) + 1
        for eid, w in (day.get("night_devices") or {}).items():
            night.setdefault(names.get(eid, eid), []).append(float(w))
    scale = 7 / len(got)
    whole = {power.whole_house(d) for d in got}
    return {"kwh": sum(float(d["kwh"]) for d in got) * scale, "use": {n: k * scale for n, k in use.items()}, "night": night, "days": len(got),
            # None: some days were the whole house and some weren't, so the total isn't of anything.
            "whole": whole.pop() if len(whole) == 1 else None, "usual": {n for n, c in seen.items() if c >= MIN_DAYS}}


def story(today: date | None = None, doc: dict[str, Any] | None = None, tariff: float | None = None) -> dict[str, Any] | None:
    """The last 7 full days against the 7 before; None without power data for the week, or with next to none in it."""
    from app.power import service as power

    today = today or date.today()
    doc = doc or power.load()
    tariff = power.tariff(doc) if tariff is None else tariff
    days = doc.get("days") or {}
    isos = _days(today - timedelta(days=7), 7)
    week, before = _week(days, isos), _week(days, _days(today - timedelta(days=14), 7))
    if week is None or week["whole"] is None or week["kwh"] < power.WORTH_KWH:
        return None
    kwh, use = week["kwh"], week["use"]
    # Like with like: the whole house both weeks, or the same devices.
    alike = before is not None and before["kwh"] >= power.WORTH_KWH and before["whole"] == week["whole"] and (week["whole"] or before["usual"] == week["usual"])
    last = before["kwh"] if before and alike else None

    def was(name: str) -> float | None:
        return before["use"].get(name) if before and name in before["usual"] else None

    top = [{"name": n, "kwh": round(k, 1), "share": round(k / kwh * 100), "last_kwh": round(w, 1) if (w := was(n)) is not None else None,
            "cost": round(k * tariff, 2) if tariff else None}
           for n, k in sorted(use.items(), key=lambda x: -x[1])[:5] if k > 0.05]
    tip = None
    nightly = [(n, sorted(ws)[len(ws) // 2]) for n, ws in week["night"].items() if len(ws) >= MIN_DAYS]
    nightly = [(n, w) for n, w in nightly if w >= NIGHT_WATTS]
    if nightly:
        name, watts = max(nightly, key=lambda x: x[1])
        a_night = watts * NIGHT_HOURS / 1000
        tip = (f"{name} draws about {watts:,.0f} W overnight: {a_night:.1f} kWh a night"
               + (f", about ${a_night * 365 * tariff:,.0f} a year" if tariff else "") + ". Is it meant to?")
    else:
        risers = [(n, k - w) for n, k in use.items() if (w := was(n)) is not None]
        if risers:
            name, more = max(risers, key=lambda x: x[1])
            if more >= 3:
                tip = f"{name} used {more:.0f} kWh more than the week before."
    return {"from": isos[0], "to": isos[-1], "kwh": round(kwh, 1), "last_kwh": round(last, 1) if last is not None else None,
            "change_pct": round((kwh - last) / last * 100) if last else None, "cost": round(kwh * tariff, 2) if tariff else None,
            "last_cost": round(last * tariff, 2) if tariff and last is not None else None,
            "top": top, "tip": tip, "estimated": week["days"] < 7, "whole_house": week["whole"], "devices": len(use)}


def measured(s: dict[str, Any]) -> str:
    """What the figure is of, when it isn't the whole house."""
    if s.get("whole_house", True):
        return ""
    n = s.get("devices") or 0
    return f" That covers the {n} devices that measure their power, not the whole house." if n != 1 else " That covers the one device that measures its power, not the whole house."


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
    more = s["kwh"] - s["last_kwh"] if s.get("last_kwh") is not None else 0.0
    return (s.get("change_pct") is not None and s["change_pct"] >= UNUSUAL_PCT and more >= MORE_KWH) or bool(s.get("tip"))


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

    return [message(f"energy-story:{key}", "home", "Your week's power", headline(s) + measured(s) + (f" {s['tip']}" if s.get("tip") else ""), "/?view=energy")]
