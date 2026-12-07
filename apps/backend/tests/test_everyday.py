"""SirisOS 12.18: read later, return windows, appliances finishing, site visit mode, gift ideas, places you've been and
data breach watch."""

from __future__ import annotations

import asyncio
import json
from datetime import date, datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from app.brief.service import zone
from app.entrypoint import app
from app.hub import service as hub_service
from app.hub.service import reset_hub
from tests.test_hub import AUTH, ENV

TODAY = date(2026, 12, 5)  # a Saturday
JPEG = b"\xff\xd8\xff\xe0" + b"0" * 200


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("SIRISOS_HIBP_KEY", raising=False)
    monkeypatch.delenv("SIRISOS_BREACH_EMAILS", raising=False)
    from app.everyday import api

    monkeypatch.setattr(api, "_local", lambda: datetime(TODAY.year, TODAY.month, TODAY.day, 10, tzinfo=zone()))
    from app.everyday import breach, readlater, sitevisit

    for mod in (readlater, sitevisit, breach):  # stamps on TODAY, not the real clock
        monkeypatch.setattr(mod, "now_iso", lambda: f"{TODAY.isoformat()}T00:30:00+00:00")
    state: dict = {"llm": None, "captures": [], "events": [], "docs": [], "sensors": [], "forecast": [], "where": {}, "search": []}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/siris/hub/v1/llm/complete":
            return httpx.Response(200, json={"text": state["llm"] or "", "role": "fast"})
        if path == "/siris/brain/capture":
            body = json.loads(request.content)
            state["captures"].append(body)
            return httpx.Response(200, json={"title": body.get("title") or "Captured"})
        if path == "/siris/hub/v1/calendar":
            return httpx.Response(200, json={"events": state["events"]})
        if path == "/siris/documents":
            return httpx.Response(200, json=state["docs"])
        if path == "/siris/hub/v1/home/watch":
            return httpx.Response(200, json={"sensors": state["sensors"]})
        if path == "/siris/hub/v1/forecast":
            return httpx.Response(200, json={"days": state["forecast"]})
        if path == "/siris/hub/v1/whereabouts":
            return httpx.Response(200, json=state["where"])
        if path == "/siris/brain/search":
            return httpx.Response(200, json=state["search"])
        if path == "/siris/voice/transcribe":
            return httpx.Response(200, json={"text": "Need to order the 150 mm pipe. Fence is down on the north side."})
        return httpx.Response(404)

    monkeypatch.setattr(hub_service, "transport", httpx.MockTransport(handler))
    reset_hub(ENV)
    return TestClient(app), state


def local(day: date = TODAY, hour: int = 10, minute: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=zone())


# -- 1. read later ----------------------------------------------------------------------------------------------------------

def test_read_later_summarises_digests_and_clears(client, monkeypatch):
    c, state = client
    from app.everyday import readlater

    async def page(url):
        return "The council approved the new bridge on Tuesday after two years of debate. " * 5
    monkeypatch.setattr(readlater, "fetch_text", page)
    state["llm"] = "- The council approved the bridge.\n- It took two years.\n- Work starts in March.\n- Extra line."
    item = c.post("/api/v1/read-later", json={"url": "https://abc.net.au/news/1", "title": "Bridge approved", "source": "ABC"}, headers=AUTH).json()
    assert item["summary"] == "The council approved the bridge.\nIt took two years.\nWork starts in March."

    async def nothing(url):
        return ""
    monkeypatch.setattr(readlater, "fetch_text", nothing)
    other = c.post("/api/v1/read-later", json={"url": "https://news.google.com/rss/articles/abc", "title": "Paywalled"}, headers=AUTH).json()
    assert other["summary"] is None and "couldn't be read" in other["no_summary"]       # nothing made up from the headline
    body = c.get("/api/v1/read-later", headers=AUTH).json()
    assert body["unread"] == 2 and body["items"][0]["clears_in_days"] == 14

    from app.hub.service import get_hub
    hub = get_hub()
    [m] = asyncio.run(readlater.push_messages(hub, local(hour=8, minute=5)))           # Saturday morning
    assert m["title"] == "Read later: 2 stories saved" and m["url"] == "/brief?view=read-later"
    assert asyncio.run(readlater.push_messages(hub, local(hour=9))) == []                # once
    c.post(f"/api/v1/read-later/{item['id']}/read", json={"read": True}, headers=AUTH)
    assert c.get("/api/v1/read-later", headers=AUTH).json()["unread"] == 1
    assert [i["id"] for i in readlater.items(TODAY + timedelta(days=14))["items"]] == [item["id"]]   # unread cleared after a fortnight


