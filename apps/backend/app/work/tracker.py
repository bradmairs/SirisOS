"""The Now tracker (12.38): one running timer for the working day, in place of Focus and typed timesheet notes.

Type a codeword or a code and press Start. Starting something else closes what was running at that minute and
writes it to the timesheet notes with its start and end, then starts the next. Pause (lunch) closes it too and
remembers it, so Resume starts it again; Stop closes it and clears it.

Kept on the server (timesheet.json, beside the entries), so the phone, the Watch and the desktop share one timer.

- **Codewords** (item 2): "pump" can stand for a job code and a project's name. Your own are kept here; Siris'
  GVW project pages are offered as suggestions, and a word that starts a project's name finds it.
- **Focus** is an option on the running task: a countdown, then a break reminder.
- **Rounding**: each entry's hours are rounded to the nearest 6 or 15 minutes (a setting); the times stay exact.
- **The forgotten timer**: at the day's finish, a push asks "Still on X?". Unanswered an hour later, the timer is
  stopped at the finish time. One left running from an earlier day is stopped at that day's finish.
"""

from __future__ import annotations

import re
import uuid
from datetime import date, datetime, timedelta
from typing import Any

from app.services import json_store
from app.work import timesheet

GRACE_MIN = 60          # after the finish, how long "Still on X?" waits before stopping the timer at the finish
MIN_SEGMENT_MIN = 1     # anything shorter isn't written down
ROUNDINGS = (0, 6, 15)


# -- storage: the running timer and the codewords sit in timesheet.json beside the entries ---------------------

def _doc() -> dict[str, Any]:
    raw = json_store.read(timesheet._path(), {})
    return raw if isinstance(raw, dict) else {}


def _write(doc: dict[str, Any]) -> None:
    doc["entries"] = (doc.get("entries") or [])[-timesheet.MAX_ENTRIES:]
    json_store.write(timesheet._path(), doc)


def running() -> dict[str, Any] | None:
    r = _doc().get("running")
    return r if isinstance(r, dict) and r.get("started") else None


def paused() -> dict[str, Any] | None:
    p = _doc().get("paused")
    return p if isinstance(p, dict) and p.get("what") else None


# -- codewords -------------------------------------------------------------------------------------------------

def codewords() -> list[dict[str, Any]]:
    return [c for c in _doc().get("codewords") or [] if isinstance(c, dict) and c.get("word")]


def save_codeword(word: str, code: str = "", project: str = "") -> list[dict[str, Any]]:
    word = word.strip()[:40]
    if not word:
        raise ValueError("A codeword needs a word.")
    doc = _doc()
    kept = [c for c in doc.get("codewords") or [] if isinstance(c, dict) and c.get("word", "").lower() != word.lower()]
    kept.append({"word": word, "code": code.strip()[:40], "project": project.strip()[:200]})
    doc["codewords"] = sorted(kept, key=lambda c: c["word"].lower())[:200]
    _write(doc)
    return doc["codewords"]


def remove_codeword(word: str) -> bool:
    doc = _doc()
    before = doc.get("codewords") or []
    kept = [c for c in before if isinstance(c, dict) and c.get("word", "").lower() != word.strip().lower()]
    if len(kept) == len(before):
        return False
    doc["codewords"] = kept
    _write(doc)
    return True


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def resolve(text: str, code: str = "", projects: list[str] | None = None) -> dict[str, str]:
    """What was typed, as {what, code, project}: a saved codeword (or its code), else a project whose name the words
    start (from Siris' GVW project pages), else the words as they are."""
    text = re.sub(r"\s{2,}", " ", text.strip())[:200]
    code = code.strip()[:40]
    low = text.lower()
    for c in codewords():
        if low in (c["word"].lower(), (c.get("code") or "").lower()) and low:
            return {"what": c.get("project") or c["word"], "code": code or c.get("code") or "", "project": c.get("project") or "",
                    "word": c["word"]}
    typed = _words(text)
    if typed and projects:
        for title in projects:
            names = _words(title)
            # every typed word starts a word of the name, in any order: "melrose", "pump station", "sps02"
            if all(any(n.startswith(t) for n in names) for t in typed) and len(typed[0]) >= 3:
                return {"what": title, "code": code, "project": title, "word": ""}
    # the last code used with these words, so "pump" again keeps its code
    if not code and text:
        for e in reversed(timesheet.load()):
            if e.get("what", "").lower() == low and e.get("code"):
                code = e["code"]
                break
    return {"what": text or code or "Work", "code": code, "project": "", "word": ""}


def recent(limit: int = 8) -> list[dict[str, str]]:
    """The things you've tracked lately, newest first, for one-tap chips."""
    seen: set[tuple[str, str]] = set()
    out: list[dict[str, str]] = []
    for e in reversed(timesheet.load()):
        key = (e.get("what", "").lower(), e.get("code") or "")
        if not e.get("what") or key in seen:
            continue
        seen.add(key)
        out.append({"what": e["what"], "code": e.get("code") or ""})
        if len(out) >= limit:
            break
    return out


