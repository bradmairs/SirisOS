"""The pages added in 12.66: the year in review, home running costs, the car, and the report for the GP.

    GET    /api/v1/year-review?year=             a year on one page (this year so far by default)
    POST   /api/v1/year-review/{year}/save       save it to Siris, without the health figures

    GET    /api/v1/costs?year=                   power, gas, water and internet by month, against the year before
    POST   /api/v1/costs/bills                   a bill by hand: `kind`, `amount`, `date`, `name`, `start` and `end` (the days it covers)
    PUT    /api/v1/costs/bills/{id}  DELETE same
    PUT    /api/v1/costs/company                 what a company is for: `company`, `kind` (or "none"; null forgets it)

    GET    /api/v1/car                           what's due, rego, fuel use, and the cost each year
    POST   /api/v1/car/fills                     a fill-up: `date`, `litres`, `amount`, `km`, `full`, `where`; it goes in the logbook too
    DELETE /api/v1/car/fills/{id}
    POST   /api/v1/car/work                      a service, tyres and so on: `date`, `kind`, `km`, `what`, `amount`, `where`
    DELETE /api/v1/car/work/{id}
    PUT    /api/v1/car/settings                  `name`, `service_km`, `service_months`, `rotate_km`, `tyre_km`

    GET    /api/v1/health/gp-report?start=&end=  what would go in: figures, and the symptoms and medicines to choose from
    POST   /api/v1/health/gp-report              the PDF: `start`, `end`, `notes` (ids), `about`, `name`; nothing is kept
"""

from __future__ import annotations

import asyncio
import re
from datetime import date, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from pydantic import BaseModel, Field

from app import car, costs, yearbook
from app.auth import require_user
from app.brief.service import zone
from app.health import gp
from app.hub import sirisai_api
from app.hub.service import Hub, get_hub
from app.services.inputs import IsoDay

router = APIRouter(prefix="/api/v1", tags=["pages"], dependencies=[Depends(require_user)])
DAY = r"^\d{4}-\d{2}-\d{2}$"
ID = r"^[a-z]+_[0-9a-f]{6,20}$"


def _today() -> date:
    return datetime.now(zone()).date()


def _run(fn, *args: Any, **kwargs: Any) -> Any:
    try:
        return fn(*args, **kwargs)
    except KeyError:
        raise HTTPException(status_code=404, detail="That's already gone.") from None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


# -- the year in review ----------------------------------------------------------------------------------

