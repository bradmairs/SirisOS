"""Check it live (12.14): everything that's only been tried with stand-ins, tried on the real server and phone.

Status has a **Check it live** card. **Run the checks** runs, on the server, everything `make verify` checks (the
apps, SirisAI and its hub, the service key, notifications, security, the brief, SirisGym, the Apple Health import)
plus the newer pieces, each against what's really there:

- Home watch (how many sensors SirisAI hands over, and how many SirisOS has learned), where you are (the zone Home
  Assistant reports), Fix it (SirisAI 4.37 or later), done-for-you and on-this-day (4.38), the power sampler (today's
  kWh), Mealie, the background jobs (none failing) and the brief's news feeds.

Each says ✓, worth a look or broken, with what it found. The phone-only things (offline, the Watch Shortcut's
return link, swiping between exercises, a test notification arriving, Fix it on a real card) are a list to tick off
with **Works** or **Doesn't**, and a note. The last run and the ticks are kept in livecheck.json.
"""

from __future__ import annotations

import asyncio
from dataclasses import asdict
from datetime import datetime, timezone
from typing import Any

from app.hub import sirisai_api
from app.services import json_store
from app.verify import Result, _guard

PHONE: list[dict[str, str]] = [
    {"id": "offline", "title": "Offline", "how": "Menu → More → Offline → Get ready for offline. Then turn on flight mode and open Tasks and Home: they should show what they had."},
    {"id": "offline-sync", "title": "Changes sync when back", "how": "In flight mode, tick a task. Turn flight mode off: the sync bar should say it synced."},
    {"id": "push", "title": "A notification arrives", "how": "Inbox → Notifications → Send a test. It should arrive within a few seconds, with the app closed."},
    {"id": "return-link", "title": "Back from the Watch Shortcut", "how": "Start a workout from the Watch Shortcut: you should land back in SirisOS (SETSTRA → Settings → Return link → Try it)."},
    {"id": "one-at-a-time", "title": "One exercise at a time", "how": "In a workout, switch to One at a time and swipe between exercises."},
    {"id": "faint", "title": "Last time's numbers, faintly", "how": "Start a workout: the weight and reps boxes show last session's numbers faintly; tick a set without typing."},
    {"id": "fix-it", "title": "Fix it on a real card", "how": "Next time Needs You shows a problem card, tap Fix it and see what it says."},
    {"id": "home-watch", "title": "Home watch alert", "how": "Leave a door with a sensor open for longer than usual: a card should say so, and That's normal should dismiss it."},
    {"id": "where", "title": "Home by where you are", "how": "Open Home at the gym or at work: the matching card should lead."},
]


def _path():
    return json_store.data_path("SIRISOS_LIVECHECK_PATH", "livecheck.json")


def load() -> dict[str, Any]:
    doc = json_store.read(_path(), {}) or {}
    doc.setdefault("results", [])
    doc.setdefault("ran", None)
    doc.setdefault("manual", {})
    return doc


def view() -> dict[str, Any]:
    doc = load()
    phone = [{**p, **(doc["manual"].get(p["id"]) or {})} for p in PHONE]
    counts = {s: sum(1 for r in doc["results"] if r["state"] == s) for s in ("ok", "warn", "fail", "skip")}
    return {"ran": doc["ran"], "results": doc["results"], "counts": counts, "phone": phone,
            "phone_done": sum(1 for p in phone if p.get("ok") is not None)}