def test_google_news_links_lead_to_the_publisher():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/articles/CBMiAbc":
            return httpx.Response(200, text='<c-wiz><div jscontroller="x" data-n-a-sg="SIG" data-n-a-ts="1733400000"></div></c-wiz>')
        if request.url.path.endswith("batchexecute"):
            inner = json.dumps(["garturlres", "https://www.abc.net.au/news/story", 1])
            return httpx.Response(200, text=")]}'\n\n" + json.dumps([["wrb.fr", "Fbv4je", inner]]))
        return httpx.Response(404)

    from app.everyday import readlater

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return (await readlater.publisher_url(client, "https://news.google.com/rss/articles/CBMiAbc?oc=5"),
                    await readlater.publisher_url(client, "https://www.abc.net.au/x"))
    assert asyncio.run(go()) == ("https://www.abc.net.au/news/story", "https://www.abc.net.au/x")


# -- 3. return windows ------------------------------------------------------------------------------------------------------

def test_return_windows_from_the_receipt_or_the_shop(client):
    c, state = client
    state["docs"] = [
        {"id": 1, "added_at": "2026-11-23T02:00:00", "title": "Sony headphones", "sender": "JB Hi-Fi", "summary": "Total $349.00", "kind": "receipt"},
        {"id": 2, "added_at": "2026-11-01T02:00:00", "title": "Drill", "sender": "Bunnings Warehouse", "summary": "", "kind": "receipt"},
        {"id": 3, "added_at": "2026-11-20T02:00:00", "title": "Jacket", "sender": "Kathmandu",
         "summary": "Change of mind returns accepted within 60 days with receipt.", "kind": "receipt"},
        {"id": 4, "added_at": "2026-11-20T02:00:00", "title": "Pizza", "sender": "Domino's", "summary": "", "kind": "receipt"},
    ]
    w = c.get("/api/v1/returns", headers=AUTH).json()["windows"]
    assert [(x["shop"], x["by"], x["from"]) for x in w] == [
        ("JB Hi-Fi", "2026-12-07", "usual"), ("Kathmandu", "2027-01-19", "receipt"), ("Bunnings Warehouse", "2027-01-30", "usual")]
    assert w[0]["amount"] == 349.0 and w[0]["days_left"] == 2
    from app.everyday import returns
    from app.hub.service import get_hub

    [m] = asyncio.run(returns.push_messages(get_hub(), local()))
    assert m["title"] == "Return window closes Monday" and "Sony headphones ($349.00)" in m["body"]
    assert asyncio.run(returns.push_messages(get_hub(), local(hour=11))) == []
    c.post("/api/v1/returns/1", json={"state": "keeping"}, headers=AUTH)
    c.post("/api/v1/returns/2", json={"by": "2026-12-06"}, headers=AUTH)
    w = {x["id"]: x for x in c.get("/api/v1/returns", headers=AUTH).json()["windows"]}
    assert w["1"]["state"] == "keeping" and not w["1"]["open"] and w["2"]["from"] == "yours"


# -- 4. appliances ------------------------------------------------------------------------------------------------------------

def test_the_washing_is_done_with_the_weather(client):
    _, state = client
    from app.everyday import appliances
    from app.hub.service import get_hub

    hub = get_hub()
    state["forecast"] = [{"date": TODAY.isoformat(), "rain_chance_percent": 70, "precipitation_mm": 4.2, "high_c": 19}]
    t = local(hour=9)
    for watts in (450, 600, 300, 2, 1):
        state["sensors"] = [{"kind": "power", "entity_id": "sensor.washing_machine_power", "name": "Washing machine power", "state": str(watts), "unit": "W"}]
        out = asyncio.run(appliances.push_messages(hub, t))
        t += timedelta(minutes=5)
    [m] = out
    assert m["title"] == "The washing's done" and m["key"].startswith("appliance:washer:")
    assert "Rain's likely today (70%, 4.2 mm): the dryer, or hang it under cover." in m["body"]
    from app.push import smart
    assert "appliance" in smart.HOME_ONLY        # nobody home: it waits for someone to arrive

    doc = appliances._load()
    sensors = lambda s: [{"kind": "appliance", "entity_id": "sensor.dishwasher_machine_state", "name": "Dishwasher", "state": s}]  # noqa: E731
    assert appliances.step(sensors("Running"), datetime(2026, 12, 5, 1, tzinfo=timezone.utc), doc) == []
    assert appliances.step(sensors("Drying"), datetime(2026, 12, 5, 1, 40, tzinfo=timezone.utc), doc) == []
    [done] = appliances.step(sensors("Finished"), datetime(2026, 12, 5, 2, tzinfo=timezone.utc), doc)
    assert done["kind"] == "dishwasher" and done["ran_min"] == 60
    assert appliances.advice("washer", local(hour=11), {"rain_chance_percent": 10, "precipitation_mm": 0, "high_c": 27.4}) == \
        "Dry today (top of 27°): a good day to hang it out."