@router.get("/year-review")
async def year_review(year: int | None = Query(None, ge=2000, le=2100), hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    today = _today()
    if year and year > today.year:
        raise HTTPException(status_code=422, detail=f"{year} hasn't started.")
    return await yearbook.build(hub, year or today.year, today)


@router.post("/year-review/{year}/save")
async def save_year(year: int = Path(ge=2000, le=2100), hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    today = _today()
    if year > today.year:
        raise HTTPException(status_code=422, detail=f"{year} hasn't started.")
    try:
        return await yearbook.save(hub, year, today)
    except sirisai_api.SirisAIError as exc:
        raise HTTPException(status_code=502, detail=f"Siris didn't answer, so it isn't saved. ({exc})") from None


# -- home running costs ----------------------------------------------------------------------------------

Kind = Literal["power", "gas", "water", "internet"]


class Bill(BaseModel):
    kind: Kind
    amount: float = Field(gt=0, le=100_000)
    date: IsoDay = Field(pattern=DAY)
    name: str = Field(default="", max_length=120)
    start: IsoDay | None = Field(default=None, pattern=DAY)
    end: IsoDay | None = Field(default=None, pattern=DAY)
    note: str = Field(default="", max_length=300)


class Company(BaseModel):
    company: str = Field(min_length=1, max_length=120)
    kind: Literal["power", "gas", "water", "internet", "none"] | None = None


@router.get("/costs")
async def get_costs(year: int | None = Query(None, ge=2000, le=2100), hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    try:
        bills = await sirisai_api.get(hub, "/siris/bills", params={"all": "true"}, timeout=10.0)
    except sirisai_api.SirisAIError:
        bills = None
    bills = bills if isinstance(bills, list) else (bills or {}).get("bills")
    return await asyncio.to_thread(costs.overview, _today(), bills, year)


@router.post("/costs/bills")
def add_bill(body: Bill) -> dict[str, Any]:
    return _run(costs.add, body.model_dump())


@router.put("/costs/bills/{bill_id}")
def change_bill(body: Bill, bill_id: str = Path(pattern=ID)) -> dict[str, Any]:
    return _run(costs.change, bill_id, body.model_dump())


@router.delete("/costs/bills/{bill_id}")
def remove_bill(bill_id: str = Path(pattern=ID)) -> dict[str, bool]:
    _run(costs.remove, bill_id)
    return {"ok": True}


@router.put("/costs/company")
def set_company(body: Company) -> dict[str, bool]:
    costs.set_company(body.company, body.kind)
    return {"ok": True}


# -- the car ---------------------------------------------------------------------------------------------

class Fill(BaseModel):
    date: IsoDay = Field(pattern=DAY)
    litres: float | None = Field(default=None, gt=0, le=300)
    amount: float | None = Field(default=None, gt=0, le=2000)   # needed unless there's a receipt
    km: float | None = Field(default=None, gt=0, le=2_000_000)
    full: bool = True
    where: str = Field(default="", max_length=120)
    doc_id: int | None = Field(default=None, ge=1)   # NEXT_VERSION: its receipt, kept with your documents


class FillChange(BaseModel):
    """Only what's sent changes; null takes the litres, km or receipt off."""
    date: IsoDay | None = Field(default=None, pattern=DAY)
    litres: float | None = Field(default=None, gt=0, le=300)
    amount: float | None = Field(default=None, gt=0, le=2000)
    km: float | None = Field(default=None, gt=0, le=2_000_000)
    full: bool = True
    where: str | None = Field(default=None, max_length=120)
    doc_id: int | None = Field(default=None, ge=1)


class Work(BaseModel):
    date: IsoDay = Field(pattern=DAY)
    kind: Literal["service", "tyres", "rotate", "brakes", "battery", "repair", "other"]
    km: float | None = Field(default=None, gt=0, le=2_000_000)
    what: str = Field(default="", max_length=300)
    amount: float | None = Field(default=None, gt=0, le=100_000)
    where: str = Field(default="", max_length=120)


class CarSettings(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    service_km: int | None = Field(default=None, ge=1000, le=100_000)
    service_months: int | None = Field(default=None, ge=1, le=60)
    rotate_km: int | None = Field(default=None, ge=1000, le=100_000)
    tyre_km: int | None = Field(default=None, ge=5000, le=200_000)


def _not_later(on: str) -> None:
    if on > _today().isoformat():
        raise HTTPException(status_code=422, detail="That date hasn't come yet.")


@router.get("/car")
def get_car() -> dict[str, Any]:
    return car.overview(_today())


@router.post("/car/fills")
def add_fill(body: Fill) -> dict[str, Any]:
    _not_later(body.date)
    return _run(car.add_fill, body.date, body.litres, body.amount, body.km, body.full, body.where, body.doc_id)


@router.put("/car/fills/{fill_id}")
def change_fill(body: FillChange, fill_id: str = Path(pattern=ID)) -> dict[str, Any]:
    if body.date:
        _not_later(body.date)
    return _run(car.change_fill, fill_id, body.model_dump(exclude_unset=True))


@router.delete("/car/fills/{fill_id}")
def remove_fill(fill_id: str = Path(pattern=ID)) -> dict[str, bool]:
    _run(car.remove_fill, fill_id)
    return {"ok": True}


@router.post("/car/work")
def add_work(body: Work) -> dict[str, Any]:
    _not_later(body.date)
    return _run(car.add_work, body.date, body.kind, body.km, body.what, body.amount, body.where)


@router.delete("/car/work/{work_id}")
def remove_work(work_id: str = Path(pattern=ID)) -> dict[str, bool]:
    _run(car.remove_work, work_id)
    return {"ok": True}


@router.put("/car/settings")
def car_settings(body: CarSettings) -> dict[str, Any]:
    return car.change_settings(body.model_dump(exclude_none=True))


# -- the report for the GP -------------------------------------------------------------------------------

class Report(BaseModel):
    start: IsoDay = Field(pattern=DAY)
    end: IsoDay = Field(pattern=DAY)
    notes: list[int] | None = Field(default=None, max_length=500)
    about: str = Field(default="", max_length=1500)
    name: str = Field(default="", max_length=80)


async def _gp(hub: Hub, start: str, end: str) -> dict[str, Any]:
    first, last, today = date.fromisoformat(start), date.fromisoformat(end), _today()
    last = min(last, today)
    if last < first:
        raise HTTPException(status_code=422, detail="The last day is before the first.")
    if (last - first).days < 6:
        raise HTTPException(status_code=422, detail="Pick at least a week.")
    if (last - first).days > 731:
        raise HTTPException(status_code=422, detail="Pick two years or less.")
    got = await gp.build(hub, first, last, today)
    if got is None:
        raise HTTPException(status_code=502, detail="SirisAI didn't answer, and it keeps your health data. Try again shortly.")
    return got


@router.get("/health/gp-report")
async def gp_preview(start: Annotated[IsoDay, Query(pattern=DAY)], end: Annotated[IsoDay, Query(pattern=DAY)], hub: Hub = Depends(get_hub)) -> dict[str, Any]:
    return await _gp(hub, start, end)


@router.post("/health/gp-report")
async def gp_pdf(body: Report, hub: Hub = Depends(get_hub)) -> Response:
    r = await _gp(hub, body.start, body.end)
    name = re.sub(r"\s+", " ", body.name).strip()
    data = gp.pdf(r, None if body.notes is None else set(body.notes), body.about, name, _today())
    return Response(data, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="Health summary {r["start"]} to {r["end"]}.pdf"', "Cache-Control": "no-store"})
