"""The work register (12.107.0): the decisions, reviews, advice and learnings Brad kept in a spreadsheet, now a tab in Work.

- **Entries** keep whatever fields they came with. The four kinds have their own; a heading the spreadsheet adds becomes a
  field of its kind, and a sheet SirisOS doesn't know becomes a kind of its own.
- **Importing** takes what's in the file as it is, wrong dates included. Each entry remembers what it said in the file, so a
  newer copy brings in new entries and changes, and leaves alone anything changed here since, or deleted here.
- **Pictures** aren't matched to entries by themselves: some sit far from the one they belong to. Each waits with a
  suggestion until you say (`tray`), and so does a row that isn't an entry, such as a caption.
- **New learnings** are notes in Siris, not entries (Brad's choice, 2026-12-30): `save_note`.
- **What SirisAI notices** (docs/work-register.md there), in his notes or a chat, goes straight in as an entry with `needs`: what
  Home asks Brad to fill in. Saving it finishes it, and deleting it turns it down. SirisAI is told what became of each; if it's away, `answers` keeps what to tell it.

Kept in register.json (SIRISOS_REGISTER_PATH), with the pictures beside it in register-pictures/.
"""

from __future__ import annotations

import copy
import difflib
import hashlib
import logging
import os
import re
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from statistics import median
from typing import Any

from app.hub import sirisai_api
from app.hub.service import Hub
from app.register import sheet as reader
from app.services import json_store

log = logging.getLogger(__name__)

F = dict[str, str]


def _f(key: str, label: str, type: str = "text") -> F:  # noqa: A002
    return {"key": key, "label": label, "type": type}


# Each kind's fields, in the order they're shown. `main` is what the entry says; `title` is what it's about.
KINDS: dict[str, dict[str, Any]] = {
    "decision": {"label": "Decisions", "one": "Decision", "main": "description", "fields": [
        _f("date", "Date", "date"), _f("project", "Project"), _f("description", "Decision", "long"), _f("action", "Action", "long"),
        _f("reviewed_by", "Reviewed by"), _f("reviewed_date", "Reviewed on", "date"), _f("closed_out", "Closed out", "date")]},
    "review": {"label": "Reviews and checks", "one": "Review", "main": "outcome", "fields": [
        _f("date", "Date", "date"), _f("project", "Project"), _f("client", "Client"), _f("stage", "Project stage"), _f("topic", "Topic"),
        _f("reviewer", "Reviewer"), _f("outcome", "Outcome", "long")]},
    "advice": {"label": "Advice", "one": "Advice", "main": "advice", "fields": [
        _f("date", "Date", "date"), _f("project", "Project"), _f("topic", "Topic"), _f("advice", "Advice", "long"), _f("person", "Person"), _f("company", "Company"),
        _f("role", "Role"), _f("sector", "Sector"), _f("area", "Area"), _f("source", "Source"), _f("examples", "Examples")]},
    "learning": {"label": "Learnings", "one": "Learning", "main": "learning", "note": True, "fields": [
        _f("date", "Date", "date"), _f("topic", "Topic"), _f("specific_topic", "Specific topic"), _f("learning", "Learning", "long"),
        _f("evidence", "Evidence", "long"), _f("person", "Person"), _f("company", "Company"), _f("role", "Role"), _f("area", "Area")]},
}
_SHEETS = (("decision", "decision"), ("review", "review"), ("advice", "advice"), ("learning", "learning"), ("lesson", "learning"))
_SAME = {"decision": {"decision": "description"}, "review": {"project_stage": "stage"}, "advice": {}, "learning": {"lesson": "learning"}}
MOST = 5000
LONG = 6000
MAX_PICTURE = 15 * 1024 * 1024
ALIKE, CHANGED = 0.86, 0.6
PICTURE_ID = re.compile(r"^[0-9a-f]{12}$")
SHOWN = set(reader.TYPES)


def _path() -> Path:
    return json_store.data_path("SIRISOS_REGISTER_PATH", "register.json")


