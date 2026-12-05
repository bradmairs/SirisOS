"""Meeting minutes (12.17): a meeting transcript in, standard minutes and actions out, as a Word document.

1. **The transcript**: pasted, or the file Teams gives you (Transcript → Download: .vtt or .docx), or a .txt. It's
   read into "Speaker: what they said" lines; the speakers are the attendees unless you say otherwise.
2. **The minutes**: your own Ollama model (SIRISOS_MINUTES_MODEL, gemma4 by default) reads it a section at a time,
   noting what was discussed, decided and who's doing what, then puts the notes together as numbered items, decisions
   and an action list. Nothing leaves the server.
3. **The Word document**: always the same layout (minutes_docx.py): the meeting's details, a short summary, the
   numbered items with their decisions, the action table (No., action, who, when, status) and the next meeting.
4. **What was learned**: SirisAI reads the transcript and the minutes for technical learning (design rules, standards,
   methods, lessons) and files each piece in Siris, the Obsidian vault: added to the note it belongs in, or a new one.

Kept in minutes/ in the data folder, a JSON file each: the details, the transcript, the minutes (editable before
you download) and what SirisAI filed.
"""

from __future__ import annotations

import asyncio
import io
import json
import logging
import os
import re
import secrets
import threading
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

import httpx

from app.services import json_store

logger = logging.getLogger(__name__)

MAX_TRANSCRIPT_CHARS = 400_000
CHUNK_CHARS = 12_000          # about 3,000 words: one section for the model at a time
NUM_CTX = 16_384
ID = re.compile(r"m_[0-9a-f]{10}")
_lock = threading.RLock()
_running: set[str] = set()


def model() -> str:
    return os.getenv("SIRISOS_MINUTES_MODEL", "gemma4:latest").strip() or "gemma4:latest"


def ollama_url() -> str:
    return os.getenv("OLLAMA_URL", "").strip().rstrip("/")


def folder() -> Path:
    return json_store.data_path("SIRISOS_MINUTES_PATH", "minutes")


def _path(mid: str) -> Path:
    if not ID.fullmatch(mid or ""):
        raise KeyError(mid)
    base = os.path.normpath(str(folder()))
    candidate = os.path.normpath(os.path.join(base, mid + ".json"))
    if not candidate.startswith(base + os.sep):
        raise KeyError(mid)
    return Path(candidate)


def load(mid: str) -> dict[str, Any]:
    p = _path(mid)
    if not p.exists():
        raise KeyError(mid)
    return json.loads(p.read_text(encoding="utf-8"))


