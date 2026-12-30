"""Hub API (ADR 106): app tiles and widgets, plus thin proxies to SirisAI
(the assistant) and Siris it serves, so the PWA only ever talks
to SirisOS and no app credential reaches a device."""

from __future__ import annotations

import json
from typing import Annotated, Any, Literal

import httpx
from fastapi import APIRouter, Depends, File, Form, HTTPException, Path, Query, Request, UploadFile
from fastapi.responses import HTMLResponse, Response, StreamingResponse
from pydantic import BaseModel, Field, SecretStr

from app.auth import require_user
from app.hub import sirisai_api
from app.hub.connectors.sirisai import SirisAIConnector
from app.hub.guest import guest_mode, hide_personal
from app.hub.service import Hub, get_hub, make_client, shared_client, test_mode
from app.services.inputs import IsoDay

router = APIRouter(prefix="/api/v1", dependencies=[Depends(require_user)])


@router.get("/hub/apps", tags=["hub"])
async def list_apps(
    widgets: bool = Query(False, description="Include each app's widget."),
    fresh: bool = Query(False, description="Bypass the short status cache."),
    hub: Hub = Depends(get_hub),
) -> dict[str, Any]:
    apps = await hub.apps(fresh=fresh, with_widgets=widgets)
    guest = widgets and await guest_mode(hub)
    return {"apps": hide_personal(apps) if guest else apps, "guest_mode": guest, "test_mode": test_mode()}


