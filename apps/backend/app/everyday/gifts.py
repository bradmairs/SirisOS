"""Gift ideas (12.18): kept on the person, back in time for their birthday.

- **Ideas come from** quick capture and chat when they say so ("gift idea for Mum: a pasta maker", "gift for Sam -
  Lego Technic", "Mum would love a pasta maker" once Mum is someone you keep ideas for), from Siris notes that say
  "gift idea" (looked at once a day), or added by hand on the Gift ideas page.
- **Birthdays** are set by hand, or found in the calendar ("Sam's birthday", "Birthday: Sam").
- **Two weeks before** a birthday, a notification with the ideas so far (or a nudge that there are none yet).
- Ticking one off as **given** keeps it, so it isn't suggested again.

Kept in gifts.json.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any

from app import quiet
from app.everyday.common import now_iso, short_id
from app.hub import sirisai_api
from app.services import json_store

AHEAD_DAYS = 14
NAME = r"([A-Z][\w'’-]{0,20}(?: [A-Z][\w'’-]{0,20})?)"
EXPLICIT = re.compile(r"\bgift(?:s| idea| ideas)? for " + NAME + r"\s*[:\-–]\s*(.{2,200})", re.I)
LOVES = re.compile(r"^" + NAME + r" (?:would love|would like|wants|has been wanting|mentioned wanting|needs a new) (.{2,160})$")
BIRTHDAY = (re.compile(r"^" + NAME + r"['’]s? birthday\b", re.I), re.compile(r"^birthday[:\-–]?\s+" + NAME + r"\b", re.I))
NOT_PEOPLE = {"I", "We", "You", "It", "They", "He", "She", "This", "That", "My", "Our"}


def _path():
    return json_store.data_path("SIRISOS_GIFTS_PATH", "gifts.json")


def _load() -> dict[str, Any]:
    doc = json_store.read(_path(), {}) or {}
    doc.setdefault("people", {})    # key (lowercase name) -> {name, birthday "MM-DD" | None, ideas: [...]}
    doc.setdefault("pushed", [])
    doc.setdefault("notes_seen", [])
    return doc


def _person(doc: dict[str, Any], name: str) -> dict[str, Any]:
    name = " ".join(name.split()).strip(" .,:")
    key = name.lower()
    return doc["people"].setdefault(key, {"name": name, "birthday": None, "ideas": []})


def parse(text: str, known: set[str] | None = None) -> list[tuple[str, str]]:
    """(person, idea) pairs in a bit of text."""
    out = []
    for line in re.split(r"[\n]+", text or ""):
        line = line.strip(" -•*\t")
        for m in EXPLICIT.finditer(line):
            out.append((m.group(1), m.group(2).strip(" .")))
        m = LOVES.match(line)
        if m and known is not None and m.group(1).lower() in known and m.group(1) not in NOT_PEOPLE:
            out.append((m.group(1), m.group(2).strip(" .")))
    return [(p, i) for p, i in out if p not in NOT_PEOPLE and i]


def add_idea(person: str, idea: str, source: str = "by hand") -> dict[str, Any]:
    doc = _load()
    p = _person(doc, person)
    idea = idea.strip()[:200]
    if not idea:
        raise ValueError("What's the idea?")
    if not any(i["text"].lower() == idea.lower() for i in p["ideas"]):
        p["ideas"].append({"id": short_id(person + idea + now_iso()), "text": idea, "added": now_iso(), "source": source, "given": None})
    json_store.write(_path(), doc)
    return p


def from_text(text: str, source: str) -> list[tuple[str, str]]:
    """Ideas in quick capture or chat; never fails the thing that called it."""
    try:
        found = parse(text, set(_load()["people"]))
        for person, idea in found:
            add_idea(person, idea, source)
        return found
    except Exception:  # noqa: BLE001
        quiet.note()
        return []


def set_birthday(person: str, birthday: str | None) -> dict[str, Any]:
    if birthday and not re.fullmatch(r"(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])", birthday):
        raise ValueError("Birthday as MM-DD.")
    doc = _load()
    p = _person(doc, person)
    p["birthday"] = birthday or None
    json_store.write(_path(), doc)
    return p


def given(person: str, idea_id: str, on: bool = True) -> dict[str, Any]:
    doc = _load()
    p = doc["people"].get(person.lower())
    idea = next((i for i in (p or {}).get("ideas", []) if i["id"] == idea_id), None)
    if idea is None:
        raise KeyError("That idea's gone already.")
    idea["given"] = date.today().isoformat() if on else None
    json_store.write(_path(), doc)
    return p


def remove(person: str, idea_id: str | None = None) -> None:
    doc = _load()
    key = person.lower()
    if idea_id is None:
        doc["people"].pop(key, None)
    elif key in doc["people"]:
        doc["people"][key]["ideas"] = [i for i in doc["people"][key]["ideas"] if i["id"] != idea_id]
    json_store.write(_path(), doc)


def next_birthday(mmdd: str, today: date) -> date:
    m, d = int(mmdd[:2]), int(mmdd[3:])
    for year in (today.year, today.year + 1):
        try:
            when = date(year, m, d)
        except ValueError:  # 29 February
            when = date(year, 3, 1)
        if when >= today:
            return when
    return date(today.year + 1, m, d)


def people(today: date | None = None) -> list[dict[str, Any]]:
    today = today or date.today()
    out = []
    for p in _load()["people"].values():
        nxt = next_birthday(p["birthday"], today) if p.get("birthday") else None
        out.append({**p, "next_birthday": nxt.isoformat() if nxt else None, "days": (nxt - today).days if nxt else None})
    out.sort(key=lambda p: (p["days"] is None, p["days"] or 0, p["name"]))
    return out


def birthdays_from_calendar(events: list[dict[str, Any]]) -> int:
    doc = _load()
    n = 0
    for e in events:
        title = str(e.get("title") or e.get("summary") or "").strip()
        for rx in BIRTHDAY:
            m = rx.match(title)
            if m and m.group(1) not in NOT_PEOPLE:
                p = _person(doc, m.group(1))
                mmdd = str(e.get("start") or "")[5:10]
                if re.fullmatch(r"\d{2}-\d{2}", mmdd) and p.get("birthday") != mmdd:
                    p["birthday"] = mmdd
                    n += 1
                break
    if n:
        json_store.write(_path(), doc)
    return n


async def from_notes(hub: Any) -> int:
    """Siris notes that mention a gift idea (once a day, from push_messages)."""
    try:
        hits = await sirisai_api.get(hub, "/siris/brain/search", params={"q": "gift idea", "limit": 20}, timeout=15.0) or []
    except sirisai_api.SirisAIError:
        return 0
    hits = hits.get("results", []) if isinstance(hits, dict) else hits
    doc = _load()
    n = 0
    for h in hits:
        text = f"{h.get('snippet') or ''}\n{h.get('text') or ''}"
        key = short_id(f"{h.get('title')}{text}")
        if key in doc["notes_seen"]:
            continue
        doc["notes_seen"] = [*doc["notes_seen"], key][-500:]
        json_store.write(_path(), doc)
        n += len(from_text(text, f"Siris: {h.get('title') or 'a note'}"))
        doc = _load()
    return n


async def push_messages(hub: Any, local: datetime) -> list[dict[str, Any]]:
    if local.hour < 9:
        return []
    doc = _load()
    day = local.date().isoformat()
    if doc.get("checked") != day:
        doc["checked"] = day
        json_store.write(_path(), doc)
        try:
            from app.calendar import service as calendar

            cal = await calendar.events(hub, local.date(), local.date() + timedelta(days=AHEAD_DAYS + 30))
            birthdays_from_calendar(cal.get("events") or [])
        except Exception:  # noqa: BLE001
            quiet.note()
            pass
        await from_notes(hub)
    from app.push.notifier import message

    out = []
    doc = _load()
    for p in people(local.date()):
        if p["days"] is None or p["days"] > AHEAD_DAYS:
            continue
        key = f"{p['name'].lower()}:{p['next_birthday']}"
        if key in doc["pushed"]:
            continue
        doc["pushed"] = [*doc["pushed"], key][-200:]
        ideas = [i["text"] for i in p["ideas"] if not i.get("given")]
        when = date.fromisoformat(p["next_birthday"])
        body = ("Ideas you've kept: " + "; ".join(ideas[:4]) + (f" and {len(ideas) - 4} more" if len(ideas) > 4 else "") + ".") if ideas \
            else "No gift ideas kept for them yet."
        out.append(message(f"gifts:{key}", "home", f"{p['name']}'s birthday is in {p['days']} day{'s' if p['days'] != 1 else ''} ({when:%a %d %b})",
                           body, "/gifts", "normal"))
    if out:
        json_store.write(_path(), doc)
    return out