# -- 6. site visit mode -------------------------------------------------------------------------------------------------------

def test_a_site_visit_from_arriving_to_the_note_and_tasks(client):
    c, state = client
    state["events"] = [{"title": "Site visit - Tatura Pump Station", "start": f"{TODAY}T10:00:00+11:00", "end": f"{TODAY}T11:30:00+11:00",
                        "location": "Tatura"}]
    got = c.get("/api/v1/site-visit", headers=AUTH).json()
    assert got["active"] is None and got["suggest"]["where"] == "Tatura"
    v = c.post("/api/v1/site-visit/start", json={"project": "Tatura Pump Station", "lat": -36.44, "lon": 145.23, "where": "Tatura"}, headers=AUTH).json()
    c.post("/api/v1/site-visit/note", json={"text": "Pump 2 bearing noisy. Check the spare in the shed."}, headers=AUTH)
    v = c.post("/api/v1/site-visit/photo", files={"photo": ("p.jpg", JPEG, "image/jpeg")}, data={"lat": "-36.44", "lon": "145.23", "caption": "Pump 2"},
               headers=AUTH).json()
    assert len(v["photos"]) == 1
    assert c.get(f"/api/v1/site-visits/{v['id']}/photos/{v['photos'][0]['id']}", headers=AUTH).content == JPEG
    v = c.post("/api/v1/site-visit/memo", files={"audio": ("m.webm", b"audio", "audio/webm")}, headers=AUTH).json()
    assert v["memos"][0]["text"].startswith("Need to order")
    # Without the model: the notes as they are, and the lines that read as actions.
    draft = c.post("/api/v1/site-visit/finish", headers=AUTH).json()["draft"]
    assert draft["actions"] == ["Check the spare in the shed", "Need to order the 150 mm pipe"]
    state["llm"] = "Summary: Pump 2 bearing is noisy.\n\nObservations:\n- Fence down on the north side.\nACTIONS:\n- Order 150 mm pipe\n- Fix the north fence"
    draft = c.post("/api/v1/site-visit/finish", headers=AUTH).json()["draft"]
    assert draft["actions"] == ["Order 150 mm pipe", "Fix the north fence"] and draft["note"].startswith("Summary:")
    out = c.post("/api/v1/site-visit/save", json={"note": draft["note"], "actions": draft["actions"]}, headers=AUTH).json()
    assert out["tasks"] == 2 and "Filed in Siris" in out["text"]
    [cap] = state["captures"]
    assert cap["title"] == f"Site visit Tatura Pump Station {TODAY}" and "[[Tatura Pump Station]]" in cap["text"] and "- [ ] Fix the north fence" in cap["text"]
    from app.tasks import store
    assert {t.title for t in store.load().tasks} >= {"Tatura Pump Station: Order 150 mm pipe", "Tatura Pump Station: Fix the north fence"}
    assert c.get("/api/v1/site-visit", headers=AUTH).json()["active"] is None
    assert len(c.get("/api/v1/site-visits", params={"project": "tatura pump station"}, headers=AUTH).json()["visits"]) == 1


# -- 8. gift ideas ------------------------------------------------------------------------------------------------------------

def test_gift_ideas_from_capture_and_a_birthday_reminder(client):
    c, state = client
    from app.everyday import gifts

    assert gifts.parse("Gift idea for Mum: a pasta maker") == [("Mum", "a pasta maker")]
    assert gifts.parse("Sam would love Lego Technic") == []                        # not someone you keep ideas for (yet)
    assert gifts.parse("Sam would love Lego Technic", {"sam"}) == [("Sam", "Lego Technic")]
    c.post("/api/v1/brain/capture", json={"text": "gift for Sam - Lego Technic set"}, headers=AUTH)
    c.post("/api/v1/gifts/ideas", json={"person": "Sam", "idea": "Mario Kart World"}, headers=AUTH)
    state["events"] = [{"title": "Sam's birthday", "start": "2026-12-19", "end": "2026-12-20"}]
    from app.hub.service import get_hub

    [m] = asyncio.run(gifts.push_messages(get_hub(), local()))
    assert m["title"] == "Sam's birthday is in 14 days (Sat 19 Dec)"
    assert m["body"] == "Ideas you've kept: Lego Technic set; Mario Kart World."
    assert asyncio.run(gifts.push_messages(get_hub(), local(hour=11))) == []
    [sam] = c.get("/api/v1/gifts", headers=AUTH).json()["people"]
    assert sam["birthday"] == "12-19" and sam["days"] == 14
    c.post("/api/v1/gifts/given", json={"person": "Sam", "id": sam["ideas"][0]["id"]}, headers=AUTH)
    assert c.get("/api/v1/gifts", headers=AUTH).json()["people"][0]["ideas"][0]["given"] is not None


