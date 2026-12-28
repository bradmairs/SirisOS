"""5.3: network alerts: new devices, important ones offline, Trust and Block."""

from __future__ import annotations

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.entrypoint import app
from app.hub import service as hub_service
from app.hub.service import reset_hub
from app.netwatch import service
from app.push import actions
from tests.test_hub import AUTH, ENV

blocked: list[tuple[str, dict]] = []
renamed: list[tuple[str, str]] = []
refuse: list[httpx.Response] = []
NODES = [
    {"id": "aa:00", "name": "UCG Ultra", "kind": "gateway", "online": True},
    {"id": "bb:01", "name": "Synology NAS", "kind": "client", "online": True},
    {"id": "bb:02", "name": "Brad's iPhone", "kind": "client", "online": True},
]


def handler(request: httpx.Request) -> httpx.Response:
    if request.url.path.endswith("/block"):
        blocked.append((request.url.path, json.loads(request.content)))
        return httpx.Response(200, json={"id": request.url.path.split("/")[-2], "blocked": json.loads(request.content)["blocked"]})
    if request.url.path.endswith("/name"):
        if refuse:
            return refuse[0]
        node, name = request.url.path.split("/")[-2], json.loads(request.content)["name"]
        renamed.append((node, name))
        return httpx.Response(200, json={"id": node, "name": name})
    if request.url.path == "/siris/hub/v1/network":
        return httpx.Response(200, json={"configured": True, "guest_mode": False, "checked_at": "", "wan": None, "nodes": NODES})
    return httpx.Response(404)


@pytest.fixture
def client(monkeypatch, tmp_path):
    for env, name in (("SIRISOS_NETWATCH_PATH", "n.json"), ("SIRISOS_PUSH_ACTIONS_PATH", "used.json")):
        monkeypatch.setenv(env, str(tmp_path / name))
    monkeypatch.setattr(hub_service, "transport", httpx.MockTransport(handler))
    blocked.clear()
    renamed.clear()
    refuse.clear()
    reset_hub(ENV)
    return TestClient(app)


def test_baseline_then_new_devices_and_important_ones_offline(client):
    doc = service.load()
    assert service.observe(doc, NODES, 1000) == []  # the first look is the baseline
    newcomer = {"id": "cc:09", "name": "espressif", "kind": "client", "online": True, "wired": False}
    alerts = service.observe(doc, [*NODES, newcomer], 1100)
    assert [a["key"] for a in alerts] == ["net:new:cc:09"]
    assert alerts[0]["topic"] == "home" and [b["id"] for b in alerts[0]["actions"]] == ["trust", "block"]
    # The NAS goes, and the iPhone leaves the house: only the NAS matters, after 10 minutes.
    rest = [NODES[0], newcomer]
    assert service.observe(doc, rest, 1200) == []
    late = service.observe(doc, rest, 1200 + 600)
    assert [a["key"] for a in late] == ["net:offline:bb:01:1200"] and late[0]["title"] == "Synology NAS is offline"
    # Back again: the outage is over.
    service.observe(doc, [*NODES, newcomer], 1900)
    assert "bb:01" not in doc["missing_since"]


def test_checks_every_two_minutes_through_sirisai(client):
    hub = hub_service.get_hub()
    import asyncio

    assert asyncio.run(service.check(hub, now=10_000)) == []
    assert service.load()["baseline"] is True
    assert asyncio.run(service.check(hub, now=10_060)) == [] and service.load()["checked"] == 10_000


def test_view_trust_star_and_block(client):
    service.observe(doc := service.load(), NODES, 1000)
    service.observe(doc, [*NODES, {"id": "cc:09", "name": "espressif", "kind": "client"}], 1100)
    service.save(doc)
    devices = {d["id"]: d for d in client.get("/api/v1/netwatch", headers=AUTH).json()["devices"]}
    assert devices["cc:09"]["trusted"] is False and devices["bb:01"]["important"] is True and devices["bb:02"]["important"] is False
    assert next(iter(client.get("/api/v1/netwatch", headers=AUTH).json()["devices"]))["id"] == "cc:09"  # undecided first
    client.post("/api/v1/netwatch/bb:02/important", headers=AUTH, json={"important": True})
    r = client.post("/api/v1/netwatch/cc:09/block", headers=AUTH, json={"blocked": True})
    d = {x["id"]: x for x in r.json()["devices"]}
    assert d["cc:09"]["blocked"] and d["cc:09"]["trusted"] and d["bb:02"]["important"]
    assert blocked == [("/siris/hub/v1/network/cc:09/block", {"blocked": True})]
    assert client.post("/api/v1/netwatch/zz/trust", headers=AUTH).status_code == 404