def load() -> dict[str, Any]:
    raw = json_store.read(_path(), {})
    doc = raw if isinstance(raw, dict) else {}
    for key in ("entries", "pictures", "rows", "gone", "answers", "seen"):
        if not isinstance(doc.get(key), list):
            doc[key] = []
    for key in ("extra", "kinds"):
        if not isinstance(doc.get(key), dict):
            doc[key] = {}
    return doc


def save(doc: dict[str, Any]) -> None:
    json_store.write(_path(), doc)


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


def kinds(doc: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """The kinds there are, each with any fields the spreadsheet added."""
    every = {**KINDS, **doc["kinds"]}
    return {k: {**v, "fields": [*v["fields"], *doc["extra"].get(k, [])]} for k, v in every.items()}


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", re.sub(r"\(.*?\)", "", text.lower())).strip("_")[:40] or "field"


def _plain(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def alike(a: str, b: str) -> float:
    a, b = _plain(a)[:1500], _plain(b)[:1500]
    if not a or not b:
        return 0.0
    return 1.0 if a == b else difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()


def same(a: str, b: str) -> bool:
    """The same thing said, give or take a word. Two that differ by a number (chainage 100 and 200) are two things."""
    return re.findall(r"\d+", a) == re.findall(r"\d+", b) and alike(a, b) >= ALIKE


def _day(text: str) -> str:
    """A date typed as text (12/3/2026, day first), as the rest are. Anything else stays as it was written."""
    m = re.fullmatch(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4}|\d{2})", text.strip())
    if not m:
        return text
    d, mo, y = (int(x) for x in m.groups())
    try:
        return date(y + 2000 if y < 100 else y, mo, d).isoformat()
    except ValueError:
        return text


def _real(text: str | None) -> date | None:
    try:
        return date.fromisoformat(text or "")
    except ValueError:
        return None


# -- importing ---------------------------------------------------------------------------------------------------------

def _kind_for(doc: dict[str, Any], s: reader.Sheet) -> str:
    title = s.title.lower()
    for word, kind in _SHEETS:
        if word in title:
            return kind
    kind = f"k_{slug(s.title)}"
    if kind not in doc["kinds"]:
        written = {c: sum(len(r.values.get(c, "")) for r in s.rows) for c in s.headings}
        fields = [_f("date" if h.lower() == "date" else f"x_{slug(h)}", h, "date" if h.lower() == "date" else "long" if written[c] > 60 * max(len(s.rows), 1) else "text")
                  for c, h in s.headings.items()]
        main = max((c for c in s.headings), key=lambda c: written[c])
        doc["kinds"][kind] = {"label": s.title, "one": s.title, "main": fields[list(s.headings).index(main)]["key"], "fields": fields}
    return kind


def _columns(doc: dict[str, Any], kind: str, s: reader.Sheet) -> tuple[dict[int, str], list[str]]:
    """Which field each column is, and the headings that are new to this kind."""
    known = {f["key"]: f for f in kinds(doc)[kind]["fields"]}
    out: dict[int, str] = {}
    added = []
    for column, label in s.headings.items():
        key = slug(label)
        key = _SAME.get(kind, {}).get(key, key)
        if key not in known:
            key = f"x_{slug(label)}" if "(" not in label else f"x_{slug(label.replace('(', '').replace(')', ''))}"
        if key not in known:
            doc["extra"].setdefault(kind, []).append(_f(key, label, "long" if max((len(r.values.get(column, "")) for r in s.rows), default=0) > 80 else "text"))
            known[key] = doc["extra"][kind][-1]
            added.append(label)
        if key in out.values():   # two headings that come to the same field: the second keeps its own name
            key = f"x_{slug(label)}_{column}"
            if key not in known:
                doc["extra"].setdefault(kind, []).append(_f(key, label))
                known[key] = doc["extra"][kind][-1]
        out[column] = key
    return out, added


def _whole(fields: dict[str, str]) -> str:
    return " ".join(fields[k] for k in sorted(fields))


def bring_in(doc: dict[str, Any], book: reader.Book, now: datetime, keep_picture: Any = None) -> dict[str, Any]:
    """Put a workbook into `doc`. `keep_picture(id, picture)` stores one; without it nothing is written (a look first)."""
    stamp = now.isoformat(timespec="seconds")
    report: dict[str, Any] = {"sheets": [], "pictures": 0, "rows": 0, "warnings": list(book.warnings)}
    seen = set(doc["seen"])
    at: dict[str, dict[int, str]] = {}
    for s in book.sheets:
        line = {"title": s.title, "kind": None, "new": 0, "changed": 0, "kept_yours": 0, "same": 0, "deleted": 0, "empty": s.empty, "headings": [], "pictures": len(s.pictures)}
        if s.rows:
            kind = _kind_for(doc, s)
            columns, line["headings"] = _columns(doc, kind, s)
            line["kind"], line["label"] = kind, kinds(doc)[kind]["label"]
            _entries(doc, kind, s, columns, stamp, line, at.setdefault(s.title, {}))
        for row, text in s.other:
            mark = f"row:{s.title}:{_plain(text)[:200]}"
            if mark not in seen:
                seen.add(mark)
                doc["rows"].append({"id": _new_id("row"), "sheet": s.title, "row": row, "text": text[:LONG]})
                report["rows"] += 1
        for p in s.pictures:
            report["pictures"] += _keep(doc, p, s.title, at.get(s.title, {}), seen, keep_picture)
        report["sheets"].append(line)
    for p in book.loose:
        report["pictures"] += _keep(doc, p, "", {}, seen, keep_picture)
    doc["seen"] = sorted(seen)
    if len(doc["entries"]) > MOST:
        raise ValueError(f"That's more than the {MOST:,} entries the register holds.")
    return report


def _entries(doc: dict[str, Any], kind: str, s: reader.Sheet, columns: dict[int, str], stamp: str, line: dict[str, Any], at: dict[int, str]) -> None:
    main = kinds(doc)[kind]["main"]
    dates = {f["key"] for f in kinds(doc)[kind]["fields"] if f["type"] == "date"}
    rows = [(r, {columns[c]: (_day(v) if columns[c] in dates else v)[:LONG] for c, v in r.values.items()}) for r in s.rows]
    mine = [e for e in doc["entries"] if e["kind"] == kind]
    before = [e for e in mine if e.get("imported") is not None]
    left = []
    for r, new in rows:   # the ones that haven't changed in the file
        unchanged = next((e for e in before if e["imported"] == new), None)
        if unchanged is None:
            left.append((r, new))
            continue
        before.remove(unchanged)
        unchanged.update(row=r.row, number=r.number)
        at[r.row] = unchanged["id"]
        line["same"] += 1
    # Changed in the file: the closest one, if it's still in its place there or on its date (or hardly changed at all).
    pairs = sorted(((_close(e["imported"], new, main), i, e["id"]) for i, (r, new) in enumerate(left) for e in before
                    if e["imported"].get("date") == new.get("date") or (r.number and e.get("number") == r.number) or same(e["imported"].get(main, ""), new.get(main, ""))), reverse=True)
    taken: dict[int, dict[str, Any]] = {}
    for score, i, entry_id in pairs:
        if score >= CHANGED and i not in taken and not any(e["id"] == entry_id for e in taken.values()):
            taken[i] = next(e for e in before if e["id"] == entry_id)
    for i, (r, new) in enumerate(left):
        e = taken.get(i)
        if e is None:
            if any(g["kind"] == kind and (g["fields"] == new or (g["fields"].get("date") == new.get("date") and same(_whole(g["fields"]), _whole(new)))) for g in doc["gone"]):
                line["deleted"] += 1
                continue
            # Typed in here as well as in the file, or found in his notes (where the date can differ): it's the same entry.
            e = next((x for x in mine if x.get("imported") is None and (x.get("draft") or x["fields"].get("date") == new.get("date")) and new.get(main)
                      and same(x["fields"].get(main, ""), new[main])), None)
            if e is not None:
                waiting = e.get("needs") is not None   # not looked at yet: the file knows better, and nothing's left to ask
                e.update(imported=new, row=r.row, number=r.number, fields={**e["fields"], **new} if waiting else {**new, **e["fields"]}, needs=None)
                if waiting:
                    _answer(doc, e["draft"], "completed", e["id"], e["fields"])
                at[r.row] = e["id"]
                line["same"] += 1
                continue
            e = {"id": _new_id("ent"), "kind": kind, "fields": dict(new), "imported": new, "row": r.row, "number": r.number, "pictures": [], "from": "spreadsheet", "added_at": stamp}
            doc["entries"].append(e)
            line["new"] += 1
        else:
            clash = False
            for key in {*e["imported"], *new}:
                was, now = e["imported"].get(key), new.get(key)
                if was == now:
                    continue
                if e["fields"].get(key) == was:   # not touched here: the file's
                    if now is None:
                        e["fields"].pop(key, None)
                    else:
                        e["fields"][key] = now
                elif e["fields"].get(key) != now:
                    clash = True
            e.update(imported=new, row=r.row, number=r.number)
            line["kept_yours" if clash else "changed"] += 1
        at[r.row] = e["id"]


def _close(old: dict[str, str], new: dict[str, str], main: str) -> float:
    said = alike(old.get(main, ""), new.get(main, ""))
    return max(said, alike(_whole(old), _whole(new))) if said or not (old.get(main) and new.get(main)) else 0.0


def _keep(doc: dict[str, Any], p: reader.Picture, title: str, at: dict[int, str], seen: set[str], keep_picture: Any) -> int:
    mark = f"picture:{p.digest}"
    if mark in seen:
        return 0
    seen.add(mark)
    near = max((r for r in at if p.row is not None and p.row - 3 <= r <= p.row), default=None)
    one = {"id": uuid.uuid4().hex[:12], "ext": p.ext if re.fullmatch(r"[a-z0-9]{1,5}", p.ext) else "bin", "sheet": title, "row": p.row, "near": at[near] if near is not None else None}
    if keep_picture:
        keep_picture(one, p.data)
    doc["pictures"].append(one)
    return 1


def import_file(raw: bytes, now: datetime, look: bool = False) -> dict[str, Any]:
    """Bring a spreadsheet in, or say what that would do (`look`)."""
    book = reader.read(raw)
    if not any(s.rows for s in book.sheets):
        raise ValueError("There are no entries in that file: no sheet has a row of headings with entries under it.")
    doc = load()
    if look:
        return bring_in(copy.deepcopy(doc), book, now)
    report = bring_in(doc, book, now, lambda one, data: _write_picture(one, data))
    save(doc)
    return report


# -- pictures ----------------------------------------------------------------------------------------------------------

def _folder() -> str:
    return os.path.normpath(str(_path().parent / "register-pictures"))


def _file(one: dict[str, Any]) -> Path:
    if not PICTURE_ID.fullmatch(str(one.get("id"))) or not re.fullmatch(r"[a-z0-9]{1,5}", str(one.get("ext"))):
        raise LookupError(one.get("id"))
    folder = _folder()
    found = os.path.normpath(os.path.join(folder, f"{one['id']}.{one['ext']}"))
    if not found.startswith(folder + os.sep):
        raise LookupError(one["id"])
    return Path(found)


def _write_picture(one: dict[str, Any], data: bytes) -> None:
    path = _file(one)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def _picture(doc: dict[str, Any], picture_id: str) -> dict[str, Any]:
    for one in doc["pictures"]:
        if one["id"] == picture_id:
            return one
    raise KeyError(picture_id)


def picture_file(picture_id: str) -> tuple[Path, str]:
    one = _picture(load(), picture_id)
    path = _file(one)
    if not path.is_file():
        raise KeyError(picture_id)
    return path, reader.TYPES.get(one["ext"], "application/octet-stream")


def _type_of(raw: bytes) -> str | None:
    for start, ext in ((b"\x89PNG", "png"), (b"\xff\xd8\xff", "jpg"), (b"GIF8", "gif"), (b"BM", "bmp")):
        if raw.startswith(start):
            return ext
    return "webp" if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP" else None


def add_picture(entry_id: str, raw: bytes) -> dict[str, Any]:
    ext = _type_of(raw)
    if ext is None:
        raise ValueError("Send a photo or picture: JPEG, PNG, GIF or WebP.")
    if len(raw) > MAX_PICTURE:
        raise ValueError("That picture is over 15 MB.")
    doc = load()
    entry = _entry(doc, entry_id)
    one = {"id": uuid.uuid4().hex[:12], "ext": ext, "sheet": "", "row": None, "near": None}
    _write_picture(one, raw)
    doc["pictures"].append(one)
    entry["pictures"] = [*entry.get("pictures", []), one["id"]]
    save(doc)
    return one


def place_picture(picture_id: str, entry_id: str | None) -> None:
    """Put a picture on an entry, move it to another, or take it off (back to the tray)."""
    doc = load()
    _picture(doc, picture_id)
    to = _entry(doc, entry_id) if entry_id else None
    for e in doc["entries"]:
        if picture_id in e.get("pictures", []):
            e["pictures"] = [p for p in e["pictures"] if p != picture_id]
    if to is not None:
        to["pictures"] = [*to.get("pictures", []), picture_id]
    save(doc)


def remove_picture(picture_id: str) -> None:
    doc = load()
    one = _picture(doc, picture_id)
    doc["pictures"] = [p for p in doc["pictures"] if p["id"] != picture_id]
    for e in doc["entries"]:
        e["pictures"] = [p for p in e.get("pictures", []) if p != picture_id]
    save(doc)
    try:
        _file(one).unlink(missing_ok=True)
    except (OSError, LookupError):
        log.warning("Couldn't remove a register picture's file")


# -- entries -----------------------------------------------------------------------------------------------------------

def _entry(doc: dict[str, Any], entry_id: str) -> dict[str, Any]:
    for e in doc["entries"]:
        if e["id"] == entry_id:
            return e
    raise KeyError(entry_id)


def _clean(doc: dict[str, Any], kind: str, fields: dict[str, Any]) -> dict[str, str]:
    known = kinds(doc).get(kind)
    if known is None:
        raise ValueError("Say what kind of entry it is.")
    allowed = {f["key"]: f for f in known["fields"]}
    out = {}
    for key, value in fields.items():
        if key not in allowed:
            continue
        text = str(value if value is not None else "").strip()
        if len(text) > LONG:
            raise ValueError(f"{allowed[key]['label']} is over {LONG:,} characters.")
        out[key] = text
    return out


def add(kind: str, fields: dict[str, Any], now: datetime, came_from: str = "you") -> dict[str, Any]:
    doc = load()
    clean = {k: v for k, v in _clean(doc, kind, fields).items() if v}
    if not (clean.get(kinds(doc)[kind]["main"]) or (kind == "review" and clean.get("topic"))):   # its outcome can come later
        raise ValueError(f"Write the {kinds(doc)[kind]['one'].lower()} first.")
    if len(doc["entries"]) >= MOST:
        raise ValueError(f"The register holds {MOST:,} entries.")
    e = {"id": _new_id("ent"), "kind": kind, "fields": clean, "imported": None, "pictures": [], "from": came_from, "added_at": now.isoformat(timespec="seconds")}
    doc["entries"].append(e)
    save(doc)
    return e


def change(entry_id: str, fields: dict[str, Any] | None = None, date_ok: bool | None = None, done: bool = False) -> dict[str, Any]:
    """Only the fields given change; an empty one is taken off. Changing one that was waiting for details finishes it, and so
    does `done`, with or without them all."""
    doc = load()
    e = _entry(doc, entry_id)
    for key, value in _clean(doc, e["kind"], fields or {}).items():
        if value:
            e["fields"][key] = value
        else:
            e["fields"].pop(key, None)
    if not e["fields"] and not e.get("pictures"):
        raise ValueError("That would leave nothing in it. Delete the entry instead.")
    if date_ok is not None:
        e["date_ok"] = e["fields"].get("date") if date_ok else None
    waiting = e.get("needs") is not None
    if fields or done:
        e["needs"] = None
        if e.get("draft") and (fields or waiting):
            _answer(doc, e["draft"], "completed" if waiting else "changed", e["id"], e["fields"])
    save(doc)
    return e


def remove(entry_id: str) -> None:
    """Gone from here, and not brought back by the next import. Its pictures go back to the tray."""
    doc = load()
    e = _entry(doc, entry_id)
    doc["entries"] = [x for x in doc["entries"] if x["id"] != entry_id]
    if e.get("imported") is not None:
        doc["gone"].append({"id": e["id"], "kind": e["kind"], "fields": e["imported"]})
    if e.get("draft"):
        _answer(doc, e["draft"], "declined", None, {})
    save(doc)


def settle_row(row_id: str, kind: str | None, now: datetime) -> dict[str, Any] | None:
    """A row that wasn't an entry: make it one, or (no kind) put it aside for good."""
    doc = load()
    row = next((r for r in doc["rows"] if r["id"] == row_id), None)
    if row is None:
        raise KeyError(row_id)
    if kind is not None and kind not in kinds(doc):
        raise ValueError("Say what kind of entry it is.")
    doc["rows"] = [r for r in doc["rows"] if r["id"] != row_id]
    e = None
    if kind:
        e = {"id": _new_id("ent"), "kind": kind, "fields": {kinds(doc)[kind]["main"]: row["text"]}, "imported": None, "pictures": [], "from": "spreadsheet",
             "added_at": now.isoformat(timespec="seconds")}
        doc["entries"].append(e)
    save(doc)
    return e


def odd_dates(entries: list[dict[str, Any]], today: date) -> dict[str, str]:
    """Dates that look like a slip of the finger, with why: one nowhere near today, or a good part of a year away from the
    entries on both sides of it in the spreadsheet. Only pointed out: it's Brad's to change."""
    out: dict[str, str] = {}
    by_kind: dict[str, list[tuple[dict[str, Any], date]]] = {}
    for e in entries:
        on = _real(e["fields"].get("date"))
        if on is None:
            if e["fields"].get("date"):
                out[e["id"]] = "That isn't a date."
        elif on.year < 2000 or (on - today).days > 366:
            out[e["id"]] = f"The year is {on.year}."
        elif e.get("row") and e["fields"].get("date") == (e.get("imported") or {}).get("date"):
            by_kind.setdefault(e["kind"], []).append((e, on))
    for rows in by_kind.values():
        rows.sort(key=lambda x: x[0]["row"])
        for i, (e, on) in enumerate(rows):
            before, after = [d for _, d in rows[max(0, i - 2):i]], [d for _, d in rows[i + 1:i + 3]]
            if not before or not after:
                continue
            near = date.fromordinal(int(median(d.toordinal() for d in before + after)))
            if (on < min(before + after) and (near - on).days > 270) or (on > max(before + after) and (on - near).days > 270):
                out[e["id"]] = f"The entries around it are from {near:%B %Y}."
    ok = {e["id"] for e in entries if e.get("date_ok") and e["date_ok"] == e["fields"].get("date")}
    return {k: v for k, v in out.items() if k not in ok}


def overview(today: date) -> dict[str, Any]:
    doc = load()
    odd = odd_dates(doc["entries"], today)
    exts = {p["id"]: p for p in doc["pictures"]}
    show = lambda p: {"id": p["id"], "shown": p["ext"] in SHOWN, "sheet": p["sheet"], "row": p["row"], "near": p["near"]}  # noqa: E731
    placed = {p for e in doc["entries"] for p in e.get("pictures", [])}
    ids = {e["id"] for e in doc["entries"]}
    return {
        "kinds": [{"id": k, "label": v["label"], "one": v["one"], "main": v["main"], "note": bool(v.get("note")), "fields": v["fields"]} for k, v in kinds(doc).items()],
        "entries": [{"id": e["id"], "kind": e["kind"], "number": e.get("number") or None, "fields": e["fields"], "from": e["from"], "added_at": e["added_at"],
                     "pictures": [show(exts[p]) for p in e.get("pictures", []) if p in exts], "odd_date": odd.get(e["id"]),
                     "waiting": e.get("needs") is not None, "note": (e.get("found") or {}).get("note")}
                    for e in doc["entries"]],
        "tray": {"pictures": [{**show(p), "near": p["near"] if p["near"] in ids else None} for p in doc["pictures"] if p["id"] not in placed], "rows": doc["rows"]},
    }


# -- learnings: notes in Siris ------------------------------------------------------------------------------

def note_text(kind: str, fields: dict[str, str]) -> tuple[str, str]:
    """A learning as a note: what it's about, and everything written, in his words."""
    k = KINDS[kind]
    said = fields[k["main"]]
    about = fields.get("specific_topic") or fields.get("topic") or ""
    first = " ".join(re.sub(r"[#*_`>\[\]|\\/:?\"<>]", "", said.split("\n")[0]).split()[:9]).rstrip(".,;:!?")
    about = re.sub(r"[#*_`>\[\]|\\/:?\"<>]", " ", about).strip()
    title = f"{about} – {first}" if about and about.lower() not in first.lower() else first
    lines = [f"**Lesson:** {said}", ""]
    lines += [f"- {f['label']}: {fields[f['key']]}" for f in k["fields"] if f["key"] != k["main"] and fields.get(f["key"])]
    return title[:110].strip(), "\n".join(lines).strip()


def search(query: str) -> list[dict[str, Any]]:
    """For the search over everything: each entry that has it, with what it says and what it's about."""
    from app.search.service import hit, matches

    doc = load()
    every, out = kinds(doc), []
    for e in doc["entries"]:
        k, f = every.get(e["kind"]), e["fields"]
        if k and matches(query, *f.values()):
            said = f.get(k["main"]) or f.get("topic") or k["one"]
            out.append(hit(query, said[:120], " · ".join(x for x in (k["one"], f.get("date"), f.get("project") or f.get("topic")) if x),
                           url=f"/register?entry={e['id']}", kind="register", extra=tuple(f.values())))
    return out


async def save_note(hub: Hub, kind: str, fields: dict[str, Any]) -> dict[str, Any]:
    if not KINDS.get(kind, {}).get("note"):
        raise ValueError("Only learnings are saved as notes.")
    clean = {k: v for k, v in _clean(load(), kind, fields).items() if v}
    if not clean.get(KINDS[kind]["main"]):
        raise ValueError(f"Write the {KINDS[kind]['one'].lower()} first.")
    title, text = note_text(kind, clean)
    saved = await sirisai_api.post(hub, "/siris/brain/capture", json={"title": title, "text": text, "tags": ["work", kind]}, timeout=60.0)
    return {"note": saved.get("title") if isinstance(saved, dict) and saved.get("title") else title}


# -- drafts from SirisAI -----------------------------------------------------------------------------------------------

DRAFTS = "/siris/hub/v1/register/drafts"
# What's drafted, and the field each always has. Learnings are notes, so a draft of one (4.138.0 sent them) is ignored.
DRAFTED = {"decision": "description", "advice": "advice", "review": "topic"}
THEIRS = {"stage": "project_stage"}   # the names SirisAI has for fields of ours, where they differ
TALK = {"chat", "debrief", "meeting"}   # anything else it drafts from is something written down in Siris


def _answer(doc: dict[str, Any], draft_id: str, outcome: str, entry_id: str | None, fields: dict[str, str]) -> None:
    doc["answers"] = [a for a in doc["answers"] if a["draft"] != draft_id]
    doc["answers"].append({"draft": draft_id, "outcome": outcome, "entry_id": entry_id, "fields": {THEIRS.get(k, k): v for k, v in fields.items()}})


async def tell(hub: Hub) -> None:
    """Tell SirisAI what became of its drafts. What can't be told now is told next time."""
    for a in load()["answers"]:
        body = {"outcome": a["outcome"], "entry_id": a["entry_id"], "fields": a["fields"]}
        try:
            r = await sirisai_api.raw(hub, "POST", f"{DRAFTS}/{a['draft']}", timeout=20.0, json=body)
        except sirisai_api.SirisAIError:
            return
        if r.status_code < 300 or r.status_code == 404:
            doc = load()
            doc["answers"] = [x for x in doc["answers"] if x != a]
            save(doc)


def _one_review(a: dict[str, str], b: dict[str, str]) -> bool:
    """The same review: a topic comes up more than once, so it's the same job on the same day too."""
    return all(a.get(k) and b.get(k) and _plain(a[k]) == _plain(b[k]) for k in ("project", "date"))


def _note_of(source: dict[str, Any]) -> str | None:
    """The note it was found in, by title, to open it."""
    if source.get("type") == "decision_log":
        return "Decision Log"
    if source.get("type") in TALK or not source.get("ref"):
        return None
    return re.sub(r"\.md$", "", str(source["ref"]).split("/")[-1])[:200] or None


def _take_in(doc: dict[str, Any], waiting: list[Any], now: datetime) -> bool:
    """Put what SirisAI noticed in the register, each asking for what it couldn't tell. One already here isn't added again,
    and one like an entry Brad deleted stays out. An entry still waiting picks up details SirisAI has found since."""
    known, answered, changed = kinds(doc), {a["draft"] for a in doc["answers"]}, False
    mine = {e["draft"]: e for e in doc["entries"] if e.get("draft")}
    for d in waiting:
        kind, main = d.get("kind"), DRAFTED.get(d.get("kind"))
        if not main or not re.fullmatch(r"[\w-]{1,80}", str(d.get("id"))) or d["id"] in answered:
            continue
        said, asked, source = d.get("fields") or {}, [*(d.get("missing") or []), "project"], d.get("source") or {}   # Brad wants a project with every one
        fields = {f["key"]: str(said[THEIRS.get(f["key"], f["key"])])[:LONG] for f in known[kind]["fields"] if said.get(THEIRS.get(f["key"], f["key"]))}
        if not fields.get(main):
            continue
        e = mine.get(d["id"])
        if e:
            if e.get("needs") is None:   # finished here, and SirisAI still has it waiting: say so again
                _answer(doc, d["id"], "completed", e["id"], e["fields"])
                changed = True
            elif new := {k: v for k, v in fields.items() if not e["fields"].get(k)}:
                e["fields"].update(new)
                changed = True
            continue
        changed = True

        def is_it(there: dict[str, str]) -> bool:
            return same(there.get(main, ""), fields[main]) and (kind != "review" or _one_review(there, fields))  # noqa: B023

        here = next((x for x in doc["entries"] if x["kind"] == kind and is_it(x["fields"])), None)
        if here:
            _answer(doc, d["id"], "completed", here["id"], here["fields"])
        elif any(g["kind"] == kind and is_it(g["fields"]) for g in doc["gone"]):
            _answer(doc, d["id"], "declined", None, {})
        elif len(doc["entries"]) < MOST:
            note = _note_of(source)
            doc["entries"].append({
                "id": f"ent_{hashlib.sha256(d['id'].encode()).hexdigest()[:10]}",   # the same if two screens ask at once
                "kind": kind, "fields": fields, "imported": None, "pictures": [], "from": "Siris" if source.get("type") not in TALK else "SirisAI", "added_at": now.isoformat(timespec="seconds"),
                "draft": d["id"], "needs": [f["key"] for f in known[kind]["fields"] if THEIRS.get(f["key"], f["key"]) in asked],
                "found": {"quote": str(d.get("quote") or "")[:LONG], "where": str(source.get("label") or "SirisAI")[:200], "on": source.get("date") or None, "note": note}})
    return changed


async def drafts(hub: Hub, now: datetime) -> list[dict[str, Any]]:
    """Take in what SirisAI has noticed, and give every entry still waiting for Brad to fill in the rest, newest first."""
    await tell(hub)
    got = await sirisai_api.get(hub, DRAFTS, params={"status": "waiting"})
    if isinstance(got, dict) and got.get("guest_mode"):
        return []
    if isinstance(got, dict) and got.get("on", True):
        doc = load()
        if _take_in(doc, [d for d in got.get("drafts") or [] if isinstance(d, dict)], now):
            save(doc)
            await tell(hub)
    out = [{"id": e["id"], "kind": e["kind"], "fields": e["fields"], "missing": [k for k in e["needs"] if not e["fields"].get(k)], **e["found"]}
           for e in load()["entries"] if e.get("needs") is not None]
    return sorted(out, key=lambda x: x["on"] or "", reverse=True)


def now_utc() -> datetime:
    return datetime.now(timezone.utc)
