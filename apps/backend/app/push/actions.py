"""Buttons on phone notifications (3.8): Done, In an hour, Snooze, Approve...

The service worker that shows a notification can't sign in, so each
actionable notification carries a signed token naming the one thing it may
act on (a task or an inbox item) and the buttons it may press. A token works
once and runs out after two days. The push payload is end-to-end encrypted
to the device, so only that phone ever sees it.

The iPhone app shows them on the notification itself. A browser on an iPhone shows none, so tapping an actionable one
there opens `/act?t=<token>`: the same buttons, full screen, before signing in.

12.89.0: a button can take typed text (`input`: its placeholder and the send button's name), like the odometer
reading or a reply to SirisAI. Those also need a sign-in, which the app has: the token alone isn't enough, and the
iPhone asks to be unlocked first. Only apps that say they can (PUT /push/app `replies`) are sent them.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from datetime import datetime, timedelta
from typing import Any

from app.services import json_store
from app.secrets_config import jwt_secret

TTL_SECONDS = 48 * 3600
MAX_USED = 1000

TITLES = {"done": "Done", "later": "In an hour", "snooze": "Snooze 3 h", "dismiss": "Dismiss"}


REPLY: dict[str, Any] = {"id": "reply", "title": "Reply", "input": {"placeholder": "Reply to SirisAI", "button": "Send"}}
MAX_TEXT = 2000


class BadToken(Exception):
    pass


def _key() -> bytes:
    secret = jwt_secret()
    return hashlib.sha256(f"sirisos-push-actions:{secret}".encode()).digest()


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def shown(action: dict[str, Any]) -> dict[str, Any]:
    """A button as the phone gets it."""
    return {"action": action["id"], "title": action["title"], **({"input": action["input"]} if action.get("input") else {})}


def typed(payload: dict[str, Any], action: str) -> bool:
    return any(a["id"] == action and a.get("input") for a in payload.get("a") or [])


def known() -> list[list[dict[str, Any]]]:
    """The sets of buttons SirisOS sends, so the app has them ready before one first comes (iOS wants them registered
    beforehand). An inbox item can have its own; the app learns those from its queue."""
    from app.health import morning
    from app.tax.odometer import KM

    def b(ident: str, title: str) -> dict[str, Any]:
        return {"id": ident, "title": title}

    done, pause = b("done", "Done"), b("pause", "Pause the timer")
    snooze, dismiss = b("snooze", TITLES["snooze"]), b("dismiss", TITLES["dismiss"])
    outcome = {"id": "outcome", "title": "Answer", "input": {"placeholder": "How it turned out", "button": "Save"}}
    sets = [[done], for_task(""), [snooze, dismiss], [done, snooze], [snooze, dismiss, REPLY], [done, snooze, REPLY], [REPLY],
            [KM, b("not", "Not driving")], [KM], [b("keep", "Keep going"), b("stop", "Stop")], [pause], [outcome, b("later", "Next week")],
            [b("keeping", "Keeping it"), b("returned", "Returned")], [b("done", "Watered"), b("snooze", "Soil's still damp")], [b("done", "Watered")], [b("done", "Tick it")], [done, b("snooze", "Next week")], [b("done", "Already have")],
            [b("trust", "It's mine"), b("block", "Block it")], morning.buttons()]
    return [[shown(a) for a in s] for s in sets]


def sign(target: str, actions: list[dict[str, Any]], title: str, body: str, url: str, now: float | None = None) -> str:
    """`actions` are [{id, title}]; `target` is task:<id> or inbox:<id>."""
    payload = {"t": target, "a": actions, "ti": title[:200], "b": body[:300], "u": url,
               "e": int((now or time.time()) + TTL_SECONDS), "n": secrets.token_urlsafe(9)}
    raw = _b64(json.dumps(payload, separators=(",", ":")).encode())
    return f"{raw}.{_b64(hmac.new(_key(), raw.encode(), hashlib.sha256).digest()[:24])}"


def verify(token: str, now: float | None = None) -> dict[str, Any]:
    raw, _, mac = token.partition(".")
    try:
        good = hmac.compare_digest(_unb64(mac), hmac.new(_key(), raw.encode(), hashlib.sha256).digest()[:24])
        payload = json.loads(_unb64(raw)) if good else None
    except (ValueError, TypeError):
        payload = None
    if not isinstance(payload, dict):
        raise BadToken("This notification's buttons aren't valid.")
    if payload.get("e", 0) < (now or time.time()):
        raise BadToken("This notification is more than two days old. Open SirisOS to act on it.")
    return payload


def _used_path():
    return json_store.data_path("SIRISOS_PUSH_ACTIONS_PATH", "push-actions.json")


def used(nonce: str) -> str | None:
    """What was pressed on this notification already, if anything."""
    value = json_store.read(_used_path(), {})
    entry = value.get(nonce) if isinstance(value, dict) else None
    return entry.get("action") if isinstance(entry, dict) else None


def mark_used(nonce: str, action: str, expires: int) -> None:
    value = json_store.read(_used_path(), {})
    value = {k: v for k, v in (value.items() if isinstance(value, dict) else []) if isinstance(v, dict) and v.get("e", 0) > time.time()}
    value[nonce] = {"action": action, "e": expires}
    json_store.write(_used_path(), dict(list(value.items())[-MAX_USED:]))


def for_task(task_id: str) -> list[dict[str, Any]]:
    return [{"id": "done", "title": TITLES["done"]}, {"id": "later", "title": TITLES["later"]}]


def for_inbox(item: dict[str, Any]) -> list[dict[str, Any]]:
    """An inbox item's own safe actions (no confirm, not danger), then snooze; two at most. SirisAI's can be answered too."""
    own = [{"id": a["id"], "title": a.get("label") or a["id"]} for a in item.get("actions") or []
           if isinstance(a, dict) and a.get("id") and not a.get("confirm") and a.get("style") != "danger" and a["id"] != "dismiss"]
    return (own + [{"id": "snooze", "title": TITLES["snooze"]}, {"id": "dismiss", "title": TITLES["dismiss"]}])[:2] + ([REPLY] if item.get("origin") == "sirisai" else [])


async def perform(hub, payload: dict[str, Any], action: str, now: datetime | None = None, pin: str | None = None,
                  text: str | None = None) -> str:
    """Run one button; returns what happened, in words."""
    if action not in {a["id"] for a in payload.get("a") or []}:
        raise BadToken("That button isn't on this notification.")
    text = (text or "").strip()[:MAX_TEXT]
    if typed(payload, action) and not text:
        raise ValueError("Type something first.")
    if action == REPLY["id"]:
        return reply(hub, payload, text)
    kind, _, ref = str(payload.get("t")).partition(":")
    if kind == "task":
        from app.tasks import service as tasks

        try:
            if action == "done":
                result = await tasks.complete(hub, ref)
                return f"Next one {result['next_due']}." if result.get("action") == "repeated" else "Done."
            if action == "later":
                return later(ref, now)
        except tasks.NotFound as exc:
            raise LookupError(ref) from exc
    if kind == "inbox":
        from app.attention import api as inbox
        from app.attention import service as attention
        from app.brief.service import zone

        if action == "snooze":
            attention.snooze(ref, (now or datetime.now(zone())) + timedelta(hours=3))
            return "Snoozed for 3 hours."
        await inbox.act(ref, inbox.ActRequest(action=action, pin=pin), hub)
        return "Dismissed." if action == "dismiss" else f"{next((a['title'] for a in payload['a'] if a['id'] == action), action)}: done."
    if kind == "homejob":
        from app.maintenance import service as maintenance
        from app.tasks import service as tasks

        try:
            if action == "done":
                job = maintenance.done(ref, tasks.today())
                return f"Done. Next one in {job.every_days} days."
            if action == "snooze":
                job = maintenance.snooze(ref, tasks.today())
                return f"Moved to {job.snoozed_until}."
        except LookupError as exc:
            raise LookupError(ref) from exc
    if kind == "plants":  # the plants named on it
        from app.plants import service as plants
        from app.tasks import service as tasks

        ids = ref.split(",")
        if action == "done":
            return f"Watered: {plants.names(plants.water(ids, tasks.today()))}."
        if action == "snooze":
            plants.still_damp(ids, tasks.today())
            return f"Left for {plants.STILL_DAMP_DAYS} days."
    if kind == "rested":  # 12.75.0: the morning question, answered from the notification
        from app.health import morning

        return await morning.answer(hub, ref, action)
    if kind == "netdev":
        from app.netwatch import service as netwatch

        if action == "trust":
            try:
                netwatch.trust(ref)
            except LookupError as exc:
                raise LookupError(ref) from exc
            return "Marked as yours. SirisOS won't ask about it again."
        if action == "block":
            await netwatch.set_blocked(hub, ref, True)
            return "Blocked. Unblock it on the Smart home page if that was a mistake."
    said = await _more(hub, kind, ref, action, text, now)
    if said is not None:
        return said
    raise BadToken("SirisOS doesn't know what this notification is for.")


async def _more(hub, kind: str, ref: str, action: str, text: str, now: datetime | None) -> str | None:
    """12.89.0's buttons."""
    from app.brief.service import zone

    at = (now or datetime.now(zone())).astimezone(zone())
    if kind == "odometer":
        from app.tax import odometer

        which, _, day = ref.partition(":")
        if action == "not":
            odometer.not_driving(day)
            return "Not driving today. SirisOS won't ask."
        km = number(text)
        if which == "start":
            odometer.start({"km": km, "date": day}, at.date())
            return f"Started at {km:,.0f} km. SirisOS asks again when you're home."
        trip = odometer.finish({"km": km})
        return f"Logged: {trip['end_km'] - trip['start_km']:,.0f} km."
    if kind == "habits":
        from app.mind import service as mind

        day, _, ids = ref.partition(":")
        if "," in ids:  # NEXT_VERSION: sent before the update, when one press ticked every habit on it
            raise ValueError("Nothing was ticked. Open SirisOS to tick each habit you did.")
        if mind.mark_habit(ids, True, day) is None:  # removed since
            raise LookupError(ids)
        return "Ticked."
    if kind == "tracker":
        from app.work import tracker

        running = tracker.running()
        if running is None or running.get("started") != ref:  # stopped, or something else since
            raise LookupError(ref)
        if action == "keep":
            tracker.keep(at)
            return f"Still on {running['what']}."
        if action == "stop":
            tracker.stop(at)
            return "Stopped."
        tracker.pause(at)
        return "Paused. Carry on in Work when you're back."
    if kind == "travel":
        from app.travel import service as travel

        if travel.change(ref, {"ooo_done": True}) is None:
            raise LookupError(ref)
        return "Ticked off. Have a good trip."
    if kind == "decision":
        from app.smart import memories

        if action == "later":
            memories.later(ref, at.date())
            return "SirisOS will ask again in a week."
        return (await memories.answer(hub, ref, text, at.date()))["text"]
    if kind == "catchup":
        from app.routines import catchups

        await catchups.caught_up(hub, int(ref), at.date())
        return "Noted: caught up today."
    if kind == "returns":
        from app.everyday import returns

        returns.change(ref, state=action)
        return "Keeping it." if action == "keeping" else "Marked as returned."
    if kind == "garden":
        from app.outdoors import garden

        garden.watered(at.date())
        return "Watered."
    return None