def save(doc: dict[str, Any]) -> dict[str, Any]:
    with _lock:
        folder().mkdir(parents=True, exist_ok=True)
        doc["updated"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        json_store.write(_path(doc["id"]), doc)
    return doc


def listing() -> list[dict[str, Any]]:
    out = []
    if folder().exists():
        for p in folder().glob("m_*.json"):
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            out.append({k: d.get(k) for k in ("id", "status", "error", "created", "updated")} | {"meta": d.get("meta") or {},
                       "actions": len((d.get("minutes") or {}).get("actions") or []), "learned": len((d.get("learning") or {}).get("filed") or [])})
    return sorted(out, key=lambda d: ((d["meta"].get("date") or ""), d.get("created") or ""), reverse=True)


def remove(mid: str) -> None:
    p = _path(mid)
    if not p.exists():
        raise KeyError(mid)
    p.unlink()


# -- reading a transcript ------------------------------------------------------------------------------------------

# Patterns kept simple and bounded (no overlapping repeats), so an odd or hostile file can't make them slow.
VTT_TIME = re.compile(r"\d{1,2}:\d{2}(?::\d{2})?[.,]\d{3} +--> ")
VTT_VOICE = re.compile(r"<v[ \t]([^<>\n]{1,80})>([^<]*)")       # <v Brad Mairs>what was said
TAG = re.compile(r"<[^<>]{0,200}>")
CLOCK = re.compile(r"\d{1,2}:\d{2}(?::\d{2})?")
SAID = re.compile(r"([A-Z][\w'’.-]{0,30}(?: [A-Z][\w'’.()-]{0,30}){0,4}): (.+)")   # "Brad Mairs: text"


def speaker_line(line: str) -> str | None:
    """Teams' Word transcript heads each turn "Brad Mairs   0:03" (or with a tab): the name, else None."""
    head, _, clock = line.rstrip().rpartition(" ") if "\t" not in line else line.rstrip().rpartition("\t")
    if not CLOCK.fullmatch(clock or ""):
        return None
    gap = len(head) - len(head.rstrip())
    name = head.strip()
    if (gap >= 1 or "\t" in line) and 2 <= len(name) <= 60:
        return name
    return None


def _merge(lines: list[tuple[str, str]]) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for who, text in lines:
        text = " ".join(text.split())
        if not text:
            continue
        if out and out[-1][0] == who:
            out[-1] = (who, f"{out[-1][1]} {text}")
        else:
            out.append((who, text))
    return out


def from_vtt(text: str) -> list[tuple[str, str]]:
    lines, who = [], ""
    for block in re.split(r"\n\s*\n", text.replace("\r", "")):
        body = [l for l in block.split("\n") if l.strip() and not VTT_TIME.match(l.strip()) and l.strip() != "WEBVTT"
                and not re.fullmatch(r"[0-9a-f-]{8,64}(?:/\d{1,6}-\d{1,6})?|\d{1,8}", l.strip())]
        if not body:
            continue
        joined = " ".join(body)
        voices = VTT_VOICE.findall(joined)
        if voices:
            for name, said in voices:
                lines.append((name.strip(), TAG.sub("", said)))
        else:
            m = SAID.match(joined[:4000])
            lines.append((m.group(1), m.group(2)) if m else (who, TAG.sub("", joined)))
    return _merge(lines)


def _docx_paragraphs(data: bytes) -> list[str]:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        xml = z.read("word/document.xml")
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    out = []
    for p in ET.fromstring(xml).iter(f"{ns}p"):
        out.append("".join(t.text or "" for t in p.iter(f"{ns}t")))
    return out


def from_lines(paragraphs: list[str]) -> list[tuple[str, str]]:
    """Teams' Word transcript ("Name   0:03" then what they said), or "Name: text" lines, or plain text."""
    lines, who = [], ""
    for raw in paragraphs:
        line = raw.strip()
        if not line:
            continue
        name = speaker_line(line.strip("﻿"))
        if name:
            who = name
            continue
        s = SAID.match(line[:4000])
        if s:
            lines.append((s.group(1), s.group(2)))
        else:
            lines.append((who, line))
    return _merge(lines)


def read_transcript(filename: str, data: bytes) -> list[tuple[str, str]]:
    name = (filename or "").lower()
    if name.endswith(".docx") or data[:2] == b"PK":
        try:
            return from_lines(_docx_paragraphs(data))
        except (KeyError, zipfile.BadZipFile, ET.ParseError) as exc:
            raise ValueError("That Word file couldn't be read. Download the transcript from Teams again, or paste it.") from exc
    text = data.decode("utf-8-sig", errors="replace")
    if name.endswith(".vtt") or text.lstrip().startswith("WEBVTT"):
        return from_vtt(text)
    return from_lines(text.splitlines())


def as_text(lines: list[tuple[str, str]]) -> str:
    return "\n".join(f"{who}: {said}" if who else said for who, said in lines)


def speakers(lines: list[tuple[str, str]]) -> list[str]:
    seen: dict[str, int] = {}
    for who, said in lines:
        if who:
            seen[who] = seen.get(who, 0) + len(said)
    return [w for w, _ in sorted(seen.items(), key=lambda kv: -kv[1])]


def chunks(text: str, size: int = CHUNK_CHARS) -> list[str]:
    """Sections of about `size` characters, broken between speakers' turns."""
    out, cur = [], ""
    for line in text.split("\n"):
        if cur and len(cur) + len(line) + 1 > size:
            out.append(cur)
            cur = ""
        while len(line) > size:  # one very long turn
            out.append(line[:size])
            line = line[size:]
        cur = f"{cur}\n{line}" if cur else line
    if cur.strip():
        out.append(cur)
    return out


# -- the model -----------------------------------------------------------------------------------------------------

SECTION = """You take minutes for a civil and water engineering team. Below is one section ({n} of {total}) of a meeting transcript, as "Speaker: what they said".
Note, in plain professional Australian English:
- the topics discussed, each with the points worth minuting (what was said and agreed, not chit-chat);
- decisions made;
- actions: only tasks a person agreed to do (not programme milestones or meetings): what, who (a name from the transcript,
  or "TBC"), and by when exactly as said (else "").
Answer with JSON only: {{"topics": [{{"heading": "...", "points": ["..."], "decisions": ["..."]}}], "actions": [{{"action": "...", "owner": "...", "due": "..."}}]}}"""

WHOLE = """You take minutes for a civil and water engineering team. Below are the notes taken from each section of one meeting{about}.
Write the final minutes. Put the topics together into a few numbered agenda items (merge repeats, keep the meeting's order),
each with concise points and its decisions. Actions are only tasks a person agreed to do (not programme milestones, not
attending meetings): list each once, merging ones that are the same task, each starting with a verb, with its owner and due
date. Copy dates exactly as said ("Friday", "the 18th"): never add a month, year or day that wasn't said. Write a two or three
sentence summary, and the next meeting if one was mentioned (else ""). Programme dates go in the points of the item they
belong to. Plain professional Australian English, past tense, no speculation, nothing that isn't in the notes.
Answer with JSON only: {{"summary": "...", "items": [{{"heading": "...", "points": ["..."], "decisions": ["..."]}}],
"actions": [{{"action": "...", "owner": "...", "due": "..."}}], "next_meeting": "..."}}"""


_STR = {"type": "string"}
_LIST = {"type": "array", "items": _STR}
_ITEM = {"type": "object", "properties": {"heading": _STR, "points": _LIST, "decisions": _LIST}, "required": ["heading", "points", "decisions"]}
_ACTION = {"type": "object", "properties": {"action": _STR, "owner": _STR, "due": _STR}, "required": ["action", "owner", "due"]}
# Ollama's structured output: the model can only answer in this shape (no broken JSON).
SECTION_SCHEMA = {"type": "object", "properties": {"topics": {"type": "array", "items": _ITEM}, "actions": {"type": "array", "items": _ACTION}},
                  "required": ["topics", "actions"]}
WHOLE_SCHEMA = {"type": "object", "properties": {"summary": _STR, "items": {"type": "array", "items": _ITEM},
                                                 "actions": {"type": "array", "items": _ACTION}, "next_meeting": _STR},
                "required": ["summary", "items", "actions", "next_meeting"]}
TRIES = 3


async def ask(system: str, prompt: str, client: httpx.AsyncClient | None = None, schema: dict[str, Any] | None = None) -> dict[str, Any]:
    """The model's answer as a dict, in `schema`'s shape. Tried again (up to TRIES) if it comes back unreadable."""
    last: Exception | None = None
    for _ in range(TRIES):
        try:
            return await _ask_once(system, prompt, client, schema)
        except ValueError as exc:
            last = exc
    raise ValueError(f"The model's answer couldn't be read ({last}).")


async def _ask_once(system: str, prompt: str, client: httpx.AsyncClient | None, schema: dict[str, Any] | None) -> dict[str, Any]:
    url = ollama_url()
    if not url:
        raise RuntimeError("Ollama isn't set up (OLLAMA_URL).")
    body: dict[str, Any] = {"model": model(), "stream": False, "format": schema or "json",
                            "options": {"num_ctx": NUM_CTX, "temperature": 0.2, "num_predict": 6000},
                            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}]}
    if model().split(":")[0] in ("gemma4", "qwen3.5", "qwen3"):
        body["think"] = False  # reasoning models: the answer, not the thinking
    own = client is None
    client = client or httpx.AsyncClient(timeout=600)
    try:
        r = await client.post(f"{url}/api/chat", json=body)
        r.raise_for_status()
        text = ((r.json() or {}).get("message") or {}).get("content") or ""
    finally:
        if own:
            await client.aclose()
    text = text.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    try:
        out = json.loads(text)
    except ValueError:
        m = re.search(r"\{.*\}", text, re.S)
        if not m:
            raise ValueError("The model didn't answer in the expected form.") from None
        out = json.loads(m.group(0))
    if not isinstance(out, dict):
        raise ValueError("The model didn't answer in the expected form.")
    return out


