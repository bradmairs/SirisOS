"""Meeting minutes (12.17). See minutes.py.

    GET    /api/v1/engineering/minutes               every meeting minuted, newest first
    POST   /api/v1/engineering/minutes               multipart: file (Teams .vtt/.docx, or .txt) or transcript (text), and
                                                     title, project, date, time, location, chair, minute_taker, attendees, apologies
    GET    /api/v1/engineering/minutes/{id}          one: its details, the minutes (or how far along they are) and what Siris learned
    PATCH  /api/v1/engineering/minutes/{id}          {meta?, minutes?}: corrections before you download
    POST   /api/v1/engineering/minutes/{id}/redo     write the minutes again from the transcript
    POST   /api/v1/engineering/minutes/{id}/learn    send it to SirisAI to learn from again
    GET    /api/v1/engineering/minutes/{id}/link     a download link for the Word document (12 hours; it opens without signing in,
                                                     so it works from the iPhone home-screen app)
    GET    /api/v1/engineering/minutes/{id}/docx     the Word document (signed in, or ?link=)
    DELETE /api/v1/engineering/minutes/{id}
"""

from __future__ import annotations

import hashlib
import hmac
import re
import threading
import time
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Path, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.auth import require_user
from app.engineering import minutes, minutes_docx
from app.secrets_config import jwt_secret

router = APIRouter(prefix="/api/v1/engineering/minutes", tags=["engineering"])
MID = r"^m_[0-9a-f]{10}$"
MAX_UPLOAD = 8 * 1024 * 1024
LINK_HOURS = 12


def _one(mid: str) -> dict[str, Any]:
    try:
        return minutes.load(mid)
    except (KeyError, FileNotFoundError):
        raise HTTPException(status_code=404, detail="No such minutes.") from None


def _view(doc: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in doc.items() if k != "transcript"} | {"transcript_chars": len(doc.get("transcript") or ""),
                                                                   "transcript_start": (doc.get("transcript") or "")[:600]}


@router.get("", dependencies=[Depends(require_user)])
def listing() -> list[dict[str, Any]]:
    return minutes.listing()


def _names(text: str | None) -> list[str]:
    return [n.strip()[:80] for n in re.split(r"[,;\n]", text or "") if n.strip()][:60]


@router.post("", dependencies=[Depends(require_user)])
async def create(file: UploadFile | None = File(None), transcript: str | None = Form(None, max_length=minutes.MAX_TRANSCRIPT_CHARS),
                 title: str = Form("", max_length=200), project: str = Form("", max_length=200), date: str = Form("", max_length=20),
                 time_: str = Form("", alias="time", max_length=40), location: str = Form("", max_length=200),
                 chair: str = Form("", max_length=80), minute_taker: str = Form("", max_length=80),
                 attendees: str = Form("", max_length=4000), apologies: str = Form("", max_length=2000)) -> dict[str, Any]:
    if file is not None and file.filename:
        data = await file.read(MAX_UPLOAD + 1)
        if len(data) > MAX_UPLOAD:
            raise HTTPException(status_code=413, detail="That transcript file is over 8 MB.")
        name = file.filename
    elif transcript and transcript.strip():
        data, name = transcript.encode("utf-8"), "pasted.txt"
    else:
        raise HTTPException(status_code=422, detail="Paste the transcript, or choose the file Teams gave you.")
    try:
        lines = minutes.read_transcript(name, data)
        meta = {"title": title.strip() or "Meeting", "project": project.strip(), "date": date.strip(), "time": time_.strip(),
                "location": location.strip() or "Microsoft Teams", "chair": chair.strip(), "minute_taker": minute_taker.strip(),
                "attendees": _names(attendees), "apologies": _names(apologies)}
        doc = minutes.create(meta, lines)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    minutes.start(doc["id"])
    return _view(doc)


@router.get("/{mid}", dependencies=[Depends(require_user)])
def one(mid: str = Path(pattern=MID)) -> dict[str, Any]:
    return _view(_one(mid))


class Item(BaseModel):
    heading: str = Field(max_length=200)
    points: list[str] = Field(default_factory=list, max_length=40)
    decisions: list[str] = Field(default_factory=list, max_length=40)


class Action(BaseModel):
    action: str = Field(max_length=400)
    owner: str = Field("TBC", max_length=80)
    due: str = Field("", max_length=40)
    status: str = Field("Open", max_length=20)


