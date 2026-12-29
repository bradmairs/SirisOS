"""12.66: the year in review, home running costs, the car, and the report for the GP."""

from __future__ import annotations

import asyncio
from datetime import date, datetime

import httpx
import pytest
from fastapi.testclient import TestClient

from app import car, costs, yearbook
from app.auth import require_user
from app.budget import actuals
from app.entrypoint import app
from app.health import gp, period
from app.hub import sirisai_api
from app.tax import car as logbook

TODAY = date(2026, 12, 21)


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_DATA_DIR", str(tmp_path))
    monkeypatch.setattr("app.life_pages_api._today", lambda: TODAY)
    app.dependency_overrides[require_user] = lambda: "brad"
    yield TestClient(app)
    app.dependency_overrides.clear()


def pay(*rows):
    doc = actuals.load()
    doc["transactions"] += [{"id": f"t{len(doc['transactions']) + i:03d}", "date": d, "description": n, "amount": a, "account": "Everyday"} for i, (d, n, a) in enumerate(rows)]
    actuals.save(doc)


# -- running costs ---------------------------------------------------------------------------------------

def test_costs_come_from_the_bank_and_ask_when_unsure(client):
    pay(("2026-03-05", "AUSSIE BROADBAND 123", -89.0), ("2025-03-05", "AUSSIE BROADBAND 99", -79.0), ("2025-12-25", "AUSSIE BROADBAND 99", -79.0),
        ("2026-04-02", "AGL ENERGY SALES", -300.0), ("2026-05-01", "GOULBURN VALLEY WATER", 2500.0), ("2026-05-02", "WOOLWORTHS", -50.0),
        ("2026-06-02", "GOULBURN VALLEY WATER", -210.0))
    c = client.get("/api/v1/costs").json()
    kinds = {k["kind"]: k for k in c["kinds"]}
    assert kinds["internet"]["total"] == 89 and kinds["internet"]["last_so_far"] == 79 and kinds["internet"]["last_total"] == 158  # Christmas hasn't come
    assert kinds["water"]["total"] == 210  # his pay from there isn't a refund
    assert kinds["power"]["total"] == 300 and [a["company"] for a in c["ask"]] == [actuals.merchant("AGL ENERGY SALES")]
    client.put("/api/v1/costs/company", json={"company": c["ask"][0]["company"], "kind": "gas"})
    c = client.get("/api/v1/costs").json()
    assert not c["ask"] and {k["kind"]: k["total"] for k in c["kinds"]}["gas"] == 300
    client.put("/api/v1/costs/company", json={"company": actuals.merchant("AGL ENERGY SALES"), "kind": "none"})
    assert client.get("/api/v1/costs").json()["total"] == 299


def test_a_bill_is_spread_over_its_days_and_an_email_bill_never_counts_twice(client):
    r = client.post("/api/v1/costs/bills", json={"kind": "gas", "amount": 90, "date": "2026-04-05", "start": "2026-01-01", "end": "2026-03-31"})
    c = client.get("/api/v1/costs").json()
    assert [m["kinds"]["gas"] for m in c["months"][:4]] == [31, 28, 31, 0]
    assert client.put(f"/api/v1/costs/bills/{r.json()['id']}", json={"kind": "gas", "amount": 60, "date": "2026-04-05"}).json()["start"] is None
    assert client.post("/api/v1/costs/bills", json={"kind": "gas", "amount": 9, "date": "2026-04-05", "start": "2026-03-01", "end": "2026-02-01"}).status_code == 422
    assert client.post("/api/v1/costs/bills", json={"kind": "gas", "amount": 9, "date": "2026-02-31"}).status_code == 422
    pay(("2026-07-20", "RED ENERGY", -250.0))
    bill = {"kind": "bill_due", "status": "open", "service": "Red Energy", "currency": "AUD"}
    emails = [{**bill, "id": 1, "amount": 250.0, "due_date": "2026-07-18"}, {**bill, "id": 2, "amount": 300.0, "due_date": "2026-10-18"},
              {**bill, "id": 3, "amount": 300.0, "due_date": "2026-10-20"}, {**bill, "id": 4, "amount": 99.0, "due_date": "2026-10-20", "status": "ignored"}]
    power = next(k for k in costs.overview(TODAY, emails)["kinds"] if k["kind"] == "power")
    assert power["total"] == 550
    client.delete(f"/api/v1/costs/bills/{r.json()['id']}")
    assert client.delete(f"/api/v1/costs/bills/{r.json()['id']}").status_code == 404


def test_costs_on_a_leap_day():
    assert costs.overview(date(2028, 2, 29))["year"] == 2028


# -- the car ---------------------------------------------------------------------------------------------

