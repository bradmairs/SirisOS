"""Tax-claimable receipts (11.18). See service.py.

    GET    /api/v1/tax?fy=2027           the financial year (by the year it ends): claims, totals, checks, receipts to sort
    POST   /api/v1/tax/claims            a claim (by hand, or from a receipt with `doc_id`)
    PUT    /api/v1/tax/claims/{id}       change one
    DELETE /api/v1/tax/claims/{id}
    POST   /api/v1/tax/claims/{id}/to-car  a claim that's a cost of running the car, moved to the car log
    POST   /api/v1/tax/twice             two entries that look like one purchase: `keep`, `other`, `same` (false: both count)
    POST   /api/v1/tax/not-tax/{doc_id}  a receipt from email that isn't a tax one (`on: false` puts it back)
    PUT    /api/v1/tax/years/{fy}        `wfh_hours`, `car_km`
    GET    /api/v1/tax/export?fy=        the year's claims as a CSV for your tax return or agent

The car, logbook method (12.33.0; see car.py):

    GET    /api/v1/tax/car?fy=                     work use %, km, expenses, the likely deduction, past years
    POST   /api/v1/tax/car/trips                   a work trip: `date`, `start_km`, `end_km`, `destination`, `purpose`
    PUT    /api/v1/tax/car/trips/{id}  DELETE same
    POST   /api/v1/tax/car/trips/import            a CSV of trips (12.33.1): `csv`, the file's text
    POST   /api/v1/tax/car/readings                an odometer reading that isn't a trip: `date`, `km`
    PUT    /api/v1/tax/car/readings/{id}           12.42.0: change its `date`, `km` or `note`
    DELETE /api/v1/tax/car/readings/{id}
    PUT    /api/v1/tax/car/opening/{fy}            the odometer on 1 July: `km` (null clears it)
    PUT    /api/v1/tax/car/rate                    12.34.1: your marginal tax rate, `rate` (%, Medicare levy included)
    POST   /api/v1/tax/car/expenses                fuel, servicing, parts, rego, insurance (`doc_id` for a receipt kept)
    POST   /api/v1/tax/car/expenses/read           12.34.0: a photo or PDF of a receipt: SirisAI reads it, the expense is filled in
    POST   /api/v1/tax/car/regular                 12.34.0: a regular cost: `name`, `kind`, `amount`, `every`, `start`, `end`
    PUT    /api/v1/tax/car/regular/{id}  DELETE same
    PUT    /api/v1/tax/car/expenses/{id}
    POST   /api/v1/tax/car/from-email              bring in car receipts that came by email since: `added`
    DELETE /api/v1/tax/car/expenses/{id}?not_car=  `not_car` for one from email that isn't the car's
    GET    /api/v1/tax/car/export?fy=              the logbook and expenses as a CSV

Work trips a reading at a time (12.41.0; see odometer.py):

    GET    /api/v1/tax/car/odometer                what to ask for now (`ask`: start or end), the trip started, the days
    POST   /api/v1/tax/car/odometer/start          the odometer as a trip starts: `km` (`date`, `destination`, `purpose`)
    POST   /api/v1/tax/car/odometer/end            the odometer at its end: `km`; the trip goes into the logbook
    PUT    /api/v1/tax/car/odometer/start          12.42.0: fix the trip started: `km`, `date`, `destination`, `purpose`
    DELETE /api/v1/tax/car/odometer/start          drop the trip started
    POST   /api/v1/tax/car/odometer/not-driving    no trip today (`date`, today if left out): stop asking
    PUT    /api/v1/tax/car/odometer/days           `days`: [{day 0-6 (Monday 0), start "06:00", end "20:00"}]
"""

from __future__ import annotations

import csv
import io
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Path, Query, Response, UploadFile

from app import car as garage
from app.auth import require_user
from app.hub import sirisai_api
from app.hub.service import Hub, get_hub
from app.tax import car, odometer, service, twice

router = APIRouter(prefix="/api/v1/tax", tags=["tax"], dependencies=[Depends(require_user)])


