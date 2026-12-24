"""Done for you (12.14): everything SirisAI and SirisOS did on their own this week, in plain words, in one place.

- **SirisAI** (its 4.38 /done-for-you): restarts, services found at a new address, scenes and protocols run on their
  own, reminders sent, memories kept, Fix it trying a fix by itself. An action from the last two hours can be undone
  (SirisAI's undo window).
- **SirisOS**: changes it made itself (a repeating task rolled on, anything SirisAI changed through SirisOS), from the
  change history, each with **Undo**; and what its own jobs did: the nightly backup, the plugs turned off overnight
  and back on (logged here as they happen).
- **What Fix it has learned** ("Ollama: restarted ollama"), from SirisAI.

A page, opened from Status and from the menu ("Done for you").
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from app import quiet
from app.hub import sirisai_api
from app.services import json_store

KEEP = 400


def _path():
    return json_store.data_path("SIRISOS_DONE_PATH", "done-for-you.json")


def log(what: str, why: str = "", area: str = "sirisos") -> None:
    """Something SirisOS did on its own (never stops what it did)."""
    try:
        doc = json_store.read(_path(), {}) or {}
        rows = list(doc.get("items") or [])
        rows.append({"time": datetime.now(timezone.utc).isoformat(timespec="seconds"), "what": what[:200], "why": why[:200], "area": area})
        json_store.write(_path(), {"items": rows[-KEEP:]})
    except Exception:  # noqa: BLE001
        quiet.note()
        pass


async def view(hub: Any, days: int = 7) -> dict[str, Any]:
    since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    items: list[dict[str, Any]] = []
    learned: list[dict[str, Any]] = []
    ai_ok = True
    try:
        body = await sirisai_api.get(hub, "/siris/hub/v1/done-for-you", params={"days": days}, timeout=20.0)
        if body is None:
            ai_ok = False
        else:
            for i in body.get("items") or []:
                items.append({"id": f"ai:{i['time']}", "who": "SirisAI", "time": i["time"], "what": i["what"], "why": _why(i.get("why")),
                              "area": i.get("area") or "misc", "outcome": i.get("outcome") or "done",
                              "undo": f"ai:{i['undo']}" if i.get("undo") else None})
            learned = body.get("learned") or []
    except sirisai_api.SirisAIError:
        ai_ok = False
    from app.smart import history

    for c in history.changes(None, None, 500):
        if c["by"] == "you" or c["at"] < since:
            continue
        items.append({"id": f"os:{c['id']}", "who": c["by"], "time": c["at"], "what": f"{c['label']}: {c['field']} {_v(c['before'])} → {_v(c['after'])}",
                      "why": c.get("why") or "", "area": c["kind"], "outcome": "done", "undo": f"os:{c['id']}" if c.get("undoable") else None})
    for r in (json_store.read(_path(), {}) or {}).get("items") or []:
        if r["time"] >= since:
            items.append({"id": f"log:{r['time']}:{r['what'][:20]}", "who": "SirisOS", "time": r["time"], "what": r["what"], "why": r.get("why") or "",
                          "area": r.get("area") or "sirisos", "outcome": "done", "undo": None})
    items.sort(key=lambda x: x["time"], reverse=True)
    return {"days": days, "count": len(items), "items": items[:200], "learned": learned, "sirisai": ai_ok,
            "summary": f"SirisAI and SirisOS did {len(items)} thing{'s' if len(items) != 1 else ''} for you in the last {days} days." if items
            else f"Nothing done on its own in the last {days} days."}


def _why(trigger: str | None) -> str:
    """'self-healing: watched container plex is down' reads as 'self-healing: watched container plex is down'; a
    scheduler's name is left out."""
    t = (trigger or "").strip()
    return t[:160]


def _v(value: Any) -> str:
    return "nothing" if value in (None, "") else str(value)[:60]


async def undo(hub: Any, undo_id: str) -> dict[str, Any]:
    origin, _, rest = undo_id.partition(":")
    if origin == "ai" and rest.isdigit():
        out = await sirisai_api.post(hub, "/siris/hub/v1/done-for-you/undo", json={"number": int(rest)}, timeout=30.0) or {}
        if not out.get("undone"):
            raise KeyError(out.get("message") or "That can't be undone any more (SirisAI keeps undo for two hours).")
        return {"text": out.get("message") or f"Undone: {out['undone']}"}
    if origin == "os":
        from app.smart import history

        return history.undo(rest)
    raise KeyError("That can't be undone.")
