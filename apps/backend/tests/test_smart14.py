"""SirisOS 12.14: check it live, done for you, things that come together, did you mean to, the week's power, sleep debt,
a year ago, ask your life, how decisions turned out, what to watch or play, and trip mode."""

from __future__ import annotations

import asyncio
import json
from datetime import date, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from app.brief.service import zone
from app.entrypoint import app
from app.hub import service as hub_service
from app.hub.service import reset_hub
from tests.test_hub import AUTH, ENV

TODAY = date(2026, 12, 4)  # a Friday
DECISION_LOG = """# Decision Log

## September 2026
- **2026-09-02** Removed Authentik. *Why:* it used over 700 MB of RAM. *Source: [[Authentik]]*

## October 2026
- **2026-10-24** Stop impulse buying PC games. *Why:* I only played a few hours of each. *Source: [[Stop Impulse Buying PC Games]]*
"""


@pytest.fixture
def data(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_DATA_DIR", str(tmp_path))
    from app.tasks import service as tasks

    monkeypatch.setattr(tasks, "today", lambda: TODAY)
    from app.smart import api2

    monkeypatch.setattr(api2, "_local", lambda: datetime(TODAY.year, TODAY.month, TODAY.day, 10, tzinfo=zone()))  # not the real clock
    return tmp_path


@pytest.fixture
def client(data, monkeypatch):
    state: dict = {"edits": [], "undo": [], "log": DECISION_LOG, "llm": None}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/siris/brain/note":
            return httpx.Response(200, json={"title": "Decision Log", "body": state["log"], "version": "v1", "links": [], "backlinks": []})
        if path == "/siris/brain/edit":
            body = json.loads(request.content)
            state["edits"].append(body)
            state["log"] = body["body"]
            return httpx.Response(200, json={"action": "edited", "title": body["title"]})
        if path == "/siris/hub/v1/done-for-you":
            return httpx.Response(200, json={"summary": "x", "items": [
                {"time": "2026-12-04T01:00:00+00:00", "local_time": "12:00", "area": "docker", "what": "restarted the ollama container",
                 "why": "fix it: learned, tried by itself", "outcome": "done", "undo": None},
                {"time": "2026-12-04T00:30:00+00:00", "local_time": "11:30", "area": "home", "what": "turned off light.study",
                 "why": "presence: nobody home", "outcome": "done", "undo": 1}],
                "learned": [{"target": "Ollama", "how": "restarted ollama", "fixes_this_week": 1}]})
        if path == "/siris/hub/v1/done-for-you/undo":
            state["undo"].append(json.loads(request.content)["number"])
            return httpx.Response(200, json={"undone": "turned off light.study", "message": "Undone: turned off light.study."})
        if path == "/siris/hub/v1/on-this-day":
            return httpx.Response(200, json={"notes": [{"title": "Authentik", "when": "2025-12-04", "text": "Set it up.", "ago": "1 year ago"},
                                                                   {"title": "Drone notes", "when": "2026-11-04", "text": "x", "ago": "a month ago"}]})
        if path == "/siris/hub/v1/watch":
            return httpx.Response(200, json={"episodes": [{"series": "Daredevil: Born Again", "episode": "Ep 1", "air_date": "2026-12-05"},
                                                          {"series": "Gardening Australia", "episode": "Ep 9", "air_date": "2026-12-04"}],
                                             "movies": [{"title": "Superman", "release": "2026-12-06", "kind": "digital"}], "new_unwatched": [], "on_deck": []})
        if path == "/siris/hub/v1/llm/complete":
            return httpx.Response(200, json={"text": state["llm"] or "no", "role": "fast"})
        if path == "/siris/hub/v1/health/days":
            days = [{"date": (TODAY - timedelta(days=i)).isoformat(),
                     "metrics": {"sleep_hours": 5.5 if i % 7 < 3 else 8.0, "steps": 8000 + i}} for i in range(1, 120)]
            return httpx.Response(200, json={"days": days})
        if path == "/siris/hub/v1/calendar":
            return httpx.Response(200, json={"events": state.get("events", [])})
        if request.url.host == "news.google.com":
            return httpx.Response(200, text="<rss><channel><item><title>Marvel Rivals season 5 out now - IGN</title><link>https://x/1</link>"
                                            "<source>IGN</source></item></channel></rss>")
        return httpx.Response(404)

    monkeypatch.setattr(hub_service, "transport", httpx.MockTransport(handler))
    reset_hub(ENV)
    return TestClient(app), state


def _tx(i, d, amount, desc, line=None):
    return {"id": f"t{i}", "date": d, "amount": -amount, "description": desc, "account": "x", **({"line_id": line} if line else {})}


# -- 7. did you mean to? ------------------------------------------------------------------------------------------------

def test_spending_worth_a_second_look_and_learning_from_that_s_fine(client):
    c, _ = client
    from app.budget import actuals

    doc = actuals.load()
    doc["transactions"] = [
        *[_tx(i, f"2026-1{i % 2}-0{i + 1}", 18.0, "WOOLWORTHS NORTHCOTE") for i in range(5)],
        _tx(10, "2026-11-28", 240.0, "WOOLWORTHS NORTHCOTE"),                    # unusual
        _tx(11, "2026-11-20", 15.99, "NETFLIX.COM"), _tx(12, "2026-11-21", 15.99, "NETFLIX.COM"),   # twice
        _tx(13, "2026-11-25", 62.0, "STEAM PURCHASE USD 39.99"),                  # overseas (and new, but small)
        _tx(14, "2026-11-30", 420.0, "JB HI FI DONCASTER"),                       # new and big
    ]
    actuals.save(doc)
    items = c.get("/api/v1/spending/checks", headers=AUTH).json()["items"]
    kinds = {i["kind"]: i for i in items}
    assert set(kinds) == {"unusual", "twice", "overseas", "new"}
    assert "usually spend about $18.00" in kinds["unusual"]["why"]
    c.post(f"/api/v1/spending/checks/{kinds['unusual']['id']}/fine", headers=AUTH)
    made = c.post(f"/api/v1/spending/checks/{kinds['twice']['id']}/cancel", headers=AUTH).json()
    assert made["text"].startswith("Added a task for today: Dispute the double charge: $15.99")
    left = {i["kind"] for i in c.get("/api/v1/spending/checks", headers=AUTH).json()["items"]}
    assert left == {"overseas", "new"}
    doc["transactions"].append(_tx(15, "2026-12-02", 200.0, "WOOLWORTHS NORTHCOTE"))   # under what was fine: not flagged
    actuals.save(doc)
    assert {i["kind"] for i in c.get("/api/v1/spending/checks", headers=AUTH).json()["items"]} == {"overseas", "new"}


# -- 5. things that come together -----------------------------------------------------------------------------------------

def test_things_that_usually_come_together(client, monkeypatch):
    c, _ = client
    from app import timeline

    events = []
    for n in range(5):   # a garden task, then Bunnings the next day, 4 of 5 times
        d = TODAY - timedelta(days=60 - n * 10)
        events.append({"day": d.isoformat(), "kind": "task", "title": "Garden beds weeding", "at": None})
        if n < 4:
            events.append({"day": (d + timedelta(days=1)).isoformat(), "kind": "spending", "title": "Spent", "shops": ["bunnings"], "at": None})
    events.append({"day": TODAY.isoformat(), "kind": "task", "title": "Garden beds weeding", "at": None})
    monkeypatch.setattr(timeline, "events", lambda *a, **k: events)
    items = c.get("/api/v1/together", headers=AUTH).json()["items"]
    assert items[0]["b"] == "shop:bunnings" and items[0]["times"] == 4 and items[0]["of"] == 5
    assert "paying at Bunnings" in items[0]["text"] and items[0]["task"] == "Go to Bunnings"
    out = c.post(f"/api/v1/together/{items[0]['id']}/task", headers=AUTH).json()
    assert out["text"] == 'Added "Go to Bunnings" for today.'
    assert c.get("/api/v1/together", headers=AUTH).json()["items"] == []        # added: not offered again today
    from app.smart import together

    together.not_related(items[0]["id"])
    assert items[0]["id"] in together.load()["dismissed"]


# -- 8. the week's power ------------------------------------------------------------------------------------------------------

def test_the_weeks_power_story(data, monkeypatch):
    from app.smart import energy

    days = {}
    for i in range(1, 15):
        d = (TODAY - timedelta(days=i)).isoformat()
        week = i <= 7
        days[d] = {"kwh": 22.0 if week else 18.0, "names": {"switch.heater": "Study heater", "sensor.fridge": "Fridge"},
                   "devices": {"switch.heater": 8.0 if week else 2.0, "sensor.fridge": 1.2},
                   "method": "house meter", "night_devices": {"switch.heater": 1150.0 if week else 0.0, "sensor.fridge": 40.0}}
    s = energy.story(TODAY, {"days": days}, tariff=0.32)
    assert s["kwh"] == 154.0 and s["last_kwh"] == 126.0 and s["change_pct"] == 22 and s["cost"] == 49.28
    assert s["top"][0]["name"] == "Study heater" and "Study heater draws about 1,150 W overnight" in s["tip"]
    assert energy.headline(s) == "154 kWh this week ($49.28), 22% more than last week."
    assert energy.show(datetime(2026, 12, 6, 18, 30, tzinfo=zone())) and not energy.show(datetime(2026, 12, 4, 9, tzinfo=zone()))
    # 12.28: Home and the push show it only when the week is unusual.
    assert energy.unusual(s)
    assert not energy.unusual({"change_pct": 4, "tip": None}) and not energy.unusual(None)
    assert energy.unusual({"change_pct": 15, "kwh": 23, "last_kwh": 20, "tip": None}) and energy.unusual({"change_pct": -10, "tip": "Heater draws 1 kW overnight"})
    assert s["top"][0]["last_kwh"] == 14.0 and energy.measured(s) == ""


def _power(this: dict, before: dict, method: str = "devices") -> dict:
    return {"days": {(TODAY - timedelta(days=i)).isoformat(): {"method": method, "kwh": sum((this if i <= 7 else before).values()), "devices": dict(this if i <= 7 else before)}
                     for i in range(1, 15)}}


def test_a_week_of_next_to_nothing_isnt_a_story(data):
    """Brad, 2026-12-28: "0 kWh, 367% more than last week" isn't useful."""
    from app.smart import energy

    assert energy.story(TODAY, _power({"Blanket": 0.006}, {"Blanket": 0.0013}), tariff=0) is None
    # A big share of very little isn't unusual either.
    s = energy.story(TODAY, _power({"TV": 0.3}, {"TV": 0.2}), tariff=0)
    assert s["change_pct"] == 50 and not energy.unusual(s)
    s = energy.story(TODAY, _power({"TV": 3.0, "Fridge": 1.0}, {"TV": 1.0, "Fridge": 1.0}), tariff=0.3)
    assert energy.unusual(s) and s["tip"] == "TV used 14 kWh more than the week before." and s["top"][0]["cost"] == 6.3
    assert energy.measured(s) == " That covers the 2 devices that measure their power, not the whole house."


def test_weeks_that_measured_different_things_arent_compared(data):
    from app.smart import energy

    s = energy.story(TODAY, _power({"TV": 1.0, "Heater": 2.0}, {"TV": 1.0}), tariff=0)   # a new plug
    assert s["kwh"] == 21 and s["change_pct"] is None and not energy.unusual(s)
    doc = _power({"TV": 1.0}, {"TV": 1.0})
    for i in range(1, 15):
        if i <= 7:
            doc["days"][(TODAY - timedelta(days=i)).isoformat()].update(method="house meter", kwh=20.0)
    assert energy.story(TODAY, doc, tariff=0)["change_pct"] is None   # the house's own meter, new this week
    doc["days"][(TODAY - timedelta(days=2)).isoformat()]["method"] = "devices"
    assert energy.story(TODAY, doc, tariff=0) is None   # half of each


# -- 9. sleep debt -------------------------------------------------------------------------------------------------------------

def test_a_sleep_debt_winds_down_earlier_and_names_what_runs_late():
    from app.assist import dayplan

    now = datetime(2026, 12, 4, 10, tzinfo=zone())
    events = [{"title": "Trivia night", "start": "2026-12-04T19:30:00+11:00", "end": "2026-12-04T22:30:00+11:00"}]
    s = dayplan._sleep({"bedtime": {"bedtime": "22:15", "debt_7d": 5.2}}, 21 * 60 + 30, events, now)  # noqa: SLF001
    assert s["winddown"] == "20:15" and s["debt_h"] == 5.2 and s["late"][0]["title"] == "Trivia night"
    assert dayplan._sleep({"sleep": {"debt_7d": 1.0}}, 21 * 60, [], now) is None  # noqa: SLF001


# -- 11 and 13. a year ago, how decisions turned out ------------------------------------------------------------------------

def test_decisions_come_back_and_the_answer_goes_in_the_decision_log(client):
    c, state = client
    items = c.get("/api/v1/decisions/follow-ups", headers=AUTH).json()["items"]
    assert [i["text"][:17] for i in items] == ["Removed Authentik"] and items[0]["stage"] == "3 months"   # 93 days on
    out = c.post("/api/v1/decisions/answer", json={"id": items[0]["id"], "text": "No regrets: the server's been fine without it."}, headers=AUTH).json()
    assert out["text"] == "Saved in the Decision Log."
    lines = state["log"].splitlines()
    at = next(i for i, ln in enumerate(lines) if ln.startswith("- **2026-09-02**"))
    assert lines[at + 1] == "  - *How it turned out (3 months on, 4 Dec 2026):* No regrets: the server's been fine without it."
    assert state["edits"][0]["version"] == "v1"
    assert c.get("/api/v1/decisions/follow-ups", headers=AUTH).json()["items"] == []
    from app.smart import memories

    later = memories.due(memories.parse(DECISION_LOG), TODAY + timedelta(days=90))   # Authentik at 6 months, the October one at 3
    assert [(d["text"][:17], d["stage"]) for d in later] == [("Removed Authentik", "6 months"), ("Stop impulse buyi", "3 months")]
    memories.later(later[1]["id"], TODAY + timedelta(days=90))
    memories.later(later[0]["id"], TODAY + timedelta(days=90), skip=True)
    assert memories.due(memories.parse(DECISION_LOG), TODAY + timedelta(days=91)) == []


def test_a_year_ago_this_week(client):
    c, _ = client
    body = c.get("/api/v1/memories/year-ago", headers=AUTH).json()
    assert body["from"] == "2025-12-01" and [n["title"] for n in body["notes"]] == ["Authentik"]  # 12.18: not "a month ago"


# -- 12. ask your life ------------------------------------------------------------------------------------------------------------

def test_asking_your_life(client, monkeypatch):
    c, state = client
    from app.smart import askyourlife

    spec = askyourlife.parse("How much did I spend on eating out in weeks I slept badly?")
    assert spec == {"kind": "compare", "measure": "spent", "on": "eating out", "condition": {"series": "sleep_hours", "side": "low"}, "group": "week", "days": 120}
    assert askyourlife.parse("When did I last service the car?") == {"kind": "last", "what": "service the car"}
    out = c.post("/api/v1/ask-your-life", json={"question": "Steps by month this year"}, headers=AUTH).json()
    assert out["spec"]["measure"] == "steps" and out["chart"]["points"] and "Steps:" in out["answer"]
    out = c.post("/api/v1/ask-your-life", json={"question": "Do I sleep less after drinking?"}, headers=AUTH).json()
    assert "no drinks numbers" in out["answer"] or "Not enough" in out["answer"]   # nothing made up
    from app.tasks import service, store

    t = service.add(store.Task(title="Car service at Ultra Tune", due="2026-10-01"))
    doc = store.load()
    next(x for x in doc.tasks if x.id == t.id).done_at = "2026-10-01T02:00:00+00:00"
    store.save(doc)
    out = c.post("/api/v1/ask-your-life", json={"question": "When did I last service the car?"}, headers=AUTH).json()
    assert out["answer"].startswith("Thursday 1 October 2026") and "Car service at Ultra Tune" in out["answer"]
    state["llm"] = '{"kind": "total", "measure": "sleep_hours", "group": "week", "days": 60}'
    out = c.post("/api/v1/ask-your-life", json={"question": "zzz rest patterns lately"}, headers=AUTH).json()
    assert out["spec"]["measure"] == "sleep_hours" and "averaged" in out["answer"]


# -- 14. picks ---------------------------------------------------------------------------------------------------------------

def test_this_weekends_picks_put_your_interests_first(client):
    c, _ = client
    body = c.get("/api/v1/picks", headers=AUTH).json()
    assert [w["title"] for w in body["watch"]][:2] == ["Daredevil: Born Again: Ep 1", "Superman"]
    assert body["play"][0]["title"].startswith("Marvel Rivals")


# -- 3. done for you ----------------------------------------------------------------------------------------------------------

def test_done_for_you_and_undo(client):
    c, state = client
    from app.smart import donefor

    donefor.log("Backed up SirisOS: sirisos-20261204.tar.gz", "the nightly backup", "backups")
    body = c.get("/api/v1/done-for-you", headers=AUTH).json()
    whats = [i["what"] for i in body["items"]]
    assert "restarted the ollama container" in whats and "Backed up SirisOS: sirisos-20261204.tar.gz" in whats
    undo = next(i for i in body["items"] if i["undo"])
    out = c.post("/api/v1/done-for-you/undo", json={"id": undo["undo"]}, headers=AUTH).json()
    assert out["text"] == "Undone: turned off light.study." and state["undo"] == [1]
    assert body["learned"][0]["target"] == "Ollama"


# -- 15. trip mode ---------------------------------------------------------------------------------------------------------

def test_trip_mode_packing_documents_house_and_recap(data, monkeypatch):
    from app.renewals import service as renewals
    from app.smart import tripmode
    from app.travel import service as travel

    past = {"id": "p1", "destination": "Hobart", "country": "AU", "start": "2026-03-01", "end": "2026-03-05",
            "packing": [{"item": "Kindle", "done": True}, {"item": "Toiletries", "done": True}, {"item": "Snorkel", "done": False}]}
    trip = {"id": "t1", "destination": "Tokyo", "country": "JP", "start": "2026-12-20", "end": "2027-01-04", "packing": [{"item": "Toiletries", "done": False}]}
    travel.save([past, trip])
    assert tripmode.learned_packing(trip) == ["Kindle"]
    renewals.add("Passport", "passport", "2027-05-01")
    renewals.add("Car rego", "rego", "2026-12-28")
    docs = tripmode.documents(trip)
    assert [d["name"] for d in docs] == ["Passport"] and "six months" in docs[0]["why"]
    assert tripmode.away(date(2026, 12, 25)) and not tripmode.away(date(2026, 12, 19))
    from app.smart import homewatch

    door = [{"kind": "door", "entity_id": "binary_sensor.front", "name": "Front door", "state": "on", "changed": "2026-12-25T00:00:00+00:00"}]
    local = datetime(2026, 12, 25, 11, 6, tzinfo=zone())
    _, home = homewatch.check(door, local, None)
    _, away = homewatch.check(door, local, None, away=True)
    assert home == [] and away[0]["title"] == "Front door is open while you're away"
    from app.budget import actuals

    doc = actuals.load()
    doc["transactions"] = [_tx(1, "2026-12-22", 120.0, "UNIQLO SHIBUYA"), _tx(2, "2026-12-23", 80.0, "UNIQLO SHIBUYA"), _tx(3, "2026-12-01", 50.0, "COLES")]
    actuals.save(doc)
    r = tripmode.recap(date(2027, 1, 6))
    assert r["destination"] == "Tokyo" and r["days"] == 16 and r["spent"] == 200.0 and r["top_shops"][0]["shop"] == "Uniqlo Shibuya"
    assert tripmode.recap(date(2027, 1, 20)) is None


# -- 1. check it live ---------------------------------------------------------------------------------------------------------

def test_check_it_live_phone_list(client):
    c, _ = client
    body = c.get("/api/v1/livecheck", headers=AUTH).json()
    assert body["ran"] is None and len(body["phone"]) >= 8 and body["phone_done"] == 0
    body = c.post("/api/v1/livecheck/offline", json={"ok": False, "note": "Home was blank"}, headers=AUTH).json()
    offline = next(p for p in body["phone"] if p["id"] == "offline")
    assert offline["ok"] is False and offline["note"] == "Home was blank" and body["phone_done"] == 1
    assert c.post("/api/v1/livecheck/nope", json={"ok": True}, headers=AUTH).status_code == 404


def test_check_it_live_runs_the_newer_checks(client, monkeypatch):
    from app.smart import livecheck

    hub = hub_service.get_hub()

    async def version(_):
        return "4.38.0"

    monkeypatch.setattr(livecheck, "_sirisai_version", version)
    results = asyncio.run(livecheck.newer(hub))
    names = {r.name: r for r in results}
    assert names["SirisAI version"].state == "ok" and names["Fix it"].state == "ok"
    assert names["Done for you"].state == "ok" and names["On this day"].state == "ok"
    assert names["Home watch"].state in ("warn", "fail")   # the stand-in gives no sensors