# -- 9. places you've been ------------------------------------------------------------------------------------------------------

def test_places_from_stops_the_bank_and_trips(client):
    c, state = client
    from app.everyday import places
    from app.hub.service import get_hub

    hub = get_hub()
    t = local(hour=12)
    cafe = {"available": True, "zone": "not_home", "latitude": -36.3801, "longitude": 145.4001, "accuracy_m": 10, "driving": False}
    for where in (cafe, cafe, {**cafe, "latitude": -36.38015}, cafe, {**cafe, "latitude": -36.40, "driving": True}):
        state["where"] = where
        asyncio.run(places.push_messages(hub, t))
        t += timedelta(minutes=6)
    body = c.get("/api/v1/places", headers=AUTH).json()
    [p] = body["places"]
    assert p["visits"] == 1 and p["name"] is None and body["osm"] is False
    c.post(f"/api/v1/places/{p['id']}", json={"name": "Saint Bob's Cafe"}, headers=AUTH)
    from app.budget import actuals

    doc = actuals.load()
    doc["transactions"] = [{"id": "t1", "date": "2026-11-28", "amount": -24.5, "description": "SUSHI TRAIN SHEPPARTON", "account": "x"},
                           {"id": "t2", "date": "2026-11-29", "amount": -80.0, "description": "WOOLWORTHS", "account": "x"}]
    actuals.save(doc)
    body = c.get("/api/v1/places", headers=AUTH).json()
    assert [s["name"] for s in body["spends"]] == ["Sushi Train"]
    assert c.get("/api/v1/places/last", params={"q": "go to saint bob's"}, headers=AUTH).json()["found"]["day"] == TODAY.isoformat()
    out = c.post("/api/v1/ask-your-life", json={"question": "When did I last go to Sushi Train?"}, headers=AUTH).json()
    assert "Saturday 28 November 2026" in out["answer"] and "Sushi Train" in out["answer"]


# -- 10. data breach watch -------------------------------------------------------------------------------------------------------

def test_breach_watch_names_the_site_what_leaked_and_what_to_change(client, monkeypatch):
    c, _ = client
    from app.everyday import breach

    found = {"names": ["Adobe"]}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/breaches":
            return httpx.Response(200, json={"exposedBreaches": [
                {"breachID": "Adobe", "breachedDate": "2013-10-04T00:00:00+00:00", "domain": "adobe.com", "exposedData": ["Email addresses", "Passwords"]},
                {"breachID": "Canva", "breachedDate": "2019-05-24T00:00:00+00:00", "domain": "canva.com", "exposedData": ["Email addresses", "Names", "Passwords", "Phone numbers"]}]})
        if request.url.path.startswith("/v1/check-email/"):
            return httpx.Response(200, json={"breaches": [found["names"]]})
        return httpx.Response(404)

    real = httpx.AsyncClient
    monkeypatch.setattr(breach.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler)))
    assert c.post("/api/v1/breach-watch/emails", json={"email": "not an email"}, headers=AUTH).status_code == 422
    c.post("/api/v1/breach-watch/emails", json={"email": "Me@Example.com"}, headers=AUTH)
    out = c.post("/api/v1/breach-watch/check", headers=AUTH).json()
    assert out["new"] == 0 and out["service"] == "XposedOrNot"                       # known on the first look: listed, not notified
    assert out["emails"][0]["breaches"][0]["name"] == "Adobe"
    found["names"] = ["Adobe", "Canva"]
    from app.hub.service import get_hub

    monday = local(TODAY + timedelta(days=2), 9, 30)
    [m] = asyncio.run(breach.push_messages(get_hub(), monday))
    assert m["title"] == "me@example.com was in the Canva breach"
    assert m["body"] == "2019. Leaked: email addresses, names, passwords, phone numbers. Change your password there, and anywhere you used the same one."
    assert asyncio.run(breach.push_messages(get_hub(), monday.replace(hour=11))) == []    # weekly
    assert breach.advice(["Phone numbers"]) == ["Expect scam texts and calls that seem to know you."]
