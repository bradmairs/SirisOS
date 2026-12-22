"""How rested do you feel, from a notification (NEXT_VERSION).

Home asks it each morning; this asks on the phone, once, with the five answers as buttons, so there's nothing to open.
It waits until last night's sleep has come in (you're up), or 9 am when no sleep was recorded, and isn't sent once
you've answered or seen the question on Home. The answer goes to SirisAI, exactly like the tap on Home.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

KEY = "rested"
FROM_HOUR = 4
UNTIL_HOUR = 14  # as Home's question
WITHOUT_SLEEP_HOUR = 9
# iPhone shows the first few buttons on a held notification; a tap opens all five.
ANSWERS = [("rested-5", "Great"), ("rested-4", "Rested"), ("rested-3", "OK"), ("rested-2", "Tired"), ("rested-1", "Exhausted")]
_answered: str | None = None  # the last day seen answered, so SirisAI isn't asked again every minute


def buttons() -> list[dict[str, str]]:
    return [{"id": i, "title": t} for i, t in ANSWERS]


async def push_message(hub: Any, now: datetime) -> list[dict[str, Any]]:
    global _answered
    day = now.date().isoformat()
    key = f"{KEY}:{day}"
    if not FROM_HOUR <= now.hour < UNTIL_HOUR or _answered == day:
        return []
    from app.push import smart, store
    from app.push.notifier import message

    if key in store.sent():
        return []
    slept = (await smart.context(hub, now)).get("slept")
    if not slept and now.hour < WITHOUT_SLEEP_HOUR:
        return []
    from app.health.api import rested_today

    today = await rested_today(hub)
    if today["today"] is not None:
        _answered = day
    if not today["available"] or today["today"] is not None:
        return []
    return [message(key, "nudges", "How rested do you feel?", "Hold for the buttons, or tap to answer.", "/health?view=sleep",
                    target=f"{KEY}:{day}", actions=buttons())]


async def answer(hub: Any, day: str, action: str) -> str:
    from app.health.api import _send

    rating = int(action.removeprefix("rested-"))
    got = await _send(hub, "POST", "/siris/hub/v1/health/rested", {"rating": rating, "date": day})
    return f"{dict(ANSWERS)[action]}: {got.get('pct', rating * 20)}% rested. Saved."