def test_fuel_use_is_full_tank_to_full_tank_and_goes_in_the_logbook(client):
    def fill(**k):
        return client.post("/api/v1/car/fills", json={"amount": 80, **k})
    fill(date="2026-10-01", litres=40, km=10000)
    fill(date="2026-10-10", litres=20, full=False)
    last = fill(date="2026-10-20", litres=30, km=10500).json()
    f = client.get("/api/v1/car").json()["fuel"]
    assert f["per_100"] == 10 and [x["per_100"] for x in f["fills"]] == [10, None, None] and f["price"] == round(80 / 30, 3)
    book = logbook.load()
    assert len(book["expenses"]) == 3 and [r["km"] for r in book["readings"]] == [10000, 10500]
    r = fill(date="2026-10-15", litres=30, km=9000)
    assert r.status_code == 422 and "already at 10,000" in r.json()["detail"] and len(logbook.load()["expenses"]) == 3
    assert fill(date="2027-01-15", litres=30).status_code == 422
    assert client.delete(f"/api/v1/car/fills/{last['id']}").status_code == 200
    assert [r["km"] for r in logbook.load()["readings"]] == [10000] and len(logbook.load()["expenses"]) == 2


def test_a_fill_up_or_service_says_when_it_has_a_receipt(client):
    fill = client.post("/api/v1/car/fills", json={"amount": 80, "date": "2026-10-01", "litres": 40}).json()
    work = client.post("/api/v1/car/work", json={"date": "2026-10-02", "kind": "service", "amount": 300})
    assert work.status_code == 200
    page = client.get("/api/v1/car").json()
    assert "doc_id" not in page["fuel"]["fills"][0] and "doc_id" not in page["work"][0]
    logbook.change_expense(fill["id"], {"doc_id": 7})
    logbook.change_expense(next(e["id"] for e in logbook.load()["expenses"] if e["id"] != fill["id"]), {"doc_id": 8})
    page = client.get("/api/v1/car").json()
    assert page["fuel"]["fills"][0]["doc_id"] == 7 and page["work"][0]["doc_id"] == 8 and page["work"][0]["amount"] == 300


def test_the_next_service_is_whichever_comes_first(client):
    w = client.post("/api/v1/car/work", json={"date": "2026-06-24", "kind": "service", "km": 20000, "amount": 400}).json()
    logbook.add_reading({"date": "2026-12-21", "km": 34500})
    c = client.get("/api/v1/car").json()
    s = next(d for d in c["due"] if d["kind"] == "service")
    assert s["at_km"] == 35000 and s["km_left"] == 500 and s["state"] == "soon" and s["on"] < "2027-01-05"
    assert c["costs"]["last_12"]["total"] == 400 and c["costs"]["last_12"]["km"] == 14500 and c["work"][0]["amount"] == 400
    now = datetime(2026, 12, 21, 10)
    assert [m["title"] for m in car.push_messages(now)] == ["Car: service coming up"] and car.push_messages(now) == []
    client.put("/api/v1/car/settings", json={"service_km": 10000})
    assert [m["title"] for m in car.push_messages(now)] == ["Car: service overdue"]
    client.delete(f"/api/v1/car/work/{w['id']}")
    assert not logbook.load()["expenses"] and client.get("/api/v1/car").json()["due"][0]["state"] == "unknown"


def test_a_deleted_receipt_leaves_its_service_and_the_page(client):
    client.post("/api/v1/car/work", json={"date": "2026-06-01", "kind": "tyres", "amount": 900})
    logbook.remove_expense(logbook.load()["expenses"][0]["id"])
    c = client.get("/api/v1/car").json()
    assert c["work"][0]["amount"] is None and c["due"][2]["last"] == "2026-06-01" and c["due"][2]["state"] == "unknown"


# -- the GP report ---------------------------------------------------------------------------------------

CSV = "date,metric,value\n" + "".join(
    f"{date.fromordinal(date(2026, 9, 1).toordinal() + i)},sleep_hours,{7 if i >= 30 else 6}\n{date.fromordinal(date(2026, 9, 1).toordinal() + i)},body_mass,{82 - i / 30}\n"
    for i in range(60)) + "\nworkout_date,name,start,minutes,km,kcal,avg_hr,max_hr\n2026-10-05,Running,x,30.0,5.0,300,140,160\n"
NOTES = {"notes": [{"id": i, "day": "2026-10-10", "kind": k, "text": t, "at": ""} for i, (k, t) in
                   enumerate([("symptom", "Headache (left)"), ("feeling", "Flat"), ("meal", "Toast"), ("medication", "Ibuprofen")])]
         + [{"id": 9, "day": "2026-08-01", "kind": "symptom", "text": "Old", "at": ""}]}


@pytest.fixture
def sirisai(monkeypatch):
    posted = []

    async def raw(hub, method, path, timeout=60.0, **k):
        return httpx.Response(200, text=CSV)

    async def get(hub, path, params=None, timeout=20.0):
        return NOTES if path.endswith("/notes") else None

    async def post(hub, path, json=None, timeout=60.0, headers=None):
        posted.append((path, json))
        return {"title": json["title"]}

    for name, fn in (("raw", raw), ("get", get), ("post", post)):
        monkeypatch.setattr(sirisai_api, name, fn)
    return posted


