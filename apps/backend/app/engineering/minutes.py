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
# 12.27: about 1,500 words a section (was 3,000). Shorter sections are minuted in more detail: the 4 Dec workshop
# (72 minutes) lost most of its numbers, requirements and a third of its actions at 3,000.
CHUNK_CHARS = 6_000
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
    if (gap >= 1 or "\t" in line) and not name:
        return ""   # Teams couldn't tell who: a turn with no name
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
    out: list[str] = []
    for p in ET.fromstring(xml).iter(f"{ns}p"):
        # 12.27: Teams' Word transcript puts each turn in one paragraph, the name and time, then the words, split by
        # line breaks (<w:br/>). Reading only the text runs ran the whole meeting into a single line with no speakers,
        # so there were no attendees and nobody to give actions to.
        parts: list[str] = []
        for el in p.iter():
            if el.tag == f"{ns}t":
                parts.append(el.text or "")
            elif el.tag in (f"{ns}br", f"{ns}cr"):
                parts.append("\n")
            elif el.tag == f"{ns}tab":
                parts.append("\t")
        out.extend("".join(parts).split("\n"))
    return out


TEAMS_NOISE = re.compile(r".{1,80} (?:started|stopped) transcription|\d{1,2}h \d{1,2}m \d{1,2}s|\d{1,2}m \d{1,2}s")
FLIPPED = re.compile(r"([A-Z][\w'’-]{1,30}), ([A-Z][\w'’-]{1,30}(?: [A-Z][\w'’.-]{0,30})?)")


def person(name: str) -> str:
    """Teams writes some people "Silsby, Latham": the attendee list and actions say "Latham Silsby"."""
    name = " ".join(name.split())
    m = FLIPPED.fullmatch(name)
    return f"{m.group(2)} {m.group(1)}" if m else name


def from_lines(paragraphs: list[str]) -> list[tuple[str, str]]:
    """Teams' Word transcript ("Name   0:03" then what they said), or "Name: text" lines, or plain text."""
    lines, who = [], ""
    for raw in paragraphs:
        line = raw.strip()
        if not line:
            continue
        name = speaker_line(raw.rstrip().strip("\ufeff"))   # before stripping: "   3:27" is a turn Teams couldn't name
        if name is None and (TEAMS_NOISE.fullmatch(line) or CLOCK.fullmatch(line)):  # "X started transcription", "1h 12m 54s"
            continue
        if name is not None:
            who = person(name)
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
The transcript is automatic and mishears words: write what was meant (e.g. "space of design" is "basis of design", "ADP" next to flood
levels is "AEP", "paying 100" or "PM 16" are "PE100" and "PN16", "5 metres diameter before the pump" is "5 diameters").
Minute EVERYTHING of substance, in plain professional Australian English, past tense:
- every topic, with a point for each requirement, design assumption or parameter, every number with its unit (flows, pressures,
  sizes, levels, lengths, times, percentages), every standard, guideline or authority named, every concern raised and the answer
  to it, every example site or past job mentioned, and who raised it when it matters. Don't summarise numbers or lists away;
  one point per fact. Leave out only greetings, filler and talk about the meeting itself;