def _clean_list(v: Any) -> list[str]:
    return [re.sub(r"\s+", " ", str(x)).strip() for x in (v if isinstance(v, list) else []) if str(x).strip()][:40]


def tidy(raw: dict[str, Any]) -> dict[str, Any]:
    """The model's answer, made safe and the same shape every time."""
    items = []
    for it in raw.get("items") or raw.get("topics") or []:
        if not isinstance(it, dict) or not str(it.get("heading") or "").strip():
            continue
        items.append({"heading": str(it["heading"]).strip()[:200], "points": _clean_list(it.get("points")), "decisions": _clean_list(it.get("decisions"))})
    actions = []
    for a in raw.get("actions") or []:
        if not isinstance(a, dict) or not str(a.get("action") or "").strip():
            continue
        due = str(a.get("due") or "").strip()[:40]
        owner = str(a.get("owner") or "").strip()[:80]
        actions.append({"action": str(a["action"]).strip()[:400], "owner": "TBC" if owner.lower() in ("", "n/a", "na", "none", "unknown") else owner,
                        "due": "" if due.lower() in ("n/a", "na", "none", "-", "tbc", "unknown", "not specified") else due, "status": "Open"})
    return {"summary": str(raw.get("summary") or "").strip()[:1500], "items": items[:30], "actions": actions[:80],
            "next_meeting": str(raw.get("next_meeting") or "").strip()[:200]}