def test_the_gp_report_compares_with_the_time_before(client, sirisai):
    r = client.get("/api/v1/health/gp-report?start=2026-10-01&end=2026-10-30").json()
    rows = {x["key"]: x for x in r["rows"]}
    assert rows["sleep_hours"]["average"] == 7 and rows["sleep_hours"]["before"] == 6 and rows["weight_kg"]["days"] == 30
    assert [(n["text"], n["ticked"]) for n in r["notes"]] == [("Headache (left)", True), ("Flat", False), ("Ibuprofen", True)] and r["workouts"] == 1
    body = {"start": "2026-10-01", "end": "2026-10-30", "notes": [0], "about": "Tired (often)\nWhy?", "name": "A Person"}
    pdf = client.post("/api/v1/health/gp-report", json=body)
    assert pdf.headers["content-type"] == "application/pdf" and pdf.content.startswith(b"%PDF-1.4") and b"/Count 1" in pdf.content
    assert b"Headache \\(left\\)" in pdf.content and b"Ibuprofen" not in pdf.content and b"Tired \\(often\\)" in pdf.content
    for bad in ("start=2026-10-30&end=2026-10-01", "start=2026-10-01&end=2026-10-02", "start=2020-10-01&end=2026-10-02"):
        assert client.get(f"/api/v1/health/gp-report?{bad}").status_code == 422


def test_the_gp_report_stays_on_the_page():
    row = {"key": "sleep_hours", "label": "Sleep", "unit": "h", "places": 1, "average": 7, "low": 5, "high": 9, "days": 30, "before": 6, "points": [(0, 7.0), (7, 7.0), (14, 7.0)]}
    notes = [{"id": i, "day": "2026-10-10", "kind": "symptom", "text": "word " * 60, "ticked": True} for i in range(60)]
    r = {"start": "2026-10-01", "end": "2026-10-30", "days": 30, "rows": [{**row, "key": k[0]} for k in gp.ROWS], "workouts": 0, "workout_minutes": 0, "notes": notes, "notes_from": "2026-10-01"}
    import re

    raw = gp.pdf(r, None, "line\n" * 40)
    ys = [float(m) for m in re.findall(rb" Tf [\d.]+ (-?[\d.]+) Td", raw)]
    assert min(ys) >= 56 and b"more, not shown" in raw
    foot = [float(y) for y, t in re.findall(rb" Tf [\d.]+ ([\d.]+) Td \(([^)]*)", raw) if t.startswith(b"And ")]
    assert foot[0] > 56 + 11 + 8


def test_no_sirisai_is_said_plainly(client, monkeypatch):
    async def raw(*a, **k):
        raise sirisai_api.SirisAIError("off")
    monkeypatch.setattr(sirisai_api, "raw", raw)
    assert client.get("/api/v1/health/gp-report?start=2026-10-01&end=2026-10-30").status_code == 502
    assert client.get("/api/v1/year-review").json()["health"] is None


def test_the_export_is_read_whole():
    data, workouts = period.parse(CSV + '2026-10-06,"Walk, long",x,60.0,,,,\n')
    assert len(data) == 60 and data["2026-09-01"]["weight_kg"] == 82 and workouts[1]["name"] == "Walk, long"


# -- the year in review ----------------------------------------------------------------------------------

def test_the_year_is_saved_to_siris_without_health_figures(client, sirisai):
    pay(("2026-03-05", "SHOP", -100.0), ("2025-03-05", "SHOP", -60.0), ("2025-12-30", "SHOP", -900.0), ("2026-03-06", "PAY", 1000.0))
    client.post("/api/v1/car/work", json={"date": "2026-06-01", "kind": "service", "amount": 300})
    r = client.get("/api/v1/year-review").json()
    assert r["money"]["spent"] == 100 and r["money"]["spent_before"] == 60 and r["money"]["income"] == 1000 and r["home"]["car"] == 300
    assert {x["key"] for x in r["health"]["rows"]} == {"sleep_hours"} and r["health"]["runs_km"] == 5 and r["health"]["weight"]["start"] == 82
    assert r["years"] == [2026, 2025] and not r["saved_at"]
    assert client.post("/api/v1/year-review/2026/save").json()["saved_as"] == "2026 in Review"
    path, note = sirisai[0]
    assert path == "/siris/brain/capture" and "Spent $100" in note["text"] and "leep" not in note["text"] and "82" not in note["text"]
    assert client.get("/api/v1/year-review").json()["saved_as"] == "2026 in Review"
    assert client.get("/api/v1/year-review?year=2027").status_code == 422


def test_last_years_review_is_announced_and_saved_once_in_january(client, sirisai):
    def go(*when):
        return asyncio.run(yearbook.push_message(None, datetime(*when)))
    assert go(2026, 12, 31, 12) == [] and go(2027, 1, 1, 12) == []
    assert [m["title"] for m in go(2027, 1, 2, 9)] == ["Your 2026 in review"] and len(sirisai) == 1
    assert go(2027, 1, 2, 10) == [] and go(2027, 1, 3, 10) == [] and len(sirisai) == 1
