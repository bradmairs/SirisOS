"""12.45: web push and the iPhone app's notifications are switched on and off separately, so they don't double up."""

from __future__ import annotations

import asyncio

from app.push import notifier, smart, store, webpush
from tests.test_apple_contract import AUTH, client  # noqa: F401 - the fixture


def test_web_push_and_the_app_are_switched_separately(client, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setenv("SIRISOS_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("SIRISOS_PUSH_SUBSCRIPTIONS_PATH", str(tmp_path / "subs.json"))
    sent: list[str] = []

    async def fake_send(client, sub, payload, urgency="normal"):
        sent.append(sub["label"])

    monkeypatch.setattr(webpush, "send", fake_send)
    keys = store.Keys(p256dh="p" * 20, auth="a" * 10)
    store.upsert(store.Subscription(endpoint="https://web.push.apple.com/iphone", keys=keys, label="iPhone"))
    store.upsert(store.Subscription(endpoint="https://fcm.googleapis.com/pc", keys=keys, label="Windows PC"))
    code = client.post("/api/v1/devices/pair", headers=AUTH).json()["code"]
    claim = client.post("/api/v1/devices/claim", json={"code": code, "name": "iPhone", "platform": "ios", "app_version": "0.15.0"}).json()
    bearer = {"Authorization": f"Bearer {claim['access_token']}"}
    client.put("/api/v1/push/app", headers=bearer, json={"label": "iPhone"})

    def send(key: str) -> int:
        sent.clear()
        return asyncio.run(notifier.deliver([notifier.message(key, "inbox", "Hello", urgency="high")]))

    assert client.get("/api/v1/push/smart", headers=AUTH).json()["channels"] == {"web": True, "app": True}
    assert send("inbox:1") == 2 and sent == ["Windows PC"]  # the app has the iPhone; the PC's browser keeps its own

    on = client.put("/api/v1/push/smart/channels", headers=AUTH, json={"web": False}).json()
    assert on["channels"] == {"web": False, "app": True}
    assert send("inbox:2") == 1 and sent == []  # only the app

    client.put("/api/v1/push/smart/channels", headers=AUTH, json={"web": True, "app": False})
    assert send("inbox:3") == 2 and sorted(sent) == ["Windows PC", "iPhone"]  # the iPhone's web app gets them again
    assert client.get("/api/v1/push/app", headers=bearer).json()["registered"]  # the app stays registered while off

    client.put("/api/v1/push/smart/channels", headers=AUTH, json={"web": False})
    assert send("inbox:4") == 0 and smart.channels() == {"web": False, "app": False}


def test_sirisais_bedtime_nudges_are_never_held_as_asleep():
    """12.45 (SirisAI 4.50): lights out and the go-to-bed follow-ups come after bedtime on purpose."""
    base = {"origin": "sirisai", "source": "health", "severity": "attention", "body": "Still up? Bed.", "actions": [{"id": "going_now", "label": "Going now"}]}
    msgs = notifier.inbox_messages([{**base, "id": "ai:7", "title": "Still up?"}, {**base, "id": "ai:8", "title": "Lights out"},
                                    {**base, "id": "ai:9", "title": "Your weight is up", "source": "health"}])
    assert [m["key"] for m in msgs] == ["sirisai-bedtime:ai:7", "sirisai-bedtime:ai:8", "inbox:ai:9"]
    assert smart.kind(msgs[0]["key"]).startswith(smart.EXPLICIT) and not smart.kind(msgs[2]["key"]).startswith(smart.EXPLICIT)
    assert msgs[0]["url"] == "/health?view=sleep" and msgs[0]["target"] == "inbox:ai:7" and msgs[0]["actions"]
    assert smart.tag(msgs[0]) == smart.tag(msgs[1])  # each new one replaces the last on the lock screen
