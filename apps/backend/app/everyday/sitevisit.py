"""Site visit mode (12.18): one tap on arriving, the note drafted on leaving.

- **Start** from Home (offered when a calendar event that looks like a site visit is on now) or the Site visit page,
  for a project (any name: a Siris project, or a job's name). It keeps where you started (the phone's location).
- **While there**: notes, photos (with where each was taken) and voice memos (transcribed by SirisAI), all under that
  visit.
- **Leave**: SirisAI's model drafts the site visit note from all of it (what was seen, what was agreed, actions) and
  lists the actions. You edit both, then **Save**: the note goes into Siris (tagged site-visit and the project's
  name, linking [[the project]]) and each action becomes a task naming the project, due in a week unless you say.
  Photos stay in SirisOS under the visit, listed on the project's page.

Kept in site-visits.json, the photos and recordings in site-visits/<visit>/.
"""

from __future__ import annotations

import os
import re
import shutil
from datetime import date, datetime, timedelta
from typing import Any

from app import quiet
from app.everyday.common import llm, now_iso, short_id
from app.hub import sirisai_api
from app.services import json_store

MAX_PHOTO_BYTES = 12 * 1024 * 1024
MAX_AUDIO_BYTES = 10 * 1024 * 1024
KEEP_VISITS = 100
LOOKS_LIKE = re.compile(r"\b(site|inspection|on-?site|walkthrough|walk-through|survey|visit|handover|defects?)\b", re.I)
ACTION_START = re.compile(r"^(todo|to do|action|need to|needs to|follow up|follow-up|check|send|order|book|call|email|fix|get)\b", re.I)


def _path():
    return json_store.data_path("SIRISOS_SITE_VISITS_PATH", "site-visits.json")


def _dir(visit_id: str):
    d = json_store.data_path("SIRISOS_SITE_VISITS_DIR", "site-visits") / visit_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def _load() -> dict[str, Any]:
    doc = json_store.read(_path(), {}) or {}
    doc.setdefault("active", None)
    doc.setdefault("visits", [])
    return doc


def _save(doc: dict[str, Any]) -> None:
    doc["visits"] = doc["visits"][-KEEP_VISITS:]
    json_store.write(_path(), doc)


def _active(doc: dict[str, Any]) -> dict[str, Any]:
    if not doc["active"]:
        raise KeyError("No site visit is on.")
    return doc["active"]


def state() -> dict[str, Any]:
    doc = _load()
    return {"active": doc["active"], "recent": list(reversed(doc["visits"][-10:]))}


def suggestion(events: list[dict[str, Any]], now: datetime) -> dict[str, Any] | None:
    """A calendar event that's on now (or starts within half an hour) and looks like a site visit."""
    for e in events:
        title = str(e.get("title") or e.get("summary") or "")
        if not LOOKS_LIKE.search(title) and not LOOKS_LIKE.search(str(e.get("location") or "")):
            continue
        try:
            start = datetime.fromisoformat(str(e.get("start")).replace("Z", "+00:00"))
            end = datetime.fromisoformat(str(e.get("end") or e.get("start")).replace("Z", "+00:00"))
        except ValueError:
            continue
        if start.tzinfo is None or len(str(e.get("start"))) <= 10:
            continue
        if start - timedelta(minutes=30) <= now <= end:
            return {"project": title[:120], "where": str(e.get("location") or "")[:200], "event": title[:200]}
    return None


def start(project: str, lat: float | None = None, lon: float | None = None, where: str = "") -> dict[str, Any]:
    doc = _load()
    if doc["active"]:
        return doc["active"]
    project = project.strip()
    if not project:
        raise ValueError("Which project is it for?")
    vid = short_id(f"{project}{now_iso()}")
    doc["active"] = {"id": vid, "project": project[:120], "started": now_iso(), "where": where[:200], "lat": lat, "lon": lon,
                     "notes": [], "photos": [], "memos": []}
    _save(doc)
    return doc["active"]


def add_note(text: str) -> dict[str, Any]:
    doc = _load()
    v = _active(doc)
    text = text.strip()
    if not text:
        raise ValueError("Write something first.")
    v["notes"].append({"id": short_id(text + now_iso()), "at": now_iso(), "text": text[:4000]})
    _save(doc)
    return v


