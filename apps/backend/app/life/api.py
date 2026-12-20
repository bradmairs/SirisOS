"""Life admin, from SirisAI (SirisOS 7.3): the document inbox, bills and
subscriptions found in email, trips coming up, and how fast SirisAI is
answering. The data is SirisAI's (4.6); these pass it through.

    GET    /api/v1/life/documents             ?q=
    POST   /api/v1/life/documents             a PDF, photo or text file of a letter or bill
    GET    /api/v1/life/documents/{id}
    GET    /api/v1/life/documents/{id}/download   one receipt to save (11.8.0)
    GET    /api/v1/life/receipts/download         ?q=&ids=&start=&end=: receipts as a zip with receipts.csv (11.8.0)
    POST   /api/v1/life/receipts                  a receipt added by hand; what was bought goes into Things (12.53)
    DELETE /api/v1/life/documents/{id}
    GET    /api/v1/life/bills                 ?all=
    POST   /api/v1/life/bills/scan
    POST   /api/v1/life/bills/{id}/status     {"status": "done" | "ignored" | "open"}
    DELETE /api/v1/life/bills/{id}            deleted, and not found in email again (12.60, SirisAI 4.61)
    GET    /api/v1/life/travel
    POST   /api/v1/life/travel/hide           {"key"}: a calendar trip out of Life Admin; the calendar stays (12.60)
    POST   /api/v1/life/travel/away           ?on=
    GET    /api/v1/life/speed                 per-stage reply times and the background jobs
"""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, HTTPException, Path, Query, Response, UploadFile
from pydantic import BaseModel, Field

from app.auth import require_user
from app.hub import sirisai_api
from app.hub.service import Hub, get_hub

router = APIRouter(prefix="/api/v1/life", tags=["life"], dependencies=[Depends(require_user)])


def _fail(exc: sirisai_api.SirisAIError) -> HTTPException:
    return HTTPException(status_code=exc.status, detail=str(exc))


async def _call(hub: Hub, method: str, path: str, timeout: float = 30.0, **kwargs: Any) -> Any:
    try:
        response = await sirisai_api.raw(hub, method, path, timeout=timeout, **kwargs)
    except sirisai_api.SirisAIError as exc:
        raise _fail(exc) from None
    if response.status_code >= 400:
        try:
            detail = response.json().get("detail", response.text)
        except ValueError:
            detail = response.text[:300]
        raise HTTPException(status_code=response.status_code if response.status_code in (404, 413, 422) else 502, detail=f"SirisAI: {detail}")
    return response.json() if response.content else None


@router.get("/documents")
async def documents(q: str = Query("", max_length=200), kind: str = Query("", max_length=20), not_kind: str = Query("", max_length=20),
                    limit: int = Query(30, ge=1, le=300), hub: Hub = Depends(get_hub)) -> Any:
    return await _call(hub, "GET", "/siris/documents", params={"q": q, **({"kind": kind} if kind else {}), **({"not_kind": not_kind} if not_kind else {}), **({"limit": limit} if limit != 30 else {})})


@router.get("/receipts/download")
async def download_receipts(q: str = Query("", max_length=200), ids: str = Query("", max_length=4000), start: str = Query("", max_length=10),
                            end: str = Query("", max_length=10), hub: Hub = Depends(get_hub)) -> Response:
    """11.8.0: receipts as a zip (a search, a date range or chosen ids), each file named by date and who it's from, with
    receipts.csv listing them."""
    from app.life import receipts

    found = await _call(hub, "GET", "/siris/documents", params={"q": q, "kind": "receipt", "limit": receipts.MAX_RECEIPTS}) or []
    wanted = {int(x) for x in ids.split(",") if x.strip().isdigit()}
    docs = [d for d in found if isinstance(d, dict) and d.get("id") is not None
            and (not wanted or int(d["id"]) in wanted)
            and (not start or str(d.get("added_at") or "")[:10] >= start) and (not end or str(d.get("added_at") or "")[:10] <= end)]
    if not docs:
        raise HTTPException(status_code=404, detail="No receipts to download.")
    data, count = await receipts.zip_of(hub, docs)
    label = receipts.safe_name(f"Receipts{' - ' + q if q else ''}", 60)
    return Response(content=data, media_type="application/zip", headers={
        "Content-Disposition": f"attachment; filename=\"{label}.zip\"; filename*=UTF-8''{quote(label)}.zip", "X-Receipts": str(count)})