@router.get("/hub/upkeep", tags=["hub"])
async def hub_upkeep(hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    """Backups, a waiting SirisAI update and certificate expiry, for System status (3.6)."""
    from app.hub import upkeep

    return await upkeep.overview(hub)


@router.post("/hub/upkeep/update", tags=["hub"])
async def hub_update(hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    """Update both apps now (6.4): asks SirisAI's updater (deploy/updater.sh)
    for the latest release; it rebuilds and restarts SirisAI and SirisOS, and
    rolls back on its own if they don't come back healthy."""
    from app.hub import sirisai_api

    try:
        return await sirisai_api.post(hub, "/siris/upkeep/update/apply", json={}, timeout=30.0) or {}
    except sirisai_api.SirisAIError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc


@router.post("/hub/upkeep/check", tags=["hub"])
async def hub_update_check(hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    """Ask SirisAI to look for a new release now."""
    from app.hub import sirisai_api

    try:
        return await sirisai_api.post(hub, "/siris/upkeep/update/check", json={}, timeout=30.0) or {}
    except sirisai_api.SirisAIError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc


@router.get("/hub/status", tags=["hub"])
async def system_status(hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    """Every configured app's health now and over the last 24 hours and 7 days."""
    from app.hub import history

    apps = await hub.apps()
    out = []
    for app in apps:
        connector = hub.get(app["id"])
        if connector is None or not connector.configured or connector.launch_only:
            continue
        out.append({"id": app["id"], "name": app["name"], "icon": app["icon"], "status": app["status"], **history.summary(app["id"])})
    return {"apps": out, "sample_every_minutes": history.SAMPLE_EVERY_SECONDS // 60}


@router.get("/hub/apps/{app_id}", tags=["hub"])
async def get_app(app_id: str, fresh: bool = False, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    connector = hub.get(app_id)
    if connector is None:
        raise HTTPException(status_code=404, detail="Unknown app.")
    return await hub.app(connector, fresh=fresh, with_widget=True)


@router.get("/hub/widgets", tags=["hub"])
async def list_widgets(fresh: bool = False, hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    apps = await hub.apps(fresh=fresh, with_widgets=True)
    guest = await guest_mode(hub)
    if guest:
        apps = hide_personal(apps)
    return {
        "guest_mode": guest,
        "widgets": [
            {"app_id": a["id"], "app_name": a["name"], "icon": a["icon"], "launch_url": a["launch_url"], **a["widget"]}
            for a in apps
            if a.get("widget")
        ]
    }


# -- SirisAI / Siris proxies -----------------------------------------


def _sirisai(hub: Hub = Depends(get_hub)) -> SirisAIConnector:
    connector = hub.get("sirisai")
    if not isinstance(connector, SirisAIConnector) or not connector.configured:
        raise HTTPException(status_code=503, detail="SirisAI is not configured. Set SIRISAI_URL and SIRISAI_API_KEY.")
    return connector


async def _forward(connector: SirisAIConnector, method: str, path: str, *, raw: bool = False, **kwargs: Any) -> Any:
    try:
        response = await shared_client().request(
            method, f"{connector.base_url}{path}", headers=connector.headers(), timeout=60.0, **kwargs
        )
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"SirisAI unreachable: {type(exc).__name__}") from exc
    if response.status_code >= 400:
        try:
            detail = response.json().get("detail", response.text)
        except ValueError:
            detail = response.text
        status = 502 if response.status_code in (401, 403) else response.status_code
        # A structured detail (e.g. a protocol's preview with its 409) is kept as-is.
        raise HTTPException(status_code=status, detail=detail if isinstance(detail, dict) else f"SirisAI: {detail}")
    if raw:
        return response.text
    if response.status_code == 204 or not response.content:
        return None
    return response.json()


class CardContext(BaseModel):
    """The card a message was typed on (12.72). `id` is SirisAI's own number for one of its cards."""

    id: int | None = Field(default=None, ge=1, le=2**53)
    title: str = Field(default="", max_length=300)
    body: str = Field(default="", max_length=2000)
    app: str = Field(default="", max_length=80)


class ChatRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=20000)
    conversation_id: str | None = None
    images: list[str] | None = None
    card: CardContext | None = None


class ConfirmRequest(BaseModel):
    conversation_id: str
    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    # Continue a planner turn past the confirmed step (SirisAI ConfirmToolRequest).
    use_planner: bool = False
    # What SirisAI asked for before it runs this: its PIN, or a server's sudo password. Passed on, never kept.
    pin: str | None = Field(default=None, max_length=32)
    sudo_password: SecretStr | None = Field(default=None, max_length=256)


async def _stream(
    connector: SirisAIConnector,
    path: str,
    body: dict[str, Any],
    *,
    files: dict[str, Any] | None = None,
    media_type: str = "text/event-stream",
) -> StreamingResponse:
    client = make_client(timeout=httpx.Timeout(10.0, read=None))
    # JSON for chat; multipart form fields (plus an optional recording) for voice.
    payload: dict[str, Any] = {"data": body, "files": files} if files is not None else {"json": body}
    try:
        upstream = await client.send(
            client.build_request("POST", f"{connector.base_url}{path}", headers=connector.headers(), **payload),
            stream=True,
        )
    except httpx.HTTPError as exc:
        await client.aclose()
        raise HTTPException(status_code=502, detail=f"SirisAI unreachable: {type(exc).__name__}") from exc
    if upstream.status_code >= 400:
        text = (await upstream.aread()).decode(errors="replace")
        await upstream.aclose()
        await client.aclose()
        try:
            said = str(json.loads(text).get("detail"))
        except (ValueError, AttributeError):
            said = ""
        if upstream.status_code == 403 and sirisai_api.asks(said):
            raise HTTPException(status_code=403, detail=f"SirisAI: {said}")
        raise HTTPException(status_code=502, detail=f"SirisAI: HTTP {upstream.status_code} {text[:300]}")

    async def relay():
        try:
            async for chunk in upstream.aiter_bytes():
                yield chunk
        finally:
            await upstream.aclose()
            await client.aclose()

    return StreamingResponse(
        relay(),
        media_type=media_type,
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
    )


@router.post("/assistant/chat/stream", tags=["assistant"])
async def chat_stream(request: ChatRequest, connector: SirisAIConnector = Depends(_sirisai)) -> StreamingResponse:
    """SirisAI's POST /siris/chat/stream, relayed as-is (Server-Sent Events)."""
    from app.everyday import gifts

    gifts.from_text(request.prompt, "chat")  # 12.18: "gift idea for Mum: ..." is kept on Mum
    return await _stream(connector, "/siris/chat/stream", request.model_dump(exclude_none=True))


@router.post("/assistant/chat/confirm/stream", tags=["assistant"])
async def confirm_stream(request: ConfirmRequest, connector: SirisAIConnector = Depends(_sirisai)) -> StreamingResponse:
    return await _stream(connector, "/siris/chat/confirm/stream",
                         sirisai_api.with_secrets(request.model_dump(exclude={"pin", "sudo_password"}), request.pin, request.sudo_password))


@router.get("/assistant/conversations", tags=["assistant"])
async def conversations(limit: int = Query(20, ge=1, le=50), connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    return await _forward(connector, "GET", "/siris/conversations", params={"limit": limit})


@router.get("/assistant/conversations/search", tags=["assistant"])
async def search_conversations(
    q: str = Query("", max_length=200),
    since: Annotated[IsoDay, Query(pattern=r"^(\d{4}-\d{2}-\d{2})?$")] = "",
    until: Annotated[IsoDay, Query(pattern=r"^(\d{4}-\d{2}-\d{2})?$")] = "",
    connector: SirisAIConnector = Depends(_sirisai),
) -> Any:
    """Past conversations by words and dates, each with its title and summary (SirisAI 4.6)."""
    params = {k: v for k, v in {"q": q, "since": since, "until": until}.items() if v}
    return await _forward(connector, "GET", "/siris/conversations/search", params=params)


@router.get("/assistant/conversations/{conversation_id}", tags=["assistant"])
async def conversation(conversation_id: str, connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    return await _forward(connector, "GET", f"/siris/conversations/{conversation_id}")


class FeedbackRequest(BaseModel):
    conversation_id: str = Field(min_length=1, max_length=200)
    note: str = Field("", max_length=500)


@router.post("/assistant/feedback", tags=["assistant"])
async def feedback(request: FeedbackRequest, connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    """"Not right" on SirisAI's last answer (10.01, SirisAI 7.17): SirisAI learns from it."""
    return await _forward(connector, "POST", "/siris/learning/feedback", json=request.model_dump())


@router.get("/assistant/voice", tags=["assistant"])
async def voice_status(connector: SirisAIConnector = Depends(_sirisai)) -> dict[str, bool]:
    """Whether SirisAI can hear (speech-to-text) and speak (text-to-speech)."""
    status = await _forward(connector, "GET", "/siris/status") or {}
    enabled = lambda key: bool(status.get(key)) and status.get(key) != "none"  # noqa: E731
    return {"stt": enabled("stt_provider"), "tts": enabled("tts_provider")}


MAX_RECORDING_BYTES = 10 * 1024 * 1024


@router.post("/assistant/voice/transcribe", tags=["assistant"])
async def voice_transcribe(file: UploadFile = File(...), connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    """Speech to text through SirisAI (for voice memos in quick capture)."""
    audio = await file.read(MAX_RECORDING_BYTES + 1)
    if len(audio) > MAX_RECORDING_BYTES:
        raise HTTPException(status_code=413, detail="Recording is too long.")
    return await _forward(connector, "POST", "/siris/voice/transcribe",
                          files={"file": (file.filename or "memo.wav", audio, file.content_type or "audio/wav")})


@router.post("/assistant/voice/converse", tags=["assistant"])
async def voice_converse(
    file: UploadFile | None = File(None),
    text: str | None = Form(None),
    conversation_id: str | None = Form(None),
    synthesize: bool = Form(True),
    connector: SirisAIConnector = Depends(_sirisai),
) -> StreamingResponse:
    """SirisAI's POST /siris/voice/converse (one spoken turn), relayed as-is:
    newline-delimited JSON with the transcript, then each reply sentence with
    its audio, then a final event. It's the same conversation store as chat,
    so spoken turns feed Siris' nightly dream too."""
    if file is None and not (text or "").strip():
        raise HTTPException(status_code=422, detail="Send a recording as 'file' or text as 'text'.")
    form = {"synthesize": "true" if synthesize else "false"}
    if text:
        form["text"] = text
    if conversation_id:
        form["conversation_id"] = conversation_id
    files = None
    if file is not None:
        audio = await file.read(MAX_RECORDING_BYTES + 1)
        if len(audio) > MAX_RECORDING_BYTES:
            raise HTTPException(status_code=413, detail="Recording is too long.")
        files = {"file": (file.filename or "sirisos.wav", audio, file.content_type or "audio/wav")}
    return await _stream(connector, "/siris/voice/converse", form, files=files or {}, media_type="application/x-ndjson")


@router.get("/assistant/hud", tags=["assistant"])
async def hud(connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    return await _forward(connector, "GET", "/siris/hud/summary")


# -- SirisAI hub contract v1 (ADR 110) -----------------------------------------

# Names go into SirisAI paths: keep them to plain identifiers.
SafeName = Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,60}$")]


@router.get("/assistant/info", tags=["assistant"])
async def assistant_info(connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    """Who SirisAI thinks is asking, whether guest mode is on, and which of
    its integrations are configured -- what the PWA shows and hides by."""
    return await _forward(connector, "GET", "/siris/hub/v1")


@router.get("/assistant/widgets", tags=["assistant"])
async def assistant_widgets(connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    """Car, parcels, power, protocols (and the last run, for undo), cameras and
    what SirisAI did on its own today."""
    return await _forward(connector, "GET", "/siris/hub/v1/widgets")


@router.get("/assistant/protocols", tags=["assistant"])
async def protocol_catalogue(connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    """Every protocol with its steps, and what a step can do: the editor (SirisAI 2.91)."""
    return await _forward(connector, "GET", "/siris/hub/v1/protocols")


class ProtocolSave(BaseModel):
    description: str = Field(default="", max_length=300)
    steps: list[dict[str, Any]] = Field(min_length=1, max_length=30)


@router.put("/assistant/protocols/{name}", tags=["assistant"])
async def protocol_save(name: SafeName, body: ProtocolSave, connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    """Make or change a protocol. SirisAI checks every step (only lights, switches, covers, locks,
    media, climate, scenes, notifications and guest mode can be set from here)."""
    return await _forward(connector, "PUT", f"/siris/hub/v1/protocols/{name}", json=body.model_dump())


class TrackingChange(BaseModel):
    kind: Literal["container"] = "container"
    name: str = Field(min_length=1, max_length=120)
    tracked: bool
    why: str = Field(default="", max_length=200)


@router.get("/assistant/tracking", tags=["assistant"])
async def tracking_list(connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    """8.4: what SirisAI watches (Docker's containers, tracked or not) and what it's been told to stop tracking (SirisAI 5.51)."""
    return await _forward(connector, "GET", "/siris/hub/v1/tracking")


@router.put("/assistant/tracking", tags=["assistant"])
async def tracking_change(body: TrackingChange, connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    """Stop tracking something removed on purpose (no more "it's down" alerts), or track it again."""
    return await _forward(connector, "PUT", "/siris/hub/v1/tracking", json=body.model_dump())


class ProtocolSwitches(BaseModel):
    active: bool | None = None
    notify: bool | None = None


@router.put("/assistant/protocols/{name}/switches", tags=["assistant"])
async def protocol_switches(name: SafeName, body: ProtocolSwitches, connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    """7.9: turn a protocol on or off (off: it never runs or gets offered), and its notifications (SirisAI 5.11)."""
    return await _forward(connector, "PUT", f"/siris/hub/v1/protocols/{name}/switches", json=body.model_dump(exclude_none=True))


@router.delete("/assistant/protocols/{name}", tags=["assistant"])
async def protocol_delete(name: SafeName, connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    """Delete yours; a built-in you'd changed comes back."""
    return await _forward(connector, "DELETE", f"/siris/hub/v1/protocols/{name}")


@router.get("/assistant/protocols/{name}", tags=["assistant"])
async def protocol_preview(name: SafeName, connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    """What running the protocol would do right now, step by step."""
    return await _forward(connector, "GET", f"/siris/hub/v1/protocols/{name}")


class ProtocolRun(BaseModel):
    confirmed: bool = False


@router.post("/assistant/protocols/undo", tags=["assistant"])
async def protocol_undo(body: ProtocolRun, connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    return await _forward(connector, "POST", "/siris/hub/v1/protocols/undo", json=body.model_dump())


@router.post("/assistant/protocols/{name}/run", tags=["assistant"])
async def protocol_run(name: SafeName, body: ProtocolRun, connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    """Runs only with {"confirmed": true}: protocols change locks, covers and modes."""
    return await _forward(connector, "POST", f"/siris/hub/v1/protocols/{name}/run", json=body.model_dump())


# Home controls (4.2): lights, garage doors, locks and scenes, through SirisAI 2.36.
EntityId = Annotated[str, Path(pattern=r"^[a-z_]{2,30}\.[a-z0-9_]{1,80}$")]
SceneId = Annotated[str, Path(pattern=r"^(siris:\d{1,9}|scene\.[a-z0-9_]{1,80})$")]


class ControlAction(BaseModel):
    action: Literal["toggle", "turn_on", "turn_off", "open", "close", "lock", "unlock"]
    confirmed: bool = False


@router.get("/assistant/network", tags=["assistant"])
async def home_network(connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    """UniFi's gateway, switches, access points and clients with live traffic (SirisAI 2.76), for the house view."""
    return await _forward(connector, "GET", "/siris/hub/v1/network")


@router.get("/assistant/controls", tags=["assistant"])
async def home_controls(connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    return await _forward(connector, "GET", "/siris/hub/v1/controls")


@router.post("/assistant/controls/{entity_id}", tags=["assistant"])
async def home_control(entity_id: EntityId, body: ControlAction, connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    """Garage doors and unlocking need {"confirmed": true}; SirisAI refuses otherwise."""
    return await _forward(connector, "POST", f"/siris/hub/v1/controls/{entity_id}", json=body.model_dump())


@router.post("/assistant/scenes/{scene_id}/run", tags=["assistant"])
async def run_scene(scene_id: SceneId, connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    return await _forward(connector, "POST", f"/siris/hub/v1/scenes/{scene_id}/run")


class CameraQuestion(BaseModel):
    question: str | None = Field(default=None, max_length=300)


@router.post("/assistant/cameras/{camera}/look", tags=["assistant"])
async def camera_look(camera: SafeName, body: CameraQuestion, connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    """SirisAI's vision model describes the camera's latest frame."""
    return await _forward(connector, "POST", f"/siris/hub/v1/cameras/{camera}/look", json=body.model_dump(exclude_none=True))


@router.get("/assistant/cameras/{camera}/latest.jpg", tags=["assistant"])
async def camera_frame(camera: SafeName, connector: SirisAIConnector = Depends(_sirisai)) -> Response:
    """The camera's latest frame, through SirisAI (which proxies Frigate), so
    neither Frigate nor the SirisAI key is exposed to the browser."""
    try:
        upstream = await shared_client().get(f"{connector.base_url}/siris/cameras/{camera}/latest.jpg", headers=connector.headers(),
                                             params={"height": 480}, timeout=15.0)
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"SirisAI unreachable: {type(exc).__name__}") from exc
    if upstream.status_code >= 400:
        raise HTTPException(status_code=404 if upstream.status_code == 404 else 502, detail=f"No frame from {camera}")
    return Response(content=upstream.content, media_type=upstream.headers.get("content-type", "image/jpeg"),
                    headers={"Cache-Control": "no-store"})


class SpeakText(BaseModel):
    text: str = Field(min_length=1, max_length=6000)


@router.post("/assistant/voice/speak", tags=["assistant"])
async def voice_speak(body: SpeakText, connector: SirisAIConnector = Depends(_sirisai)) -> Response:
    """Text read aloud in SirisAI's voice (9.53: the briefing card's "Read it to me").
    501 when SirisAI has no text-to-speech set up, so the phone can use its own voice."""
    try:
        upstream = await shared_client().post(f"{connector.base_url}/siris/voice/speak", headers=connector.headers(),
                                              json={"text": body.text}, timeout=90.0)
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"SirisAI unreachable: {type(exc).__name__}") from exc
    if upstream.status_code >= 400:
        raise HTTPException(status_code=501 if upstream.status_code == 501 else 502, detail="SirisAI couldn't speak that.")
    return Response(content=upstream.content, media_type=upstream.headers.get("content-type", "audio/mpeg"),
                    headers={"Cache-Control": "no-store"})


@router.get("/brain/search", tags=["brain"])
async def brain_search(
    q: str = Query(min_length=1, max_length=500),
    limit: int = Query(8, ge=1, le=30),
    connector: SirisAIConnector = Depends(_sirisai),
) -> Any:
    return await _forward(connector, "GET", "/siris/brain/search", params={"q": q, "limit": limit})


@router.get("/brain/today", tags=["brain"])
async def brain_today(connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    return await _forward(connector, "GET", "/siris/brain/today")


class BrainPair(BaseModel):
    a: str = Field(min_length=1, max_length=200)
    b: str = Field(min_length=1, max_length=200)


@router.post("/brain/link", tags=["brain"])
async def brain_link(pair: BrainPair, connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    """Accept a "could be linked" suggestion: the two notes are linked both ways."""
    return await _forward(connector, "POST", "/siris/brain/link", json=pair.model_dump())


@router.post("/brain/not-related", tags=["brain"])
async def brain_not_related(pair: BrainPair, connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    """Dismiss a "could be linked" suggestion so it isn't suggested again."""
    return await _forward(connector, "POST", "/siris/brain/not-related", json=pair.model_dump())


@router.post("/brain/skip-link", tags=["brain"])
async def brain_skip_link(pair: BrainPair, connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    """Skip a "could be linked" suggestion: off this week's list and not suggested again (11.5)."""
    return await _forward(connector, "POST", "/siris/brain/skip-link", json=pair.model_dump())


@router.post("/brain/looks-right", tags=["brain"])
async def brain_looks_right(pair: BrainPair, connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    """Keep a link Siris made itself; it leaves the review list for good (11.5)."""
    return await _forward(connector, "POST", "/siris/brain/looks-right", json=pair.model_dump())


@router.post("/brain/unlink", tags=["brain"])
async def brain_unlink(pair: BrainPair, connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    """Disconnect two notes both ways; nothing automatic links them again."""
    return await _forward(connector, "POST", "/siris/brain/unlink", json=pair.model_dump())


class BrainDone(BaseModel):
    note: str = Field(min_length=1, max_length=200)
    task: str | None = Field(default=None, max_length=500)


@router.post("/brain/done", tags=["brain"])
async def brain_done(body: BrainDone, connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    """Tick an overdue task in its note, or (no task) mark a project finished."""
    return await _forward(connector, "POST", "/siris/brain/done", json=body.model_dump(exclude_none=True))


class BrainDebrief(BaseModel):
    project: str = Field(default="", max_length=200)
    decided: str = Field(default="", max_length=2000)
    went_wrong: str = Field(default="", max_length=2000)
    differently: str = Field(default="", max_length=2000)
    cpeng: str = Field(default="", max_length=4000)


class BrainReviewed(BaseModel):
    title: str = Field(min_length=1, max_length=200)


@router.get("/brain/review", tags=["brain"])
async def brain_review(count: int = Query(5, ge=1, le=20), connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    """This week's notes to check (11.6.1): five picked each Sunday, the most connected unchecked notes Siris wrote,
    each with its card. Ones checked or put off leave it, and nothing new comes until next Sunday."""
    from datetime import datetime

    from app.brief.service import zone
    from app.hub import review_week

    async def fetch(n: int) -> list[dict[str, Any]]:
        found = await _forward(connector, "GET", "/siris/brain/review", params={"count": n})
        return [x for x in (found or []) if isinstance(x, dict)]

    return (await review_week.this_week(datetime.now(zone()).date(), fetch))[:count]


@router.post("/brain/reviewed", tags=["brain"])
async def brain_reviewed(body: BrainReviewed, connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    """Brad checked this note and it's right: it leaves the queue and Siris trusts it a little more."""
    from app.hub import review_week

    out = await _forward(connector, "POST", "/siris/brain/reviewed", json=body.model_dump())
    review_week.mark(body.title, "done")
    return out


@router.post("/brain/review/later", tags=["brain"])
def brain_review_later(body: BrainReviewed) -> dict[str, Any]:
    """"Not now" on the Is this right? card: off this week's card (it can come up another week)."""
    from app.hub import review_week

    review_week.mark(body.title, "later")
    return {"ok": True}


@router.get("/brain/debrief", tags=["brain"])
async def brain_debrief(connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    """This week's Friday debrief: whether it's open, the GVW projects to pick from, and the CPEng question."""
    return await _forward(connector, "GET", "/siris/brain/debrief")


@router.post("/brain/debrief/dismiss", tags=["brain"])
async def brain_debrief_dismiss(connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    """10.33: nothing to add this week; the card stays away until next Friday (SirisAI 7.29)."""
    return await _forward(connector, "POST", "/siris/brain/debrief/dismiss")


@router.post("/brain/debrief", tags=["brain"])
async def brain_debrief_answer(body: BrainDebrief, connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    """File the debrief: on the project, the decision in the Decision Log, the lesson in Lessons Learned."""
    return await _forward(connector, "POST", "/siris/brain/debrief", json=body.model_dump())


@router.post("/brain/autolink", tags=["brain"])
async def brain_autolink(connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    """Link the pairs the brain is confident about now, instead of at the nightly tidy."""
    return await _forward(connector, "POST", "/siris/brain/autolink")


@router.get("/brain/note", tags=["brain"])
async def brain_note(
    title: str = Query(min_length=1, max_length=200),
    connector: SirisAIConnector = Depends(_sirisai),
) -> Any:
    """One note with its links and backlinks, to review or unlink its connections."""
    return await _forward(connector, "GET", "/siris/brain/note", params={"title": title})


PICTURE_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif", "image/heic", "image/heif"}


@router.get("/brain/picture", tags=["brain"])
async def brain_picture(name: str = Query(min_length=1, max_length=400), hub: Hub = Depends(get_hub)) -> Response:
    """NEXT_VERSION: a picture in a note (`![[photo.jpg]]`), by the name or path the note gives it. Needs SirisAI 4.140.0."""
    try:
        got = await sirisai_api.raw(hub, "GET", "/siris/brain/picture", params={"name": name}, timeout=30.0)
    except sirisai_api.SirisAIError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
    kind = got.headers.get("content-type", "").split(";")[0].strip().lower()
    if got.status_code != 200 or kind not in PICTURE_TYPES:
        raise HTTPException(status_code=404 if got.status_code < 500 else 502, detail="That picture couldn't be loaded from Siris.")
    return Response(content=got.content, media_type=kind, headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"})


class BrainNoteRef(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class BrainDelete(BrainNoteRef):
    permanent: bool = False


@router.post("/brain/delete", tags=["brain"])
async def brain_delete(request: BrainDelete, connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    """Delete a note: it leaves search, links and the map. Restorable unless `permanent`."""
    return await _forward(connector, "POST", "/siris/brain/delete", json=request.model_dump())


@router.post("/brain/restore", tags=["brain"])
async def brain_restore(request: BrainNoteRef, connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    """Undo a delete: the note returns where it was, with its connections."""
    return await _forward(connector, "POST", "/siris/brain/restore", json=request.model_dump())


@router.post("/brain/purge", tags=["brain"])
async def brain_purge(request: BrainNoteRef, connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    """Permanently remove a note that's already deleted."""
    return await _forward(connector, "POST", "/siris/brain/purge", json=request.model_dump())


@router.get("/brain/archived", tags=["brain"])
async def brain_archived(connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    """Every archived note, newest first, to look through and delete (12.57; SirisAI 4.57)."""
    return await _forward(connector, "GET", "/siris/brain/archived")


@router.get("/brain/deleted", tags=["brain"])
async def brain_deleted(connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    """Deleted notes, newest first, and whether each can be restored."""
    return await _forward(connector, "GET", "/siris/brain/deleted")


@router.get("/memories", tags=["brain"])
async def memories(
    query: str | None = Query(None, max_length=200),
    limit: int = Query(50, ge=1, le=200),
    connector: SirisAIConnector = Depends(_sirisai),
) -> Any:
    """SirisAI's own memories (what `remember` saved), newest or best-matching first."""
    params: dict[str, Any] = {"limit": limit}
    if query and query.strip():
        params["query"] = query.strip()
    return await _forward(connector, "GET", "/siris/memory", params=params)


@router.delete("/memories/{memory_id}", tags=["brain"], status_code=204, response_class=Response)
async def delete_memory(memory_id: int, connector: SirisAIConnector = Depends(_sirisai)) -> Response:
    """Delete one of SirisAI's memories. There's no undo."""
    await _forward(connector, "DELETE", f"/siris/memory/{memory_id}")
    return Response(status_code=204)


class MemoryEdit(BaseModel):
    content: str = Field(min_length=1, max_length=4000)


@router.put("/memories/{memory_id}", tags=["brain"])
async def edit_memory(memory_id: int, body: MemoryEdit, connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    """Correct one of SirisAI's memories (7.2, SirisAI 4.4)."""
    return await _forward(connector, "PUT", f"/siris/memory/{memory_id}", json=body.model_dump())


class BrainEdit(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=200_000)
    version: str | None = Field(default=None, max_length=40)


@router.post("/brain/edit", tags=["brain"])
async def brain_edit(body: BrainEdit, connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    """Edit a note's text (7.2, SirisAI 4.4, engine 1.98). Refused if it changed since `version` was read."""
    return await _forward(connector, "POST", "/siris/brain/edit", json=body.model_dump())


PlanId = Annotated[str, Path(pattern=r"^(once|when|every):[A-Za-z0-9_-]{1,40}$")]


class PlanSwitch(BaseModel):
    on: bool


@router.get("/assistant/planned", tags=["assistant"])
async def planned(connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    """What SirisAI has been asked to do: once at a time, once when something happens, or every time (12.94.0)."""
    return await _forward(connector, "GET", "/siris/hub/v1/planned")


@router.put("/assistant/planned/{plan_id}", tags=["assistant"])
async def planned_switch(plan_id: PlanId, body: PlanSwitch, connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    """Pause something that happens every time, or start it again. Answers with the whole list."""
    return await _forward(connector, "PUT", f"/siris/hub/v1/planned/{plan_id}", json=body.model_dump())


@router.delete("/assistant/planned/{plan_id}", tags=["assistant"])
async def planned_remove(plan_id: PlanId, connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    return await _forward(connector, "DELETE", f"/siris/hub/v1/planned/{plan_id}")


class PresencePhones(BaseModel):
    added: list[str] = Field(default_factory=list, max_length=12)


@router.get("/presence", tags=["home"])
async def presence(connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    """Home or away, and the phones that count as someone home (7.2, SirisAI 4.4)."""
    return await _forward(connector, "GET", "/siris/hub/v1/presence")


class AwayModeChange(BaseModel):
    mode: Literal["off", "ask", "auto"]


@router.get("/presence/away", tags=["home"])
async def away_mode(connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    """8.5: what SirisAI does when everyone's out: off, ask or auto (SirisAI 5.63)."""
    return await _forward(connector, "GET", "/siris/hub/v1/away")


@router.put("/presence/away", tags=["home"])
async def away_mode_change(body: AwayModeChange, connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    return await _forward(connector, "PUT", "/siris/hub/v1/away", json=body.model_dump())


@router.put("/presence/phones", tags=["home"])
async def presence_phones(body: PresencePhones, connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    """The phones added here that count as home: away only once all of them have left."""
    return await _forward(connector, "PUT", "/siris/hub/v1/presence/phones", json=body.model_dump())


@router.get("/brain/inbox/count", tags=["brain"])
async def brain_inbox_count(connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    """How many notes wait in the brain's inbox: all the tab bar's dot needs, without working out the insights."""
    return await _forward(connector, "GET", "/siris/brain/inbox/count")


@router.get("/brain/insights", tags=["brain"])
async def brain_insights(
    days: int = Query(30, ge=7, le=365),
    connector: SirisAIConnector = Depends(_sirisai),
) -> Any:
    """How Siris is growing and what needs attention, worked out by the vault's engine."""
    return await _forward(connector, "GET", "/siris/brain/insights", params={"days": days})


@router.get("/brain/map.html", tags=["brain"], response_class=HTMLResponse)
async def brain_map(connector: SirisAIConnector = Depends(_sirisai)) -> HTMLResponse:
    """Siris' living mind map, drawn fresh from the vault by SirisAI.
    The PWA renders it in a sandboxed iframe, so it never sees the SirisAI key."""
    return HTMLResponse(await _forward(connector, "GET", "/siris/brain/map.html", raw=True))


class CaptureRequest(BaseModel):
    text: str = Field(default="", max_length=20000)
    url: str = Field(default="", max_length=2000)
    title: str = Field(default="", max_length=200)
    tags: list[str] = Field(default_factory=list, max_length=20)
    # A photo as a data URL; SirisAI (1.22+) saves it in the vault and embeds it.
    image: str = Field(default="", max_length=14_000_000)


@router.post("/brain/capture", tags=["brain"])
async def brain_capture(request: CaptureRequest, connector: SirisAIConnector = Depends(_sirisai)) -> Any:
    if not request.text.strip() and not request.url.strip() and not request.image:
        raise HTTPException(status_code=422, detail="Send some text, a url, a photo, or a mix.")
    body = request.model_dump()
    if not body["image"]:
        body.pop("image")  # older SirisAI versions don't know the field
    from app.everyday import gifts

    gifts.from_text(request.text, "quick capture")  # 12.18
    return await _forward(connector, "POST", "/siris/brain/capture", json=body)