def number(text: str) -> float:
    """A reading as typed: "84,210 km" is 84210."""
    cleaned = text.lower().removesuffix("km").replace(",", "").replace(" ", "")
    try:
        value = float(cleaned)
    except ValueError:
        raise ValueError("That isn't a number. Type the reading, like 84210.") from None
    if not 0 < value < 10_000_000:
        raise ValueError("That reading doesn't look right.")
    return value


def reply(hub, payload: dict[str, Any], text: str) -> str:
    """Typed to SirisAI from the notification, with what it was about. The answer comes back as a notification of its
    own, since it can take longer than iOS gives a button. Anything needing a confirmation still waits for you in the app."""
    import asyncio

    from app.assist import asklater

    kind, _, ref = str(payload.get("t")).partition(":")
    card = None if kind == "chat" else {"id": int(ref.rsplit(":", 1)[-1]) if kind == "inbox" and ref.rsplit(":", 1)[-1].isdigit() else None,
                                        "title": payload.get("ti") or "", "body": payload.get("b") or "", "app": "SirisAI"}
    task = asyncio.create_task(asklater.answer(hub, text, ref if kind == "chat" else None, datetime.now().isoformat(), card))  # noqa: DTZ005
    _asking.add(task)
    task.add_done_callback(_asking.discard)
    return "Asked. SirisAI's answer comes as a notification."


_asking: set[Any] = set()  # held, so a reply isn't dropped half way


def later(task_id: str, now: datetime | None = None) -> str:
    """Move a SirisOS task an hour on, so it notifies again then."""
    from app.brief.service import zone
    from app.tasks import service as tasks
    from app.tasks import store

    at = ((now or datetime.now(zone())).astimezone(zone()) + timedelta(hours=1)).replace(second=0, microsecond=0)
    doc = store.load()
    t = tasks._own(doc, task_id)
    t.due, t.time, t.reminded_for = at.date().isoformat(), at.strftime("%H:%M"), None
    store.save(doc)
    return f"Moved to {at:%H:%M}."