@router.get("/documents/{doc_id}/download")
async def download_receipt(doc_id: int = Path(ge=1), hub: Hub = Depends(get_hub)) -> Response:
    """11.8.0: one receipt to save, named by date and who it's from (an email as a page that can't run anything)."""
    from app.life import receipts

    doc = await _call(hub, "GET", f"/siris/documents/{doc_id}")
    item = await receipts.content(hub, doc or {})
    if not item:
        raise HTTPException(status_code=404, detail="This receipt has no file to save.")
    name, data = item
    kind = "text/html" if name.endswith(".html") else "text/plain" if name.endswith(".txt") else "application/pdf" if name.endswith(".pdf") \
        else f"image/{name.rsplit('.', 1)[1]}" if name.rsplit(".", 1)[-1] in ("png", "jpg", "jpeg", "gif", "webp", "heic") else "application/octet-stream"
    ascii_name = name.encode("ascii", "ignore").decode().replace('"', "") or "receipt"
    return Response(content=data, media_type=kind, headers={
        "Content-Disposition": f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name)}", "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:"})


@router.get("/documents/{doc_id}/files/{name}")
async def document_file(doc_id: int = Path(ge=1), name: str = Path(max_length=100), hub: Hub = Depends(get_hub)) -> Response:
    """A kept receipt's original (SirisAI 5.31). It came from an email, so the browser is told nothing in it may run."""
    try:
        r = await sirisai_api.raw(hub, "GET", f"/siris/documents/{doc_id}/files/{quote(name, safe='')}", timeout=30.0)
    except sirisai_api.SirisAIError as exc:
        raise _fail(exc) from None
    if r.status_code >= 400:
        raise HTTPException(status_code=404 if r.status_code == 404 else 502, detail="No such file." if r.status_code == 404 else "SirisAI couldn't send it.")
    return Response(content=r.content, media_type=r.headers.get("content-type", "application/octet-stream"), headers={
        "Content-Disposition": "inline", "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:"})


@router.post("/documents")
async def add_document(file: UploadFile = File(...), hub: Hub = Depends(get_hub)) -> Any:
    data = await file.read()
    return await _call(hub, "POST", "/siris/documents", timeout=300.0,
                       files={"file": (file.filename or "document", data, file.content_type or "application/octet-stream")})


@router.post("/receipts")
async def add_receipt(file: UploadFile = File(...), hub: Hub = Depends(get_hub)) -> Any:
    """12.53: a receipt added by hand (a photo or PDF). SirisAI keeps it and adds what was bought to Things."""
    data = await file.read()
    return await _call(hub, "POST", "/siris/documents/receipts", timeout=300.0,
                       files={"file": (file.filename or "receipt", data, file.content_type or "application/octet-stream")})


@router.get("/documents/{doc_id}")
async def document(doc_id: int = Path(ge=1), hub: Hub = Depends(get_hub)) -> Any:
    return await _call(hub, "GET", f"/siris/documents/{doc_id}")


@router.delete("/documents/{doc_id}")
async def delete_document(doc_id: int = Path(ge=1), hub: Hub = Depends(get_hub)) -> Any:
    return await _call(hub, "DELETE", f"/siris/documents/{doc_id}")


@router.get("/bills")
async def bills(all: bool = False, hub: Hub = Depends(get_hub)) -> Any:
    return await _call(hub, "GET", "/siris/bills", params={"all": str(all).lower()})


@router.post("/bills/scan")
async def scan_bills(hub: Hub = Depends(get_hub)) -> Any:
    return await _call(hub, "POST", "/siris/bills/scan", timeout=180.0)


class BillStatus(BaseModel):
    status: str = Field(pattern=r"^(open|done|ignored)$")


@router.post("/bills/{bill_id}/status")
async def bill_status(request: BillStatus, bill_id: int = Path(ge=1), hub: Hub = Depends(get_hub)) -> Any:
    return await _call(hub, "POST", f"/siris/bills/{bill_id}/status", json=request.model_dump())


@router.delete("/bills/{bill_id}")
async def delete_bill(bill_id: int = Path(ge=1), hub: Hub = Depends(get_hub)) -> Any:
    """12.60 (SirisAI 4.61): deleted, and kept as removed so checking email again doesn't add it back."""
    return await _call(hub, "DELETE", f"/siris/bills/{bill_id}")


class TripKey(BaseModel):
    key: str = Field(min_length=1, max_length=80)


@router.post("/travel/hide")
async def hide_trip(body: TripKey, hub: Hub = Depends(get_hub)) -> Any:
    """12.60 (SirisAI 4.61): a trip from the calendar taken out of Life Admin. The calendar event isn't touched."""
    return await _call(hub, "POST", "/siris/travel/hide", json={"key": body.key})