# -- the timer -------------------------------------------------------------------------------------------------

def _hhmm(at: datetime) -> str:
    return at.strftime("%H:%M")


def _round(minutes: float, step: int) -> float:
    if step <= 0:
        return round(minutes / 60, 2)
    units = max(1, round(minutes / step))
    return round(units * step / 60, 2)


def rounding() -> int:
    from app.work import service

    r = service.settings().get("round_min")
    return int(r) if r in ROUNDINGS else 0


def _close(doc: dict[str, Any], at: datetime) -> dict[str, Any] | None:
    """Write the running segment to the timesheet notes, ending at `at`. Returns the entry (None when too short)."""
    r = doc.get("running")
    doc["running"] = None
    if not isinstance(r, dict) or not r.get("started"):
        return None
    started = datetime.fromisoformat(r["started"])
    if at.tzinfo is None and started.tzinfo is not None:
        at = at.replace(tzinfo=started.tzinfo)
    if at.date() != started.date():  # never across midnight: the guard should have caught it; end the day at 23:59
        at = min(at, started.replace(hour=23, minute=59, second=0, microsecond=0))
    minutes = (at - started).total_seconds() / 60
    if minutes < MIN_SEGMENT_MIN:
        return None
    entry = {"id": uuid.uuid4().hex[:10], "date": started.date().isoformat(), "what": r.get("what") or "Work",
             "hours": min(24.0, _round(minutes, rounding())), "minutes": round(minutes, 1), "code": r.get("code") or "",
             "start": _hhmm(started), "end": _hhmm(at), "from": "tracker"}
    if r.get("project"):
        entry["project"] = r["project"]
    doc.setdefault("entries", []).append(entry)
    focus = r.get("focus")
    if isinstance(focus, dict) and focus.get("minutes"):
        from app.work import service

        service.add_focus(started.date(), int(min(minutes, float(focus["minutes"]))))
    return entry


