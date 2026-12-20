"""12.55: the iPhone app's notifications took over from web push, with Apple's key added in SirisOS and a real test."""

from __future__ import annotations

import asyncio
import stat
from typing import Any

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from app.attention import service as attention
from app.push import apns, notifier, smart, store, webpush
from app.setup import service as setup
from tests.test_apple_contract import AUTH, client  # noqa: F401 - the fixture

TOKEN = "ab" * 32


def p8(curve: Any = None) -> str:
    key = ec.generate_private_key(curve or ec.SECP256R1())
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("SIRISOS_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("SIRISOS_PUSH_SUBSCRIPTIONS_PATH", str(tmp_path / "subs.json"))
    for name in ("SIRISOS_APNS_KEY_ID", "SIRISOS_APNS_TEAM_ID"):
        monkeypatch.delenv(name, raising=False)
    apns.reset()
    yield tmp_path
    apns.reset()


def phone(client) -> dict[str, str]:  # noqa: F811
    code = client.post("/api/v1/devices/pair", headers=AUTH).json()["code"]
    claim = client.post("/api/v1/devices/claim", json={"code": code, "name": "iPhone", "platform": "ios", "app_version": "0.20.0"}).json()
    return {"Authorization": f"Bearer {claim['access_token']}"}


def apple(monkeypatch, answer) -> list[str]:
    asked: list[str] = []

    def client_for(env: str) -> httpx.Client:
        def handle(request: httpx.Request) -> httpx.Response:
            asked.append(env)
            return answer(env)
        return httpx.Client(base_url=apns.HOSTS[env], transport=httpx.MockTransport(handle))

    monkeypatch.setattr(apns, "_client", client_for)
    return asked


def test_browsers_stop_once_an_iphone_has_the_apps_notifications(client, data, monkeypatch):  # noqa: F811
    sent: list[str] = []

    async def fake_send(client, sub, payload, urgency="normal"):
        sent.append(sub["label"])

    monkeypatch.setattr(webpush, "send", fake_send)
    keys = store.Keys(p256dh="p" * 20, auth="a" * 10)
    store.upsert(store.Subscription(endpoint="https://web.push.apple.com/iphone", keys=keys, label="iPhone"))
    store.upsert(store.Subscription(endpoint="https://fcm.googleapis.com/pc", keys=keys, label="Windows PC"))
    # switched off under 12.45's channels: that no longer counts
    smart.save({**smart.load(), "channels": {"web": False, "app": False}})

    def send(key: str) -> int:
        sent.clear()
        return asyncio.run(notifier.deliver([notifier.message(key, "inbox", "Hello", urgency="high")]))

    assert send("inbox:1") == 2 and sorted(sent) == ["Windows PC", "iPhone"]  # no iPhone app yet: nobody is left with none
    bearer = phone(client)
    client.put("/api/v1/push/app", headers=bearer, json={"label": "iPhone"})
    assert send("inbox:2") == 1 and sent == []  # only the app
    items = client.get("/api/v1/push/app/collect?after=0", headers=bearer).json()["items"]
    assert [i["key"] for i in items] == ["inbox:2"]
    client.delete("/api/v1/push/app", headers=bearer)
    assert send("inbox:3") == 2


def test_the_key_is_added_in_sirisos_and_never_given_back(client, data):  # noqa: F811
    put = lambda **body: client.put("/api/v1/push/phones/key", headers=AUTH, json=body)  # noqa: E731
    good = p8()
    assert client.get("/api/v1/push/phones", headers=AUTH).json()["key"]["missing"] == ["the Key ID", "the Team ID", "the .p8 key file"]
    for body, says in (({"p8": good, "key_id": "short", "team_id": "TEAM123456"}, "Key ID"), ({"p8": good, "key_id": "KEY1234567", "team_id": "x"}, "Team ID"),
                       ({"p8": "x" * 80, "key_id": "KEY1234567", "team_id": "TEAM123456"}, ".p8"),
                       ({"p8": p8(ec.SECP384R1()), "key_id": "KEY1234567", "team_id": "TEAM123456"}, "different kind")):
        r = put(**body)
        assert r.status_code == 422 and says in r.json()["detail"]
    assert not apns.configured()
    r = put(p8=good, key_id=" key1234567 ", team_id="TEAM123456")
    assert r.json()["key"]["on"] is True and "PRIVATE" not in r.text and "KEY1234567" not in r.text
    assert stat.S_IMODE((data / "apns-key.p8").stat().st_mode) == 0o600
    assert client.put("/api/v1/push/phones/key", json={"p8": good, "key_id": "KEY1234567", "team_id": "TEAM123456"}).status_code == 401


def test_a_test_says_how_it_went_and_finds_apples_right_service(client, data, monkeypatch):  # noqa: F811
    bearer = phone(client)
    assert setup.push()[0]["state"] == "off"
    client.put("/api/v1/push/app", headers=bearer, json={"label": "Brad's iPhone", "apns": TOKEN, "apns_env": "production"})
    r = client.post("/api/v1/push/app/test", headers=bearer).json()
    assert r["sent"] and not r["instant"] and "Add Apple's push key" in r["detail"] and setup.push()[0]["state"] == "problem"

    apns.save_key(p8(), "KEY1234567", "TEAM123456")
    # a build from Xcode that says production: Apple knows the token in the sandbox only
    asked = apple(monkeypatch, lambda env: httpx.Response(200) if env == "sandbox" else httpx.Response(400, json={"reason": "BadDeviceToken"}))
    [p] = client.get("/api/v1/push/phones", headers=AUTH).json()["phones"]
    r = client.post(f"/api/v1/push/phones/{p['device']}/test", headers=AUTH).json()
    assert r["instant"] and r["phones"][0]["last_ok"] and asked == ["production", "sandbox"]
    assert client.post("/api/v1/push/app/test", headers=bearer).json()["instant"] and asked[2:] == ["sandbox"]  # remembered
    assert setup.push()[0]["state"] == "on" and attention.push_items() == []

    # Apple turns the key down: the inbox and the checklist say so, in words
    apple(monkeypatch, lambda env: httpx.Response(403, json={"reason": "InvalidProviderToken"}))
    r = client.post("/api/v1/push/app/test", headers=bearer).json()
    assert not r["sent"] and "check the Key ID and Team ID" in r["detail"]
    [item] = attention.push_items()
    assert item["title"] == "Notifications aren't reaching Brad's iPhone" and setup.push()[0]["state"] == "problem"

    # neither service knows the token: it's dropped until the app sends a new one
    apple(monkeypatch, lambda env: httpx.Response(400, json={"reason": "BadDeviceToken"}))
    client.post("/api/v1/push/app/test", headers=bearer)
    assert client.get("/api/v1/push/app", headers=bearer).json()["instant"] is False
    client.put("/api/v1/push/app", headers=bearer, json={"label": "Brad's iPhone", "apns": "cd" * 32})
    assert client.get("/api/v1/push/app", headers=bearer).json()["instant"] is True and attention.push_items() == []
    assert client.post("/api/v1/push/phones/nope/test", headers=AUTH).json()["sent"] is False


def test_a_damaged_key_never_stops_the_queue(client, data):  # noqa: F811
    bearer = phone(client)
    apns.save_key(p8(), "KEY1234567", "TEAM123456")
    (data / "apns-key.p8").write_text("not a key")
    client.put("/api/v1/push/app", headers=bearer, json={"apns": TOKEN})
    assert asyncio.run(notifier.deliver([notifier.message("inbox:1", "inbox", "Hello")])) == 1
    assert len(client.get("/api/v1/push/app/collect?after=0", headers=bearer).json()["items"]) == 1


def test_sirisais_bedtime_nudges_are_never_held_as_asleep():
    """12.45 (SirisAI 4.50): lights out and the go-to-bed follow-ups come after bedtime on purpose."""
    base = {"origin": "sirisai", "source": "health", "severity": "attention", "body": "Still up? Bed.", "actions": [{"id": "going_now", "label": "Going now"}]}
    msgs = notifier.inbox_messages([{**base, "id": "ai:7", "title": "Still up?"}, {**base, "id": "ai:8", "title": "Lights out"},
                                    {**base, "id": "ai:9", "title": "Your weight is up", "source": "health"}])
    assert [m["key"] for m in msgs] == ["sirisai-bedtime:ai:7", "sirisai-bedtime:ai:8", "inbox:ai:9"]
    assert smart.kind(msgs[0]["key"]).startswith(smart.EXPLICIT) and not smart.kind(msgs[2]["key"]).startswith(smart.EXPLICIT)
    assert msgs[0]["url"] == "/health?view=sleep" and msgs[0]["target"] == "inbox:ai:7" and msgs[0]["actions"]
    assert smart.tag(msgs[0]) == smart.tag(msgs[1])  # each new one replaces the last on the lock screen