@router.get("/travel")
async def travel(hub: Hub = Depends(get_hub)) -> Any:
    return await _call(hub, "GET", "/siris/travel", timeout=60.0)


@router.post("/travel/away")
async def travel_away(on: bool = True, hub: Hub = Depends(get_hub)) -> Any:
    return await _call(hub, "POST", "/siris/travel/away", params={"on": str(on).lower()})


@router.get("/speed")
async def speed(hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    timings = await sirisai_api.get(hub, "/siris/timings")
    jobs = await sirisai_api.get(hub, "/siris/scheduler/jobs")
    if timings is None and jobs is None:
        raise HTTPException(status_code=503, detail="SirisAI isn't reachable, or is older than 4.6.")
    return {"timings": timings or {"stages": {}, "recent": []}, "jobs": jobs or []}


# -- things, people and news (7.7, SirisAI 5.0) --------------------------------


@router.get("/things")
async def things(q: str = Query("", max_length=200), hub: Hub = Depends(get_hub)) -> Any:
    return await _call(hub, "GET", "/siris/things", params={"q": q})


@router.get("/email")
async def email_status(hub: Hub = Depends(get_hub)) -> Any:
    return await _call(hub, "GET", "/siris/email/status")


@router.post("/things/from-email")
async def things_from_email(days: int = Query(30, ge=1, le=1825), hub: Hub = Depends(get_hub)) -> Any:
    """Receipts in email are kept, and what was bought goes in Things (SirisAI 5.31). The local model reads up to 25 emails, so it can take a few minutes."""
    return await _call(hub, "POST", "/siris/things/from-email", params={"days": days}, timeout=600.0)


@router.post("/things")
async def add_thing(body: dict[str, Any], hub: Hub = Depends(get_hub)) -> Any:
    return await _call(hub, "POST", "/siris/things", json=body)


@router.post("/things/{thing_id}/receipt")
async def attach_receipt(thing_id: int = Path(ge=1), file: UploadFile = File(...), hub: Hub = Depends(get_hub)) -> Any:
    """12.54: a photo or PDF kept as this thing's receipt (SirisAI 4.55). One already kept is linked by PUT with document_id."""
    data = await file.read()
    return await _call(hub, "POST", f"/siris/things/{thing_id}/receipt", timeout=300.0,
                       files={"file": (file.filename or "receipt", data, file.content_type or "application/octet-stream")})


@router.put("/things/{thing_id}")
async def update_thing(body: dict[str, Any], thing_id: int = Path(ge=1), hub: Hub = Depends(get_hub)) -> Any:
    return await _call(hub, "PUT", f"/siris/things/{thing_id}", json=body)


@router.delete("/things/{thing_id}")
async def delete_thing(thing_id: int = Path(ge=1), hub: Hub = Depends(get_hub)) -> Any:
    return await _call(hub, "DELETE", f"/siris/things/{thing_id}")


@router.get("/people")
async def people(hub: Hub = Depends(get_hub)) -> Any:
    return await _call(hub, "GET", "/siris/people")


@router.post("/people")
async def add_person(body: dict[str, Any], hub: Hub = Depends(get_hub)) -> Any:
    return await _call(hub, "POST", "/siris/people", json=body)


@router.put("/people/{person_id}")
async def update_person(body: dict[str, Any], person_id: int = Path(ge=1), hub: Hub = Depends(get_hub)) -> Any:
    return await _call(hub, "PUT", f"/siris/people/{person_id}", json=body)


@router.delete("/people/{person_id}")
async def delete_person(person_id: int = Path(ge=1), hub: Hub = Depends(get_hub)) -> Any:
    return await _call(hub, "DELETE", f"/siris/people/{person_id}")


@router.get("/people/{person_id}/gifts")
async def person_gifts(person_id: int = Path(ge=1), hub: Hub = Depends(get_hub)) -> Any:
    return await _call(hub, "GET", f"/siris/people/{person_id}/gifts")


@router.get("/news")
async def news(hub: Hub = Depends(get_hub)) -> Any:
    return await _call(hub, "GET", "/siris/news", timeout=45.0)


@router.get("/trial")
async def speed_trial(hub: Hub = Depends(get_hub)) -> Any:
    return await _call(hub, "GET", "/siris/timings/trial")


@router.post("/trial")
async def start_speed_trial(days: int = Query(14, ge=2, le=60), hub: Hub = Depends(get_hub)) -> Any:
    return await _call(hub, "POST", "/siris/timings/trial", params={"days": days})


@router.get("/reliability")
async def reliability(hub: Hub = Depends(get_hub)) -> Any:
    return await _call(hub, "GET", "/siris/reliability")