async def _receipts(hub: Hub) -> tuple[list[dict[str, Any]], str | None]:
    """SirisAI's receipts kept from email; none (and why) if it can't be reached."""
    try:
        r = await sirisai_api.raw(hub, "GET", "/siris/documents", params={"kind": "receipt", "limit": 300}, timeout=20.0)
    except sirisai_api.SirisAIError as exc:
        return [], str(exc)[:200]
    if r.status_code >= 400:
        return [], f"SirisAI answered {r.status_code}"
    data = r.json() if r.content else []
    return (data if isinstance(data, list) else []), None


@router.get("")
async def year(fy: int | None = Query(None, ge=2000, le=2100), hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    receipts, problem = await _receipts(hub)
    car.take_from_email(receipts)   # car receipts go to the car's section, not to sort here
    out = service.year(fy or service.current_fy(), receipts)
    out["categories"] = [{"id": k, "label": v["label"], "hint": v["hint"]} for k, v in service.CATEGORIES.items()]
    out["email_problem"] = problem
    return out


def _bad(exc: ValueError) -> HTTPException:
    return HTTPException(status_code=422, detail=str(exc))


@router.post("/claims")
def add(body: dict[str, Any]) -> dict[str, Any]:
    """A claim. Fuel from an emailed receipt goes in the car log instead (12.103.0), and so does another running
    cost when `car` says which; `car: false` keeps it here (fuel for a hire car)."""
    kind = body.get("car")
    if kind is None and body.get("doc_id") and car.guess_kind(str(body.get("vendor") or ""), str(body.get("description") or "")) == "fuel":
        kind = "fuel"
    try:
        if kind:
            if kind not in car.KINDS:
                raise ValueError("Which cost of running the car.")
            keep = {k: body.get(k) for k in ("date", "vendor", "description", "amount", "note", "doc_id")}
            if keep["doc_id"] and keep["doc_id"] in car.doc_ids():
                raise ValueError("It's in the car log already.")
            return {**car.add_expense({**keep, "kind": kind, "has_receipt": bool(body.get("has_receipt") or body.get("doc_id"))}), "in": "car"}
        return service.add(body)
    except (ValueError, TypeError) as exc:
        raise _bad(ValueError(str(exc))) from None


@router.put("/claims/{claim_id}")
def change(body: dict[str, Any], claim_id: str = Path(max_length=40)) -> dict[str, Any]:
    try:
        return service.change(claim_id, body)
    except KeyError:
        raise HTTPException(status_code=404, detail="No such claim.") from None
    except (ValueError, TypeError) as exc:
        raise _bad(ValueError(str(exc))) from None


@router.delete("/claims/{claim_id}")
def remove(claim_id: str = Path(max_length=40)) -> dict[str, bool]:
    try:
        service.remove(claim_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="No such claim.") from None
    return {"ok": True}


@router.post("/claims/{claim_id}/to-car")
def claim_to_car(claim_id: str = Path(max_length=40)) -> dict[str, Any]:
    return _try(twice.to_car, claim_id)


@router.post("/twice")
def settle_twice(body: dict[str, Any]) -> dict[str, bool]:
    _try(twice.settle, str(body.get("keep") or "")[:40], str(body.get("other") or "")[:40], body.get("same") is True)
    return {"ok": True}


@router.post("/not-tax/{doc_id}")
def not_tax(doc_id: int = Path(ge=1), on: bool = True) -> dict[str, bool]:
    service.not_tax(doc_id, on)
    return {"ok": True}


@router.put("/years/{fy}")
def set_year(body: dict[str, Any], fy: int = Path(ge=2000, le=2100)) -> dict[str, Any]:
    try:
        return service.set_year(fy, body)
    except (ValueError, TypeError) as exc:
        raise _bad(ValueError(str(exc))) from None


@router.get("/export")
def export(fy: int = Query(..., ge=2000, le=2100)) -> Response:
    buf = io.StringIO()
    csv.writer(buf).writerows(service.csv_rows(fy))
    name = f"Tax claims {service.fy_label(fy)}.csv"
    return Response(content=buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{name}"'})


# The car, logbook method (12.33.0) ------------------------------------------------------------------------------------

def _try(fn, *args: Any) -> Any:
    try:
        return fn(*args)
    except KeyError:
        raise HTTPException(status_code=404, detail="Not found.") from None
    except (ValueError, TypeError) as exc:
        raise _bad(ValueError(str(exc))) from None


@router.get("/car")
async def car_year(fy: int | None = Query(None, ge=2000, le=2100), hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    receipts, problem = await _receipts(hub)
    added = car.take_from_email(receipts)
    out = car.year(fy or service.current_fy())
    out["email_problem"], out["from_email_now"] = problem, added
    found = twice.receipts_for(car.load()["expenses"], receipts)
    fills = garage.load()["fills"]   # litres and odometer, on a fuel entry that has them
    out["expenses"] = [{**e, **({"receipt_like": found[e["id"]]} if e["id"] in found else {}), **({"fill": fills[e["id"]]} if e["id"] in fills else {})}
                       for e in out["expenses"]]
    return out


@router.post("/car/trips")
def car_add_trip(body: dict[str, Any]) -> dict[str, Any]:
    return _try(car.add_trip, body)


@router.post("/car/trips/import")
def car_import_trips(body: dict[str, Any]) -> dict[str, Any]:
    text = str(body.get("csv") or "")
    if len(text) > 1_000_000:
        raise HTTPException(status_code=413, detail="That file's too big (1 MB at most).")
    return _try(car.import_trips, text)


@router.put("/car/trips/{trip_id}")
def car_change_trip(body: dict[str, Any], trip_id: str = Path(max_length=40)) -> dict[str, Any]:
    return _try(car.change_trip, trip_id, body)


@router.delete("/car/trips/{trip_id}")
def car_remove_trip(trip_id: str = Path(max_length=40)) -> dict[str, bool]:
    _try(car.remove_trip, trip_id)
    return {"ok": True}


@router.post("/car/readings")
def car_add_reading(body: dict[str, Any]) -> dict[str, Any]:
    return _try(car.add_reading, body)


@router.put("/car/readings/{reading_id}")
def car_change_reading(body: dict[str, Any], reading_id: str = Path(max_length=40)) -> dict[str, Any]:
    try:
        r = car.change_reading(reading_id, body)
    except KeyError:
        raise HTTPException(status_code=404, detail="Not found.") from None
    except ValueError as exc:
        raise _bad(exc) from None
    return {k: r.get(k) for k in ("id", "date", "km", "note")}


@router.delete("/car/readings/{reading_id}")
def car_remove_reading(reading_id: str = Path(max_length=40)) -> dict[str, bool]:
    _try(car.remove_reading, reading_id)
    return {"ok": True}


@router.put("/car/opening/{fy}")
def car_opening(body: dict[str, Any], fy: int = Path(ge=2000, le=2100)) -> dict[str, bool]:
    _try(car.set_opening, fy, body.get("km"))
    return {"ok": True}


@router.put("/car/rate")
def car_rate(body: dict[str, Any]) -> dict[str, bool]:
    _try(car.set_tax_rate, body.get("rate"))
    return {"ok": True}


@router.post("/car/from-email")
async def car_from_email(hub: Hub = Depends(get_hub)) -> dict[str, int]:
    """Bring in car receipts that have come by email since. The Car page asks as it opens, as this one does by itself."""
    receipts, _ = await _receipts(hub)
    return {"added": car.take_from_email(receipts)}


@router.post("/car/expenses")
def car_add_expense(body: dict[str, Any]) -> dict[str, Any]:
    return _try(car.add_expense, body)


MAX_RECEIPT_BYTES = 20 * 1024 * 1024


@router.post("/car/expenses/read")
async def car_read_receipt(file: UploadFile = File(...), hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    """12.34.0: one receipt, a photo or PDF. SirisAI reads it and keeps it with your documents; the expense is added
    filled in from it, marked to check. Several at once: the page sends them one after another."""
    from app.tax import car_read

    data = await file.read(MAX_RECEIPT_BYTES + 1)
    if not data:
        raise HTTPException(status_code=422, detail="The file is empty.")
    if len(data) > MAX_RECEIPT_BYTES:
        raise HTTPException(status_code=413, detail="That file is over 20 MB.")
    try:
        r = await sirisai_api.raw(hub, "POST", "/siris/documents", timeout=300.0,
                                  files={"file": (file.filename or "receipt", data, file.content_type or "application/octet-stream")})
    except sirisai_api.SirisAIError as exc:
        raise HTTPException(status_code=502, detail=f"SirisAI couldn't be reached to read it: {exc}") from None
    if r.status_code >= 400:
        try:
            detail = r.json().get("detail", r.text)
        except ValueError:
            detail = r.text[:300]
        raise HTTPException(status_code=422 if r.status_code in (413, 422) else 502, detail=f"SirisAI: {detail}")
    doc = r.json() if r.content else {}
    got = await car_read.read(doc)
    body = car_read.as_expense(doc, got)
    twin = car.same_as(body)
    expense = car.add_expense(body, source="upload")
    return {"expense": expense, "read": got, "same_as": twin}


@router.post("/car/regular")
def car_add_regular(body: dict[str, Any]) -> dict[str, Any]:
    return _try(car.add_regular, body)


@router.put("/car/regular/{regular_id}")
def car_change_regular(body: dict[str, Any], regular_id: str = Path(max_length=40)) -> dict[str, Any]:
    return _try(car.change_regular, regular_id, body)


@router.delete("/car/regular/{regular_id}")
def car_remove_regular(regular_id: str = Path(max_length=40)) -> dict[str, bool]:
    _try(car.remove_regular, regular_id)
    return {"ok": True}


@router.put("/car/expenses/{expense_id}")
def car_change_expense(body: dict[str, Any], expense_id: str = Path(max_length=40)) -> dict[str, Any]:
    was = next((e["date"] for e in car.load()["expenses"] if e["id"] == expense_id), None)
    e = _try(car.change_expense, expense_id, body)
    if was:
        garage.moved(expense_id, was, e["date"])
    return e


@router.delete("/car/expenses/{expense_id}")
def car_remove_expense(expense_id: str = Path(max_length=40), not_car: bool = False) -> dict[str, bool]:
    was = next((e["date"] for e in car.load()["expenses"] if e["id"] == expense_id), None)
    _try(car.remove_expense, expense_id, not_car)
    garage.forget(expense_id, was)
    return {"ok": True}


@router.get("/car/export")
def car_export(fy: int = Query(..., ge=2000, le=2100)) -> Response:
    buf = io.StringIO()
    csv.writer(buf).writerows(car.csv_rows(fy))
    name = f"Car logbook {service.fy_label(fy)}.csv"
    return Response(content=buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{name}"'})


# Work trips a reading at a time (12.41.0) -------------------------------------------------------------------------------

def _local_now():
    from datetime import datetime

    from app.brief.service import zone

    return datetime.now(zone())


@router.get("/car/odometer")
def odometer_state() -> dict[str, Any]:
    return odometer.state(_local_now())


@router.post("/car/odometer/start")
def odometer_start(body: dict[str, Any]) -> dict[str, Any]:
    _try(odometer.start, body, _local_now().date())
    return odometer.state(_local_now())


@router.post("/car/odometer/end")
def odometer_end(body: dict[str, Any]) -> dict[str, Any]:
    try:
        trip = odometer.finish(body)
    except ValueError as exc:
        raise _bad(exc) from None
    out = odometer.state(_local_now())
    out["trip"] = {k: trip.get(k) for k in ("id", "date", "start_km", "end_km", "km", "destination", "purpose")}
    return out


@router.put("/car/odometer/start")
def odometer_change_start(body: dict[str, Any]) -> dict[str, Any]:
    try:
        odometer.change_start(body)
    except ValueError as exc:
        raise _bad(exc) from None
    return odometer.state(_local_now())


@router.delete("/car/odometer/start")
def odometer_cancel() -> dict[str, Any]:
    odometer.cancel()
    return odometer.state(_local_now())


@router.post("/car/odometer/not-driving")
def odometer_not_driving(body: dict[str, Any] | None = None) -> dict[str, Any]:
    _try(odometer.not_driving, (body or {}).get("date") or _local_now().date().isoformat())
    return odometer.state(_local_now())


@router.put("/car/odometer/days")
def odometer_days(body: dict[str, Any]) -> dict[str, Any]:
    items = body.get("days")
    if not isinstance(items, list):
        raise _bad(ValueError("`days`: a list of {day, start, end}."))
    _try(odometer.set_days, items)
    return odometer.state(_local_now())
