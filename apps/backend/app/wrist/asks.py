"""A question from the Watch: SirisAI works on it here while the Watch comes back for the answer.

The Watch reaches SirisOS through the iPhone, and iOS gives the iPhone app only a few seconds at a time in the background.
So a question is handed over at once under the Watch's own id, and the answer is collected by short waits. Asking again with
the same id (the first reply got lost) never asks SirisAI twice.

What needs Brad's OK stays here too: the Watch is shown it in words, and sends back only "yes" for that question (with
SirisAI's PIN when it asks for one), never the action itself. A PIN is passed on for that one try and never kept. A server's
sudo password isn't asked for on the Watch: that's for the app.
"""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass, field
from typing import Any

from app import quiet
from app.hub import sirisai_api
from app.hub.service import Hub

WAIT = 15.0  # seconds one request waits for the answer
KEEP = 30 * 60.0
MOST = 20
TOO_LONG = 700  # an action longer than this can't be read on a Watch, so it's approved in the app
UNSURE = "SirisAI didn't say whether that went through. Check in SirisOS before you try again."
IN_APP = "That needs your OK. I've left it in SirisOS for you to confirm."


@dataclass
class Ask:
    id: str
    conversation: str | None = None
    say: str = ""
    error: str = ""
    pending: dict[str, Any] | None = None  # SirisAI's call, waiting for a yes
    planner: bool = False
    needs: str | None = None  # "pin"
    note: str = ""
    task: asyncio.Task[None] | None = None
    at: float = field(default_factory=time.monotonic)

    @property
    def busy(self) -> bool:
        return self.task is not None and not self.task.done()


_asks: dict[str, Ask] = {}


def _tidy() -> None:
    now = time.monotonic()
    for key in [k for k, a in _asks.items() if not a.busy and now - a.at > KEEP]:
        del _asks[key]
    for key in [k for k, a in _asks.items() if not a.busy][: max(0, len(_asks) - MOST)]:
        del _asks[key]


def details(call: dict[str, Any]) -> str:
    """What a yes would do, all of it: SirisAI's own words when it has them, then the call's details."""
    def plain(v: Any) -> str:
        return v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)

    lines = [f"{str(k).replace('_', ' ').capitalize()}: {plain(v)}" for k, v in (call.get("arguments") or {}).items()]
    return "\n".join([*([str(call["description"])] if call.get("description") else []), *lines])


def _take(a: Ask, out: dict[str, Any]) -> None:
    a.conversation = out.get("conversation_id") or a.conversation
    a.planner = bool(out.get("used_planner"))
    a.say = str(out.get("response") or "").strip()
    call = out.get("confirmation_required")
    if isinstance(call, dict) and call.get("name") and len(details(call)) <= TOO_LONG:
        a.pending = call
    elif call:
        a.say = f"{a.say} {IN_APP}".strip()
    elif not a.say:
        a.say = "Done."


def _start(a: Ask, work) -> None:
    a.at = time.monotonic()
    a.task = asyncio.create_task(work)


async def _ask(a: Ask, hub: Hub, text: str) -> None:
    try:
        body = {"prompt": text, **({"conversation_id": a.conversation} if a.conversation else {})}
        _take(a, await sirisai_api.post(hub, "/siris/chat", json=body, timeout=180.0) or {})
    except sirisai_api.SirisAIError as exc:
        a.error = str(exc)
    except Exception:  # noqa: BLE001 - the Watch is waiting: say something rather than nothing
        quiet.note()
        a.error = "SirisAI couldn't answer that."


async def _confirm(a: Ask, hub: Hub, call: dict[str, Any], pin: str | None) -> None:
    body = {"conversation_id": a.conversation, "tool_name": call["name"], "arguments": call.get("arguments") or {}, "use_planner": a.planner}
    try:
        _take(a, await sirisai_api.post(hub, "/siris/chat/confirm", json=sirisai_api.with_secrets(body, pin, None), timeout=180.0) or {})
    except sirisai_api.SirisAIError as exc:
        said = str(exc).removeprefix("SirisAI: ")
        if said.startswith("pin_required"):
            a.pending, a.needs, a.note = call, "pin", "SirisAI needs your approval PIN."
        elif said.startswith("Wrong PIN"):
            a.pending, a.needs, a.note = call, "pin", said
        elif said.startswith("sudo_"):
            a.say = "That needs a server's password. Approve it in SirisOS on your iPhone."
        elif "unreachable" in said:  # it may have gone through before the line dropped
            a.error = UNSURE
        else:
            a.error = said
    except Exception:  # noqa: BLE001
        quiet.note()
        a.error = UNSURE


def ask(hub: Hub, key: str, text: str, conversation: str | None) -> Ask:
    _tidy()
    if key not in _asks:
        _asks[key] = Ask(key, conversation)
        _start(_asks[key], _ask(_asks[key], hub, text))
    return _asks[key]


def get(key: str) -> Ask | None:
    return _asks.get(key)


def answer(hub: Hub, a: Ask, yes: bool, pin: str | None) -> None:
    """Yes or no to what it's waiting on. A second tap, or a yes to nothing, does nothing."""
    call, a.pending = a.pending, None
    if call is None or a.busy:
        return
    a.needs, a.note, a.say, a.error = None, "", "", ""
    if yes:
        _start(a, _confirm(a, hub, call, pin))
    else:
        a.say = "Okay, it wasn't run."


async def state(a: Ask) -> dict[str, Any]:
    """Where it's up to, after waiting a little for the answer."""
    if a.task is not None and a.busy:
        await asyncio.wait({a.task}, timeout=WAIT)
    done = not a.busy
    return {"id": a.id, "done": done, "conversation_id": a.conversation, "say": a.say if done else "", "error": (a.error or None) if done else None,
            "confirm": {"title": str(a.pending["name"]).replace("_", " ").capitalize(), "details": details(a.pending),
                        "needs": a.needs, "note": a.note} if done and a.pending else None}