async def make_minutes(text: str, meta: dict[str, Any], progress=lambda done, total: None) -> dict[str, Any]:  # noqa: ANN001
    parts = chunks(text)
    about = f" ({meta.get('title')})" if meta.get("title") else ""
    async with httpx.AsyncClient(timeout=900) as client:
        if len(parts) == 1:
            progress(0, 1)
            out = await ask(WHOLE.format(about=about), "Transcript:\n" + parts[0], client, WHOLE_SCHEMA)
            progress(1, 1)
            return tidy(out)
        notes = []
        for i, part in enumerate(parts):
            progress(i, len(parts) + 1)
            got = await ask(SECTION.format(n=i + 1, total=len(parts)), part, client, SECTION_SCHEMA)
            notes.append({"section": i + 1, "topics": got.get("topics") or [], "actions": got.get("actions") or []})
        progress(len(parts), len(parts) + 1)
        out = await ask(WHOLE.format(about=about), "Notes by section:\n" + json.dumps(notes, ensure_ascii=False), client, WHOLE_SCHEMA)
        progress(len(parts) + 1, len(parts) + 1)
        return tidy(out)


def as_markdown(doc: dict[str, Any]) -> str:
    """The minutes as text, for SirisAI and for copying."""
    m, meta = doc.get("minutes") or {}, doc.get("meta") or {}
    out = [f"# {meta.get('title') or 'Meeting'}", f"Date: {meta.get('date') or ''}  Project: {meta.get('project') or ''}",
           f"Attendees: {', '.join(meta.get('attendees') or [])}", "", m.get("summary") or "", ""]
    for i, it in enumerate(m.get("items") or [], 1):
        out.append(f"## {i}. {it['heading']}")
        out += [f"- {p}" for p in it["points"]] + [f"- Decision: {d}" for d in it["decisions"]] + [""]
    out.append("## Actions")
    out += [f"{i}. {a['action']} ({a['owner']}{', ' + a['due'] if a['due'] else ''})" for i, a in enumerate(m.get("actions") or [], 1)]
    return "\n".join(out)