def add_photo(data: bytes, lat: float | None = None, lon: float | None = None, caption: str = "") -> dict[str, Any]:
    if len(data) > MAX_PHOTO_BYTES:
        raise ValueError("That photo is too big.")
    if not data.startswith(b"\xff\xd8"):
        raise ValueError("Send a JPEG photo.")
    doc = _load()
    v = _active(doc)
    pid = short_id(f"{len(v['photos'])}{now_iso()}{len(data)}")
    (_dir(v["id"]) / f"{pid}.jpg").write_bytes(data)
    v["photos"].append({"id": pid, "at": now_iso(), "lat": lat, "lon": lon, "caption": caption[:300]})
    _save(doc)
    return v


async def transcribe(hub: Any, audio: bytes, filename: str, content_type: str) -> str:
    c = sirisai_api.connector(hub)
    if c is None:
        raise sirisai_api.SirisAIError("SirisAI isn't connected.", 503)
    r = await sirisai_api.shared_client().post(f"{c.base_url}/siris/voice/transcribe", headers=c.headers(),
                                               files={"file": (filename, audio, content_type)}, timeout=120.0)
    if r.status_code >= 400:
        raise sirisai_api.SirisAIError("SirisAI couldn't transcribe it.", r.status_code)
    return str((r.json() or {}).get("text") or "").strip()


async def add_memo(hub: Any, audio: bytes, filename: str = "memo.webm", content_type: str = "audio/webm") -> dict[str, Any]:
    if len(audio) > MAX_AUDIO_BYTES:
        raise ValueError("That recording is too long.")
    doc = _load()
    v = _active(doc)
    mid = short_id(f"memo{len(v['memos'])}{now_iso()}")
    ext = re.sub(r"[^a-z0-9]", "", filename.rsplit(".", 1)[-1].lower())[:5] or "webm"
    (_dir(v["id"]) / f"{mid}.{ext}").write_bytes(audio)
    try:
        text = await transcribe(hub, audio, filename, content_type)
    except Exception:  # noqa: BLE001 - kept even when it can't be transcribed
        quiet.note()
        text = ""
    doc = _load()
    v = _active(doc)
    v["memos"].append({"id": mid, "at": now_iso(), "file": f"{mid}.{ext}", "text": text})
    _save(doc)
    return v


def photo_path(visit_id: str, photo_id: str):
    """The file of a photo the visits know about. The path is built from the stored ids, never the request's, and
    checked to be inside the site visits folder."""
    doc = _load()
    visits = [*doc["visits"], *([doc["active"]] if doc["active"] else [])]
    visit = next((v for v in visits if v["id"] == visit_id), None)
    photo = next((p for p in (visit or {}).get("photos", []) if p["id"] == photo_id), None)
    if visit is None or photo is None or not re.fullmatch(r"[0-9a-f]{12}", str(visit["id"])) or not re.fullmatch(r"[0-9a-f]{12}", str(photo["id"])):
        raise KeyError("No such photo.")
    base = os.path.realpath(json_store.data_path("SIRISOS_SITE_VISITS_DIR", "site-visits"))
    full = os.path.realpath(os.path.join(base, str(visit["id"]), f"{photo['id']}.jpg"))
    if not full.startswith(base + os.sep) or not os.path.isfile(full):
        raise KeyError("No such photo.")
    return full


def _clock(iso: str) -> str:
    try:
        from app.brief.service import zone

        return f"{datetime.fromisoformat(iso).astimezone(zone()):%I:%M %p}".lstrip("0").lower()
    except ValueError:
        return ""


def _material(v: dict[str, Any]) -> str:
    rows = [(n["at"], f"Note: {n['text']}") for n in v["notes"]] + [(m["at"], f"Voice memo: {m['text']}") for m in v["memos"] if m["text"]]
    rows += [(p["at"], f"Photo: {p['caption']}") for p in v["photos"] if p.get("caption")]
    return "\n".join(f"[{_clock(at)}] {text}" for at, text in sorted(rows))


def plain_actions(v: dict[str, Any]) -> list[str]:
    out = []
    for text in [n["text"] for n in v["notes"]] + [m["text"] for m in v["memos"]]:
        for line in re.split(r"[\n.;]+", text):
            line = line.strip(" -•*")
            if ACTION_START.match(line):
                out.append(re.sub(r"^(todo|to do|action)\s*:?\s*", "", line, flags=re.I)[:200])
    return list(dict.fromkeys(a for a in out if a))[:20]