def test_notification_buttons(client):
    service.observe(doc := service.load(), NODES, 1000)
    alert = service.observe(doc, [*NODES, {"id": "cc:09", "name": "espressif", "kind": "client"}], 1100)[0]
    service.save(doc)
    t = actions.sign(alert["target"], alert["actions"], alert["title"], alert["body"], alert["url"])
    r = client.post("/api/v1/push/act", json={"token": t, "action": "block"})
    assert r.status_code == 200 and r.json()["message"].startswith("Blocked.")
    assert blocked[-1] == ("/siris/hub/v1/network/cc:09/block", {"blocked": True})


def test_inventory_names_alerts_and_known_devices_stay_quiet(client, monkeypatch, tmp_path):
    """6.2: a label and room in the alerts; nothing new for a device UniFi already knows, or that SirisAI watches."""
    monkeypatch.setenv("SIRISOS_HOUSE_PATH", str(tmp_path / "house.json"))
    (tmp_path / "house.json").write_text(json.dumps({"placements": {"bb:01": {"room": "Study"}}}))
    doc = service.load()
    service.observe(doc, NODES, 1000)
    service.save(doc)
    r = client.patch("/api/v1/netwatch/bb:01", headers=AUTH, json={"label": "NAS", "owner": "Brad", "type": "server"})
    nas = next(d for d in r.json()["devices"] if d["id"] == "bb:01")
    assert (nas["name"], nas["owner"], nas["type"], nas["room"], nas["unifi_name"]) == ("NAS", "Brad", "server", "Study", "NAS")
    assert renamed == [("bb:01", "NAS")]  # NEXT_VERSION: it's the name in UniFi now, not only a label here
    doc = service.load()
    service.observe(doc, [NODES[0], {**NODES[1], "name": "NAS", "named": True}, NODES[2]], 1900)
    late = service.observe(doc, [NODES[0], NODES[2]], 2000, rooms={"bb:01": "Study"})
    late = service.observe(doc, [NODES[0], NODES[2]], 2700, rooms={"bb:01": "Study"})
    assert late[0]["title"] == "NAS (Study) is offline"
    # UniFi has a name for it, or has known it for days: not new.
    named = {"id": "cc:01", "name": "Lounge TV", "kind": "client", "named": True}
    old = {"id": "cc:02", "name": "tv-box", "kind": "client", "first_seen": 0}
    assert service.observe(doc, [*NODES, named, old], 200000) == []
    # SirisAI says it alerts on new devices itself: no second alert.
    fresh = {"id": "cc:03", "name": "espressif", "kind": "client", "first_seen": 199990}
    assert service.observe(doc, [*NODES, fresh], 200010, sirisai_alerts=True) == []
    another = {"id": "cc:04", "name": "esp", "kind": "client", "first_seen": 199990}
    assert [a["key"] for a in service.observe(doc, [*NODES, another], 200020)] == ["net:new:cc:04"]


def test_a_name_goes_to_unifi_or_nothing_is_saved(client):
    service.observe(doc := service.load(), NODES, 1000)
    service.observe(doc, [*NODES, {"id": "cc:09", "name": "espressif", "kind": "client"}], 1100)
    service.save(doc)

    def patch(node, **details):
        return client.patch(f"/api/v1/netwatch/{node}", headers=AUTH, json=details)

    refuse.append(httpx.Response(409, json={"detail": "UniFi won't let SirisAI rename devices"}))
    r = patch("cc:09", label="Porch light", owner="Brad")
    assert r.status_code == 409 and "won't let SirisAI" in r.json()["detail"]
    assert "owner" not in service.load()["known"]["cc:09"] and not service.load()["known"]["cc:09"]["trusted"]
    refuse[:] = [httpx.Response(404, json={"detail": "Not Found"})]  # a SirisAI from before it could
    assert "needs updating" in patch("cc:09", label="Porch light").json()["detail"]
    refuse.clear()
    d = {x["id"]: x for x in patch("cc:09", label=" Porch  light ", owner="Brad").json()["devices"]}["cc:09"]
    assert (d["name"], d["unifi_name"], d["owner"], d["trusted"]) == ("Porch light", "Porch light", "Brad", True)
    # The same name again, or only whose it is: UniFi isn't asked.
    patch("cc:09", label="Porch light", type="Light")
    patch("cc:09", label="", owner="Sam")
    assert renamed == [("cc:09", "Porch light")]
    # The gateway isn't a client: its label stays SirisOS's own.
    gateway = next(x for x in patch("aa:00", label="Router").json()["devices"] if x["id"] == "aa:00")
    assert (gateway["name"], gateway["unifi_name"]) == ("Router", "UCG Ultra") and len(renamed) == 1


def test_a_device_named_in_unifi_since_is_no_longer_asked_about(client):
    service.observe(doc := service.load(), NODES, 1000)
    new = {"id": "cc:09", "name": "espressif", "kind": "client"}
    service.observe(doc, [*NODES, new], 1100)
    assert not doc["known"]["cc:09"]["trusted"]
    service.observe(doc, [*NODES, {**new, "name": "Porch light", "named": True}], 1200)
    assert doc["known"]["cc:09"]["trusted"] and doc["known"]["cc:09"]["name"] == "Porch light"
