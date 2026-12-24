"""Fix it on SirisOS's own inbox cards (12.13).

SirisAI's cards get Fix it from SirisAI itself (its 4.37 app/hub/fixes.py); this does the same for the cards SirisOS
raises:

- **An app down or degraded** ("Engineering Archive is down: refused"): SirisAI tries the fix
  (POST /siris/hub/v1/fix): it checks the service the card names, restarts its container if it isn't answering, and
  looks for it at a new address. SirisOS then asks the app itself
  (NEXT_VERSION). Working: the card goes (until it breaks again). Not fixed: the card stays with what
  was tried, and Ask SirisAI.
- **SirisOS's backup failed or is old:** back up now (and copy it off the server). **The copy off the server is
  behind:** copy the newest again. **A backup failed its restore check:** make a new one and check it.
- **The server** (a disk filling up, a model spilling out of the GPU): Ask SirisAI, which looks with its tools and
  asks before anything risky.

Ask SirisAI answers with a question for SirisOS to open a chat with (`ask`); the card stays.
"""

from __future__ import annotations

import asyncio
from typing import Any

from app.hub import sirisai_api
from app.hub.service import Hub


RECHECK_AFTER_S = (0.0, 3.0, 6.0, 10.0)


def _action(id_: str, label: str, style: str = "primary", confirm: str | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {"id": id_, "label": label, "style": style}
    if confirm:
        out["confirm"] = confirm
    return out


def offer(item: dict[str, Any]) -> list[dict[str, Any]]:
    """The actions an own item gets (besides Dismiss)."""
    key = item["key"]
    if key.startswith("app:") and (key.endswith(":down") or key.endswith(":degraded")) and not key.startswith("app:sirisai:"):
        return [_action("fix", "Fix it", confirm=f"SirisAI checks what {item.get('app') or 'it'} needs, restarts it if it isn't answering, and says what it found.")]
    if key.startswith("backup:copy:"):
        return [_action("fix", "Copy it again")]
    if key.startswith("backup:check:"):
        return [_action("fix", "Make a new one and check it")]
    if key.startswith("backup:"):
        return [_action("fix", "Back up now")]
    if key.startswith("machine:"):
        return [_action("ask", "Ask SirisAI")]
    return []


def ask_prompt(item: dict[str, Any]) -> str:
    return (f"Something needs fixing: \"{item['title']}\". {(item.get('body') or '').strip()[:600]}\n\n"
            "Find out what's wrong with your tools and fix it; ask me before anything risky.")


async def run(hub: Hub, item: dict[str, Any], action: str) -> dict[str, Any]:
    """{fixed, message, steps, ask?}."""
    if action == "ask":
        return {"fixed": False, "message": "Opening a chat with SirisAI about this.", "steps": [], "ask": ask_prompt(item)}
    key = item["key"]
    if key.startswith("backup:"):
        return await asyncio.to_thread(_backup, key)
    try:
        out = await sirisai_api.post(hub, "/siris/hub/v1/fix", json={"title": item["title"], "body": item.get("body") or "", "app": item.get("app")},
                                     timeout=120.0)
    except sirisai_api.SirisAIError as exc:
        return {"fixed": False, "message": f"SirisAI couldn't try it: {exc}", "steps": [], "ask": ask_prompt(item)}
    if not isinstance(out, dict):
        return {"fixed": False, "message": "SirisAI is too old for Fix it (it needs 4.37).", "steps": [], "ask": ask_prompt(item)}
    result = {"fixed": bool(out.get("fixed")), "message": out.get("message") or "", "steps": out.get("steps") or [], "ask": out.get("ask")}
    if result["fixed"] and not await works(hub, key):
        name = item.get("app") or "It"
        return {"fixed": False, "message": f"{result['message']} But SirisOS checked again and {name} still isn't working.".strip(),
                "steps": [*result["steps"], "checked again: still not working"], "ask": ask_prompt(item)}
    return result


async def works(hub: Hub, key: str) -> bool:
    """NEXT_VERSION: "Did that work?" Ask the app itself, a few times as it starts up, before the card goes."""
    connector = hub.get(key.split(":")[1]) if key.startswith("app:") else None
    if connector is None:
        return True  # nothing SirisOS can ask: SirisAI's word for it
    for wait in RECHECK_AFTER_S:
        await asyncio.sleep(wait)
        if (await hub.status(connector, fresh=True)).get("state") == "ok":
            return True
    return False


def _backup(key: str) -> dict[str, Any]:
    from app.backup import service as backup

    try:
        if key.startswith("backup:copy:"):
            newest = backup.backups()
            if not newest:
                return {"fixed": False, "message": "There's no backup to copy yet.", "steps": []}
            copied = backup.copy_out(newest[0]["name"])
            if not copied:
                err = backup.status().get("copy") or {}
                return {"fixed": False, "message": f"The copy failed: {err.get('error') or 'the folder is not set up'}. Is the NAS mounted?", "steps": []}
            return {"fixed": True, "message": f"Copied {newest[0]['name']} to {copied['to']}.", "steps": [f"copied {newest[0]['name']}"]}
        made = backup.create("manual")
        steps = [f"made {made['name']}"]
        if key.startswith("backup:check:"):
            checked = backup.check(made["name"])
            if not checked.get("ok"):
                return {"fixed": False, "message": f"Made {made['name']}, but it didn't pass its check: {'; '.join(checked.get('problems') or [])[:300]}", "steps": steps}
            steps.append("it passed its restore check")
        copied = backup.copy_out(made["name"])
        if copied:
            steps.append("copied it off the server")
        return {"fixed": True, "message": f"Backed up: {made['name']}" + (", and copied off the server." if copied else "."), "steps": steps}
    except OSError as exc:
        return {"fixed": False, "message": f"The backup failed again: {exc}", "steps": []}