def _fallback(v: dict[str, Any]) -> str:
    lines = [f"Site visit for {v['project']}" + (f" at {v['where']}" if v.get("where") else "") + ".", ""]
    lines += [f"- {n['text']}" for n in v["notes"]] + [f"- (voice memo) {m['text']}" for m in v["memos"] if m["text"]]
    if v["photos"]:
        lines.append(f"- {len(v['photos'])} photo{'s' if len(v['photos']) != 1 else ''} in SirisOS")
    return "\n".join(lines)


async def finish(hub: Any) -> dict[str, Any]:
    """Draft the note and the actions; nothing is saved until `save`."""
    doc = _load()
    v = _active(doc)
    v["ended"] = v.get("ended") or now_iso()
    material = _material(v)
    note, actions = _fallback(v), plain_actions(v)
    if material:
        answer = await llm(hub, "Write a short site visit note from these notes and voice memos, for an engineer's records. "
                                "Sections: Summary (2-3 sentences), Observations (bullets), Agreed (bullets, only if any), "
                                "then a line 'ACTIONS:' followed by one action per line starting with '- '. Use only what's "
                                f"written; don't invent anything.\n\nProject: {v['project']}\nWhere: {v.get('where') or 'not given'}\n\n{material}",
                           "site-visit-note", timeout=90.0)
        if answer:
            body, _, tail = answer.partition("ACTIONS:")
            note = body.strip() or note
            found = [ln.strip(" -•*\t") for ln in tail.splitlines() if ln.strip(" -•*\t")]
            actions = found[:20] or actions
    v["draft"] = {"note": note, "actions": actions}
    _save(doc)
    return v


async def save(hub: Any, note: str, actions: list[str], due: str | None = None) -> dict[str, Any]:
    doc = _load()
    v = _active(doc)
    v["ended"] = v.get("ended") or now_iso()
    day = datetime.fromisoformat(v["started"]).date()
    title = f"Site visit {v['project']} {day.isoformat()}"
    photos = f"\n\n{len(v['photos'])} photo{'s' if len(v['photos']) != 1 else ''} in SirisOS (Site visit, {day:%d %b %Y})." if v["photos"] else ""
    body = f"Project: [[{v['project']}]]\n" + (f"Where: {v['where']}\n" if v.get("where") else "") + f"\n{note.strip()}{photos}"
    if actions:
        body += "\n\n## Actions\n" + "\n".join(f"- [ ] {a}" for a in actions)
    filed = None
    try:
        saved = await sirisai_api.post(hub, "/siris/brain/capture", json={"title": title, "text": body, "tags": ["site-visit", v["project"]]}, timeout=60.0)
        filed = (saved or {}).get("title") or title
    except sirisai_api.SirisAIError:
        filed = None
    from app.tasks import service as tasks
    from app.tasks import store

    due = due or (date.today() + timedelta(days=7)).isoformat()
    made = []
    for a in actions:
        a = a.strip()
        if a:
            t = tasks.add(store.Task(title=f"{v['project']}: {a}"[:300], due=due, area="work",
                                     notes=f"From the site visit on {day:%d %b %Y}."))
            made.append(t.id)
    v.update({"note": note, "actions": actions, "filed": filed, "tasks": made})
    v.pop("draft", None)
    doc["visits"].append(v)
    doc["active"] = None
    _save(doc)
    return {"visit": v, "filed": filed, "tasks": len(made),
            "text": (f"Filed in Siris as \"{filed}\"" if filed else "Siris didn't answer, so the note is kept here only") + f"; {len(made)} task{'s' if len(made) != 1 else ''} added."}


def cancel() -> None:
    doc = _load()
    v = doc["active"]
    if v:
        shutil.rmtree(json_store.data_path("SIRISOS_SITE_VISITS_DIR", "site-visits") / v["id"], ignore_errors=True)
    doc["active"] = None
    _save(doc)


def for_project(project: str) -> list[dict[str, Any]]:
    low = project.strip().lower()
    return [{"id": v["id"], "started": v["started"], "where": v.get("where"), "photos": v["photos"], "filed": v.get("filed"),
             "actions": v.get("actions") or []} for v in reversed(_load()["visits"]) if v["project"].lower() == low]