class Minutes(BaseModel):
    summary: str = Field("", max_length=3000)
    items: list[Item] = Field(default_factory=list, max_length=40)
    actions: list[Action] = Field(default_factory=list, max_length=100)
    next_meeting: str = Field("", max_length=200)


class Meta(BaseModel):
    title: str = Field("Meeting", max_length=200)
    project: str = Field("", max_length=200)
    date: str = Field("", max_length=20)
    time: str = Field("", max_length=40)
    location: str = Field("", max_length=200)
    chair: str = Field("", max_length=80)
    minute_taker: str = Field("", max_length=80)
    attendees: list[str] = Field(default_factory=list, max_length=60)
    apologies: list[str] = Field(default_factory=list, max_length=60)


class Change(BaseModel):
    meta: Meta | None = None
    minutes: Minutes | None = None


@router.patch("/{mid}", dependencies=[Depends(require_user)])
def change(body: Change, mid: str = Path(pattern=MID)) -> dict[str, Any]:
    doc = _one(mid)
    if body.meta is not None:
        doc["meta"] = body.meta.model_dump()
    if body.minutes is not None:
        if doc.get("status") != "done":
            raise HTTPException(status_code=409, detail="The minutes are still being written.")
        doc["minutes"] = body.minutes.model_dump()
    return _view(minutes.save(doc))


@router.post("/{mid}/redo", dependencies=[Depends(require_user)])
def redo(mid: str = Path(pattern=MID)) -> dict[str, Any]:
    doc = _one(mid)
    doc.update(status="queued", error=None, progress=[0, 1])
    minutes.save(doc)
    minutes.start(mid, learn=False)
    return _view(doc)


@router.post("/{mid}/learn", dependencies=[Depends(require_user)])
def learn(mid: str = Path(pattern=MID)) -> dict[str, Any]:
    doc = _one(mid)
    if doc.get("status") != "done":
        raise HTTPException(status_code=409, detail="The minutes are still being written.")
    doc["learning"] = {"status": "learning", "filed": [], "error": None}
    minutes.save(doc)
    threading.Thread(target=minutes.learn_now, args=(mid,), daemon=True, name=f"minutes-learn-{mid}").start()
    return _view(doc)


@router.delete("/{mid}", dependencies=[Depends(require_user)])
def remove(mid: str = Path(pattern=MID)) -> dict[str, bool]:
    try:
        minutes.remove(mid)
    except KeyError:
        raise HTTPException(status_code=404, detail="No such minutes.") from None
    return {"ok": True}


# -- the Word document ---------------------------------------------------------------------------------------------

def _key() -> bytes:
    return hashlib.sha256(f"sirisos-minutes-file:{jwt_secret()}".encode()).digest()


def make_link(mid: str, now: float | None = None) -> str:
    expires = int((now or time.time()) + LINK_HOURS * 3600)
    mac = hmac.new(_key(), f"{mid}:{expires}".encode(), hashlib.sha256).hexdigest()[:40]
    return f"{expires}.{mac}"


def link_ok(mid: str, token: str | None, now: float | None = None) -> bool:
    if not token or not re.fullmatch(r"\d{9,12}\.[0-9a-f]{40}", token):
        return False
    expires, mac = token.split(".")
    good = hmac.new(_key(), f"{mid}:{expires}".encode(), hashlib.sha256).hexdigest()[:40]
    return hmac.compare_digest(mac, good) and int(expires) > (now or time.time())


@router.get("/{mid}/link", dependencies=[Depends(require_user)])
def link(mid: str = Path(pattern=MID)) -> dict[str, str]:
    doc = _one(mid)
    return {"url": f"/api/v1/engineering/minutes/{mid}/docx?link={make_link(mid)}", "filename": minutes_docx.filename(doc["meta"])}


@router.get("/{mid}/docx")
def docx(mid: str = Path(pattern=MID), link: Annotated[str | None, Query(max_length=80)] = None,
         authorization: Annotated[str | None, Header()] = None) -> Response:
    if not link_ok(mid, link):
        from app.api.engineering_standards import _authenticate

        _authenticate(authorization)
    doc = _one(mid)
    if doc.get("status") != "done" or not doc.get("minutes"):
        raise HTTPException(status_code=409, detail="The minutes are still being written.")
    name = minutes_docx.filename(doc["meta"])
    from urllib.parse import quote

    return Response(minutes_docx.build(doc["meta"], doc["minutes"]),
                    media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    headers={"Content-Disposition": f"attachment; filename=\"minutes.docx\"; filename*=UTF-8''{quote(name)}"})