def tick(check_id: str, ok: bool, note: str = "") -> dict[str, Any]:
    if check_id not in {p["id"] for p in PHONE}:
        raise KeyError(check_id)
    doc = load()
    doc["manual"][check_id] = {"ok": ok, "note": note.strip()[:300], "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    json_store.write(_path(), doc)
    return view()


# -- the newer pieces -------------------------------------------------------------------------------------------------

async def _sirisai_version(hub: Any) -> str | None:
    try:
        body = await sirisai_api.get(hub, "/siris/status", timeout=10.0) or {}
    except sirisai_api.SirisAIError:
        return None
    return str(body.get("version") or "") or None


def _at_least(version: str | None, want: tuple[int, int]) -> bool:
    try:
        parts = tuple(int(x) for x in (version or "").split(".")[:2])
    except ValueError:
        return False
    return parts >= want


async def newer(hub: Any) -> list[Result]:
    out: list[Result] = []
    version = await _sirisai_version(hub)
    if version is None:
        return [Result("SirisAI version", "fail", "couldn't read SirisAI's status")]
    out.append(Result("SirisAI version", "ok" if _at_least(version, (4, 38)) else "warn", version + ("" if _at_least(version, (4, 38)) else ": update for Fix it learning, done for you and on this day")))
    try:
        hw = await sirisai_api.get(hub, "/siris/hub/v1/home/watch", timeout=15.0) or {}
        from app.smart import homewatch

        learned = homewatch.overview()
        n = len(hw.get("sensors") or [])
        out.append(Result("Home watch", "ok" if n else "warn",
                          f"{n} sensors from Home Assistant; learned {learned['learned']['power']} power, {learned['learned']['cold']} fridge/freezer, {learned['learned']['doors']} doors"
                          if n else "Home Assistant gave no power, fridge, door or leak sensors (is it connected in SirisAI?)"))
    except sirisai_api.SirisAIError as exc:
        out.append(Result("Home watch", "fail", str(exc)))
    try:
        from app.smart import where, whereabouts

        wh = await whereabouts.read(hub) or {}

        out.append(Result("Where you are", "ok" if wh.get("zone") else "warn",
                          f"zone {wh.get('zone')!r} ({where.place(wh) or 'not a gym, work or driving place'}), driving {wh.get('driving')}" if wh.get("zone")
                          else whereabouts.problem(wh or None) or "no zone"))
    except sirisai_api.SirisAIError as exc:
        out.append(Result("Where you are", "fail", str(exc)))
    out.append(Result("Fix it", "ok" if _at_least(version, (4, 37)) else "fail", "SirisAI can fix cards" if _at_least(version, (4, 37)) else "needs SirisAI 4.37"))
    for name, path in (("Done for you", "/siris/hub/v1/done-for-you"), ("On this day", "/siris/hub/v1/on-this-day")):
        try:
            body = await sirisai_api.get(hub, path, timeout=20.0)
            detail = f"{len((body or {}).get('items') or (body or {}).get('notes') or [])} found" if body is not None else "not in this SirisAI (4.38)"
            out.append(Result(name, "ok" if body is not None else "warn", detail))
        except sirisai_api.SirisAIError as exc:
            out.append(Result(name, "fail", str(exc)))
    from app.power import service as power
    from app.tasks import service as tasks

    kwh, of = power.today_kwh(tasks.today()), power.covers(power.load()["days"], tasks.today())
    whose = "the whole house" if of["whole_house"] else f"{of['devices']} measured device{'' if of['devices'] == 1 else 's'}, not the whole house"
    out.append(Result("Power sampler", "ok" if kwh is not None else "warn", f"{kwh:.1f} kWh so far today ({whose})" if kwh is not None else "nothing recorded today (energy sensors in Home Assistant?)"))
    from app import jobs

    bad = [j["label"] for j in jobs.jobs() if j["state"] in ("failing", "stale")]
    out.append(Result("Background jobs", "fail" if bad else "ok", ", ".join(bad) if bad else "none failing"))
    try:
        from app.meals import mealie

        out.append(Result("Mealie", "ok" if mealie.configured() else "skip", "connected" if mealie.configured() else "not set up"))
    except Exception as exc:  # noqa: BLE001
        out.append(Result("Mealie", "fail", str(exc)[:200]))
    return out


async def run(hub: Any) -> dict[str, Any]:
    from app import verify

    results: list[Result] = []
    for name, check in (("Apps", lambda: verify.apps(hub)), ("SirisAI", lambda: verify.sirisai(hub)),
                        ("Notifications", lambda: verify.push(False)), ("Security", verify.security),
                        ("Daily brief", lambda: verify.brief(hub)), ("SETSTRA", verify.gym),
                        ("Apple Health", lambda: verify.health_import(hub)), ("Newer pieces", lambda: newer(hub))):
        results += await _guard(name, check)
        await asyncio.sleep(0)
    doc = load()
    doc["results"] = [asdict(r) for r in results]
    doc["ran"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    json_store.write(_path(), doc)
    return view()