# -- the job -------------------------------------------------------------------------------------------------------

def create(meta: dict[str, Any], lines: list[tuple[str, str]]) -> dict[str, Any]:
    text = as_text(lines)
    if len(text) < 80:
        raise ValueError("That transcript is too short to minute.")
    if len(text) > MAX_TRANSCRIPT_CHARS:
        raise ValueError("That transcript is very long (over about 60,000 words). Split it, or paste the part to minute.")
    who = speakers(lines)
    meta = {**meta, "attendees": meta.get("attendees") or who}
    doc = {"id": "m_" + secrets.token_hex(5), "created": datetime.now(timezone.utc).isoformat(timespec="seconds"), "status": "queued",
           "progress": [0, 1], "error": None, "meta": meta, "speakers": who, "transcript": text, "minutes": None, "learning": None}
    save(doc)
    return doc


def start(mid: str, learn: bool = True) -> None:
    """Make the minutes in the background, then (when SirisAI is set up) send them to SirisAI to learn from."""
    with _lock:
        if mid in _running:
            return
        _running.add(mid)

    def work() -> None:
        try:
            doc = load(mid)
            doc.update(status="writing", error=None)
            save(doc)

            def progress(done: int, total: int) -> None:
                d = load(mid)
                d["progress"] = [done, total]
                save(d)

            minutes = asyncio.run(make_minutes(doc["transcript"], doc["meta"], progress))
            doc = load(mid)
            doc.update(status="done", minutes=minutes)
            save(doc)
        except Exception as exc:  # noqa: BLE001 - say why on the screen
            logger.warning("Minutes %s failed: %s", mid, exc)
            doc = load(mid)
            doc.update(status="failed", error=f"{exc}"[:300] or type(exc).__name__)
            save(doc)
            return
        finally:
            with _lock:
                _running.discard(mid)
        if learn:
            learn_now(mid)

    threading.Thread(target=work, daemon=True, name=f"minutes-{mid}").start()


def learn_now(mid: str) -> dict[str, Any]:
    """SirisAI reads the transcript and minutes for technical learning and files it in Siris (the vault)."""
    from app.hub import sirisai_api
    from app.hub.service import get_hub

    doc = load(mid)
    doc["learning"] = {"status": "learning", "filed": [], "error": None}
    save(doc)
    meta = doc["meta"]
    try:
        c = sirisai_api.connector(get_hub())
        if c is None:
            raise RuntimeError("SirisAI isn't connected, so nothing was filed in Siris.")
        # Its own connection: this runs in a background thread, away from the server's event loop.
        with httpx.Client(timeout=1800.0) as client:
            r = client.post(f"{c.base_url}/siris/hub/v1/meetings/learn", headers=c.headers(), json={
                "title": meta.get("title") or "Meeting", "date": meta.get("date") or "", "project": meta.get("project") or "",
                "minutes": as_markdown(doc), "transcript": doc["transcript"]})
        if r.status_code >= 400:
            try:
                why = r.json().get("detail") or r.text
            except ValueError:
                why = r.text
            raise RuntimeError(f"SirisAI: {why}"[:300])
        got = r.json() or {}
        learning = {"status": "done", "filed": got.get("filed") or [], "skipped": got.get("skipped") or 0, "error": None}
    except Exception as exc:  # noqa: BLE001
        learning = {"status": "failed", "filed": [], "error": str(exc)[:300] or type(exc).__name__}
    doc = load(mid)
    doc["learning"] = learning
    save(doc)
    return learning


def resume_unfinished() -> None:
    """After a restart, minutes that were being written are started again."""
    if not folder().exists():
        return
    for p in folder().glob("m_*.json"):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if d.get("status") in ("queued", "writing"):
            start(d["id"])