- decisions made or agreed;
- actions: EVERY commitment, from anyone: "I'll...", "I can...", "we'll look into...", "I've taken that as an action", "can you...?"
  answered yes, "might be one for you and Brad to discuss offline". The owner is the person who said they'd do it, or who was asked
  and agreed, named exactly as the speaker is named in the transcript (several names if it's shared, or "TBC"). Due only as said, else "".
Answer with JSON only: {{"topics": [{{"heading": "...", "points": ["..."], "decisions": ["..."]}}], "actions": [{{"action": "...", "owner": "...", "due": "..."}}]}}"""

GROUP = """You take minutes for a civil and water engineering team. Below are the topics noted from each section of one meeting{about}, each with an id.
Group them into numbered agenda items in the meeting's order: one item per subject (topics from different sections about the same
subject go together). Give each item a short heading. Every topic id must be used exactly once. Also write a two or three sentence
summary of the meeting, and the next meeting if one was mentioned (else "").
Answer with JSON only: {{"summary": "...", "items": [{{"heading": "...", "topics": ["t1", "t2"]}}], "next_meeting": "..."}}"""

# Kept for one-section transcripts and older callers: the whole thing in one go.
WHOLE = """You take minutes for a civil and water engineering team. Below are the notes taken from each section of one meeting{about}.
Write the final minutes. Put the topics together into numbered agenda items (merge repeats, keep the meeting's order), keeping every
point, number and standard. Actions: every task someone agreed to do, each starting with a verb, with its owner and due date
exactly as said. Write a two or three sentence summary, and the next meeting if one was mentioned (else "").
Answer with JSON only: {{"summary": "...", "items": [{{"heading": "...", "points": ["..."], "decisions": ["..."]}}],
"actions": [{{"action": "...", "owner": "...", "due": "..."}}], "next_meeting": "..."}}"""


_STR = {"type": "string"}
_LIST = {"type": "array", "items": _STR}
_ITEM = {"type": "object", "properties": {"heading": _STR, "points": _LIST, "decisions": _LIST}, "required": ["heading", "points", "decisions"]}
_ACTION = {"type": "object", "properties": {"action": _STR, "owner": _STR, "due": _STR}, "required": ["action", "owner", "due"]}
# Ollama's structured output: the model can only answer in this shape (no broken JSON).
SECTION_SCHEMA = {"type": "object", "properties": {"topics": {"type": "array", "items": _ITEM}, "actions": {"type": "array", "items": _ACTION}},
                  "required": ["topics", "actions"]}
GROUP_SCHEMA = {"type": "object", "properties": {"summary": _STR, "items": {"type": "array", "items": {
    "type": "object", "properties": {"heading": _STR, "topics": _LIST}, "required": ["heading", "topics"]}}, "next_meeting": _STR},
    "required": ["summary", "items", "next_meeting"]}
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
                            "options": {"num_ctx": NUM_CTX, "temperature": 0.2, "num_predict": 8000},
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
    return [re.sub(r"\s+", " ", str(x)).strip() for x in (v if isinstance(v, list) else []) if str(x).strip()][:80]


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
    return {"summary": str(raw.get("summary") or "").strip()[:1500], "items": items[:40], "actions": actions[:120],
            "next_meeting": str(raw.get("next_meeting") or "").strip()[:200]}


_WORD = re.compile(r"[a-z0-9]+")
_STOP = frozenset("the a an and or of to in on for with at by from is are was were be it that this as we they he she i you".split())


def _words(text: str) -> set[str]:
    return {w for w in _WORD.findall(text.lower()) if w not in _STOP and len(w) > 1}


_NUM = re.compile(r"\d+(?:[.,]\d+)?")


def _alike(a: str, b: str, cut: float = 0.6) -> bool:
    if set(_NUM.findall(a)) != set(_NUM.findall(b)):
        return False   # "600 mm cover" and "750 mm cover" are two facts
    wa, wb = _words(a), _words(b)
    if not wa or not wb:
        return a.strip().lower() == b.strip().lower()
    return len(wa & wb) / min(len(wa), len(wb)) >= cut


def _dedupe(points: list[str]) -> list[str]:
    out: list[str] = []
    for p in points:
        same = next((i for i, q in enumerate(out) if _alike(p, q, 0.85)), None)
        if same is None:
            out.append(p)
        elif len(p) > len(out[same]):
            out[same] = p   # the fuller of two near-identical points
    return out


def owner_name(owner: str, attendees: list[str]) -> str:
    """The action's owner as an attendee's full name: "Silsby, Latham" or "Latham" -> "Latham Silsby"."""
    out = []
    for part in re.split(r"\s*(?:/|&|\band\b|;)\s*", owner or ""):
        part = person(part.strip())
        if not part:
            continue
        low = part.lower()
        hit = next((a for a in attendees if a.lower() == low), None)
        if hit is None:
            firsts = [a for a in attendees if a.split()[0].lower() == low.split()[0]] if low else []
            lasts = [a for a in attendees if a.split()[-1].lower() == low.split()[-1]] if low else []
            hit = firsts[0] if len(firsts) == 1 else lasts[0] if len(lasts) == 1 and " " not in low else None
        out.append(hit or part)
    return ", ".join(dict.fromkeys(out)) or "TBC"


def merge_actions(actions: list[dict[str, Any]], attendees: list[str]) -> list[dict[str, Any]]:
    """Every section's actions, once each: the same task noted in two sections (alike words, same or unknown owner) is kept once."""
    out: list[dict[str, Any]] = []
    for a in actions:
        text = re.sub(r"\s+", " ", str(a.get("action") or "")).strip()
        if not text:
            continue
        who = owner_name(str(a.get("owner") or ""), attendees)
        due = str(a.get("due") or "").strip()
        same = next((x for x in out if _alike(text, x["action"]) and (x["owner"] == who or "TBC" in (x["owner"], who))), None)
        if same is None:
            out.append({"action": text, "owner": who, "due": due})
        else:
            if len(text) > len(same["action"]):
                same["action"] = text
            if same["owner"] == "TBC":
                same["owner"] = who
            same["due"] = same["due"] or due
    return out


def assemble(notes: list[dict[str, Any]], grouping: dict[str, Any], attendees: list[str]) -> dict[str, Any]:
    """12.27: the minutes from the sections' own notes. The model only groups the topics into items; every point, decision and
    action noted is kept (repeats merged), so nothing the sections caught is lost in a final rewrite."""
    topics: dict[str, dict[str, Any]] = {}
    for sec in notes:
        for t in sec.get("topics") or []:
            if isinstance(t, dict) and str(t.get("heading") or "").strip():
                topics[f"t{len(topics) + 1}"] = t
    items, used = [], set()
    for it in grouping.get("items") or []:
        ids = [i for i in (it.get("topics") or []) if i in topics and i not in used] if isinstance(it, dict) else []
        if not ids:
            continue
        used.update(ids)
        items.append({"heading": str(it.get("heading") or topics[ids[0]]["heading"]),
                      "points": _dedupe([p for i in ids for p in _clean_list(topics[i].get("points"))]),
                      "decisions": _dedupe([d for i in ids for d in _clean_list(topics[i].get("decisions"))])})
    for tid, t in topics.items():   # a topic the grouping left out keeps its own item
        if tid not in used:
            items.append({"heading": str(t["heading"]), "points": _dedupe(_clean_list(t.get("points"))), "decisions": _dedupe(_clean_list(t.get("decisions")))})
    actions = merge_actions([a for sec in notes for a in (sec.get("actions") or []) if isinstance(a, dict)], attendees)
    return tidy({"summary": grouping.get("summary") or "", "items": items, "actions": actions, "next_meeting": grouping.get("next_meeting") or ""})


async def make_minutes(text: str, meta: dict[str, Any], progress=lambda done, total: None) -> dict[str, Any]:  # noqa: ANN001
    parts = chunks(text)
    about = f" ({meta.get('title')})" if meta.get("title") else ""
    attendees = [str(a) for a in meta.get("attendees") or []]
    async with httpx.AsyncClient(timeout=900) as client:
        notes = []
        for i, part in enumerate(parts):
            progress(i, len(parts) + 1)
            got = await ask(SECTION.format(n=i + 1, total=len(parts)), part, client, SECTION_SCHEMA)
            notes.append({"section": i + 1, "topics": got.get("topics") or [], "actions": got.get("actions") or []})
        progress(len(parts), len(parts) + 1)
        listing, n = [], 0
        for sec in notes:
            for t in sec["topics"]:
                if isinstance(t, dict) and str(t.get("heading") or "").strip():
                    n += 1
                    listing.append({"id": f"t{n}", "section": sec["section"], "heading": t["heading"], "points": (t.get("points") or [])[:6]})
        grouping = await ask(GROUP.format(about=about), "Topics:\n" + json.dumps(listing, ensure_ascii=False), client, GROUP_SCHEMA) if listing else {}
        progress(len(parts) + 1, len(parts) + 1)
        return assemble(notes, grouping, attendees)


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