def state(at: datetime) -> dict[str, Any]:
    """What the tracker shows: the running task (with elapsed minutes and any focus countdown), a paused one, the
    day's tracked hours, recent things and codewords."""
    guard(at)
    doc = _doc()
    r = doc.get("running") if isinstance(doc.get("running"), dict) else None
    now_running = None
    if r and r.get("started"):
        started = datetime.fromisoformat(r["started"])
        elapsed = max(0, int((at - started).total_seconds() // 60))
        focus = r.get("focus") if isinstance(r.get("focus"), dict) else None
        if focus:
            ends = datetime.fromisoformat(focus["ends"])
            focus = {**focus, "seconds_left": max(0, int((ends - at).total_seconds())), "done": at >= ends}
        now_running = {"what": r.get("what"), "code": r.get("code") or "", "project": r.get("project") or "",
                       "started": r["started"], "start": _hhmm(started), "elapsed_min": elapsed, "focus": focus,
                       "kept": r.get("kept") == at.date().isoformat()}
    today = at.date().isoformat()
    tracked = sum(e["hours"] for e in doc.get("entries") or [] if e.get("date") == today)
    running_h = (now_running["elapsed_min"] / 60) if now_running else 0
    return {"running": now_running, "paused": doc.get("paused") if isinstance(doc.get("paused"), dict) else None,
            "today_h": round(tracked + running_h, 2), "recent": recent(), "codewords": codewords(), "round_min": rounding(),
            "at": at.isoformat(timespec="seconds")}


def start(text: str, at: datetime, code: str = "", projects: list[str] | None = None) -> dict[str, Any]:
    """Start (or switch to) something: what was running is closed at this minute and written down."""
    picked = resolve(text, code, projects)
    if not picked["what"].strip():
        raise ValueError("What are you starting? Type a codeword, a code or what it is.")
    doc = _doc()
    closed = _close(doc, at)
    doc["paused"] = None
    doc["running"] = {"what": picked["what"], "code": picked["code"], "project": picked["project"],
                      "started": at.isoformat(timespec="seconds")}
    _write(doc)
    return {"closed": closed, **state(at)}


def pause(at: datetime) -> dict[str, Any]:
    doc = _doc()
    r = doc.get("running")
    if not isinstance(r, dict):
        raise LookupError("Nothing is running.")
    closed = _close(doc, at)
    doc["paused"] = {"what": r.get("what"), "code": r.get("code") or "", "project": r.get("project") or "",
                     "since": at.isoformat(timespec="seconds")}
    _write(doc)
    return {"closed": closed, **state(at)}


def resume(at: datetime) -> dict[str, Any]:
    p = paused()
    if p is None:
        raise LookupError("Nothing is paused.")
    doc = _doc()
    _close(doc, at)
    doc["paused"] = None
    doc["running"] = {"what": p["what"], "code": p.get("code") or "", "project": p.get("project") or "",
                      "started": at.isoformat(timespec="seconds")}
    _write(doc)
    return state(at)


def stop(at: datetime) -> dict[str, Any]:
    doc = _doc()
    closed = _close(doc, at)
    doc["paused"] = None
    _write(doc)
    return {"closed": closed, **state(at)}


def set_focus(at: datetime, minutes: int | None, break_min: int | None = None) -> dict[str, Any]:
    """Focus on the running task for `minutes` (a countdown, then a break reminder), or None to turn it off."""
    doc = _doc()
    r = doc.get("running")
    if not isinstance(r, dict):
        raise LookupError("Start something first, then focus on it.")
    if minutes:
        from app.work import service

        s = service.settings()
        r["focus"] = {"minutes": int(minutes), "break_min": int(break_min or s.get("break_min") or 5),
                      "ends": (at + timedelta(minutes=int(minutes))).isoformat(timespec="seconds")}
    else:
        r.pop("focus", None)
    _write(doc)
    return state(at)


def keep(at: datetime) -> dict[str, Any]:
    """"Still on X?": yes. The timer keeps going past today's finish."""
    doc = _doc()
    r = doc.get("running")
    if isinstance(r, dict):
        r["kept"] = at.date().isoformat()
        _write(doc)
    return state(at)


# -- the forgotten timer ---------------------------------------------------------------------------------------

def _finish(day: date) -> tuple[int, int] | None:
    from app.work import service

    h = service.day_hours(day.weekday())
    return (int(h[1][:2]), int(h[1][3:])) if h else None


def guard(at: datetime) -> dict[str, Any] | None:
    """Stop a timer that's been forgotten: one from an earlier day at that day's finish (or 23:59 on a day off), and
    today's an hour past the finish unless you said you're still on it. Returns the entry it wrote, if any."""
    r = running()
    if r is None:
        return None
    started = datetime.fromisoformat(r["started"])
    if started.tzinfo is not None and at.tzinfo is not None:
        at = at.astimezone(started.tzinfo)
    fin = _finish(started.date())
    end = started.replace(hour=fin[0], minute=fin[1], second=0, microsecond=0) if fin else None
    if started.date() < at.date():
        stop_at = end if end and end > started else started.replace(hour=23, minute=59, second=0, microsecond=0)
    elif end and end > started and r.get("kept") != at.date().isoformat() and at >= end + timedelta(minutes=GRACE_MIN):
        stop_at = end
    else:
        return None
    doc = _doc()
    entry = _close(doc, stop_at)
    if entry:
        entry["stopped_by"] = "guard"
    doc["paused"] = None
    _write(doc)
    return entry


def push_message(local_now: datetime) -> list[dict[str, Any]]:
    """At the day's finish, "Still on X?" for a timer that's running; and the end of a focus block."""
    out: list[dict[str, Any]] = []
    stopped = guard(local_now)
    if stopped:
        out.append({"key": f"tracker-stopped:{stopped['id']}", "topic": "brief", "title": "Timer stopped",
                    "body": f"{stopped['what']} was still running, so it was stopped at {stopped['end']}. Change it in Work if that's wrong.",
                    "url": "/work", "urgency": "normal"})
        return out
    r = running()
    if r is None:
        return out
    started = datetime.fromisoformat(r["started"])
    focus = r.get("focus")
    if isinstance(focus, dict) and focus.get("ends") and local_now >= datetime.fromisoformat(focus["ends"]):
        out.append({"key": f"tracker-focus:{focus['ends']}", "topic": "brief", "title": "Focus block done",
                    "body": f"{focus['minutes']} minutes on {r['what']}. Take {focus.get('break_min') or 5}.",
                    "url": "/work", "urgency": "normal", "target": f"tracker:{r['started']}", "actions": [{"id": "pause", "title": "Pause the timer"}]})
    fin = _finish(local_now.date())
    if fin and r.get("kept") != local_now.date().isoformat():
        end = local_now.replace(hour=fin[0], minute=fin[1], second=0, microsecond=0)
        if started < end <= local_now < end + timedelta(minutes=GRACE_MIN):
            out.append({"key": f"tracker-still:{local_now.date().isoformat()}", "topic": "brief", "title": f"Still on {r['what']}?",
                        "body": f"It's past {end:%H:%M}. Keep it going in Work, or it stops at {end:%H:%M} in an hour.",
                        "url": "/work?still=1", "urgency": "normal", "target": f"tracker:{r['started']}",
                        "actions": [{"id": "keep", "title": "Keep going"}, {"id": "stop", "title": "Stop"}]})
    return out
