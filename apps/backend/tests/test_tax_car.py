"""12.33.0: the car at tax time, by the ATO logbook method."""

from __future__ import annotations

import httpx
import pytest
from fastapi.testclient import TestClient

from app.entrypoint import app
from app.hub import service as hub_service
from app.hub.service import reset_hub
from app.tax import car
from tests.test_hub import AUTH, ENV

RECEIPTS = [
    {"id": 21, "added_at": "2026-08-04T09:00:00", "title": "Tax invoice", "sender": "Ampol", "summary": "Ampol Shepparton, 4 Aug 2026, $92.40", "kind": "receipt"},
    {"id": 22, "added_at": "2026-09-10T09:00:00", "title": "Logbook service", "sender": "Ultra Tune Kew", "summary": "Total $410.00", "kind": "receipt"},
    {"id": 23, "added_at": "2026-10-01T09:00:00", "title": "Order 551", "sender": "Supercheap Auto", "summary": "no total here", "kind": "receipt"},
    {"id": 24, "added_at": "2026-10-02T09:00:00", "title": "Order: 27in monitor", "sender": "Officeworks", "summary": "$1,249.00", "kind": "receipt"},
    {"id": 25, "added_at": "2026-05-01T09:00:00", "title": "Fuel", "sender": "BP", "summary": "$80.00", "kind": "receipt"},   # last year
]


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_TAX_PATH", str(tmp_path / "tax.json"))
    monkeypatch.setenv("SIRISOS_TAX_CAR_PATH", str(tmp_path / "tax-car.json"))

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/siris/documents" and request.url.params.get("kind") == "receipt":
            return httpx.Response(200, json=RECEIPTS)
        return httpx.Response(404)

    monkeypatch.setattr(hub_service, "transport", httpx.MockTransport(handler))
    reset_hub(ENV)
    return TestClient(app, headers=AUTH)


def test_car_receipts_come_from_email_by_themselves(client):
    y = client.get("/api/v1/tax/car?fy=2027").json()
    got = {e["doc_id"]: e for e in y["expenses"]}
    assert set(got) == {21, 22, 23} and y["from_email_now"] == 4   # not the monitor; last year's fuel goes to 2025-26
    assert got[21]["kind"] == "fuel" and got[21]["amount"] == 92.4 and got[22]["kind"] == "service" and got[23]["kind"] == "parts"
    assert got[23]["amount"] is None and any("no amount" in c["text"] for c in y["checks"])
    # Once each: a second look doesn't add them again.
    assert client.get("/api/v1/tax/car?fy=2027").json()["from_email_now"] == 0
    # Tax claims doesn't offer them to sort; the monitor is still there.
    assert [r["doc_id"] for r in client.get("/api/v1/tax?fy=2027").json()["to_sort"]] == [24]
    # One that isn't the car's: taken out, not put back, and it goes to Tax claims to sort.
    client.delete(f"/api/v1/tax/car/expenses/{got[23]['id']}")
    assert 23 not in {e["doc_id"] for e in client.get("/api/v1/tax/car?fy=2027").json()["expenses"]}
    assert 23 in [r["doc_id"] for r in client.get("/api/v1/tax?fy=2027").json()["to_sort"]]


def test_work_share_from_trips_and_the_odometer_and_the_deduction(client):
    client.get("/api/v1/tax/car?fy=2027")   # the receipts above: $92.40 + $410.00 counted, the one with no amount not
    assert client.put("/api/v1/tax/car/opening/2027", json={"km": 50000}).status_code == 200
    r = client.post("/api/v1/tax/car/trips", json={"date": "2026-08-04", "start_km": 50100, "end_km": 50300})
    assert r.status_code == 200 and r.json()["km"] == 200 and r.json()["destination"] == "Shepparton"
    client.post("/api/v1/tax/car/trips", json={"date": "2026-08-11", "start_km": 50500, "end_km": 50700, "purpose": "GVW site visit"})
    client.post("/api/v1/tax/car/readings", json={"date": "2026-09-30", "km": 51000})
    y = client.get("/api/v1/tax/car?fy=2027").json()
    # 1,000 km driven since 1 July, 400 of them for work.
    assert (y["total_km"], y["work_km"], y["private_km"], y["work_pct"]) == (1000, 400, 600, 40)
    assert y["spent"] == 502.4 and y["deduction"] == 200.96
    assert y["defaults"]["purpose"] == "GVW site visit"   # the next trip is filled in like the last
    assert {k["kind"]: k["deduction"] for k in y["by_kind"]} == {"fuel": 36.96, "service": 164.0}
    # In Tax claims' total, and in its export.
    t = client.get("/api/v1/tax?fy=2027").json()
    assert t["car_logbook"]["deduction"] == 200.96 and t["total"] == 200.96
    assert "Car, logbook method: 40% of $502.40" in client.get("/api/v1/tax/export?fy=2027").text
    exported = client.get("/api/v1/tax/car/export?fy=2027")
    assert "Car logbook 2026-27.csv" in exported.headers["content-disposition"] and "50100,50300,200,Shepparton" in exported.text


def test_each_year_is_kept_to_look_back_on(client, monkeypatch):
    client.post("/api/v1/tax/car/trips", json={"date": "2026-03-02", "start_km": 40000, "end_km": 40300})
    client.post("/api/v1/tax/car/readings", json={"date": "2026-06-30", "km": 41000})
    client.post("/api/v1/tax/car/expenses", json={"date": "2026-04-01", "vendor": "VicRoads", "kind": "registration", "amount": 900})
    client.post("/api/v1/tax/car/trips", json={"date": "2026-07-20", "start_km": 41500, "end_km": 41700})
    y = client.get("/api/v1/tax/car?fy=2027").json()
    # 2026-27 starts from 2025-26's last reading.
    assert y["opening_km"] == 41000 and y["opening_from"] == "last year" and y["total_km"] == 700 and y["work_pct"] == 28.6
    last = next(h for h in y["history"] if h["fy"] == 2026)
    # 2025-26 had no 1 July reading: counted from its first trip, and warned about.
    assert (last["total_km"], last["work_km"], last["work_pct"], last["spent"], last["deduction"]) == (1000, 300, 30, 980, 294)   # rego, and last year's fuel from email
    assert any("No odometer reading for 1 July" in c["text"] for c in client.get("/api/v1/tax/car?fy=2026").json()["checks"])


def test_trips_are_checked_and_can_be_changed(client):
    bad = client.post("/api/v1/tax/car/trips", json={"date": "2026-08-04", "start_km": 500, "end_km": 400})
    assert bad.status_code == 422 and "more than the start" in bad.json()["detail"]
    assert client.post("/api/v1/tax/car/trips", json={"date": "nope", "start_km": 1, "end_km": 2}).status_code == 422
    trip = client.post("/api/v1/tax/car/trips", json={"date": "2026-08-04", "start_km": 100, "end_km": 300}).json()
    assert client.put(f"/api/v1/tax/car/trips/{trip['id']}", json={"end_km": 350}).json()["km"] == 250
    assert client.delete(f"/api/v1/tax/car/trips/{trip['id']}").status_code == 200
    assert client.delete(f"/api/v1/tax/car/trips/{trip['id']}").status_code == 404


def test_using_cents_per_km_as_well_is_warned_about(client):
    client.get("/api/v1/tax/car?fy=2027")
    client.put("/api/v1/tax/years/2027", json={"car_km": 1000})
    assert any("alternatives for the same car" in c["text"] for c in client.get("/api/v1/tax/car?fy=2027").json()["checks"])


def test_guesses():
    assert car.guess_kind("Shell Coles Express", "") == "fuel" and car.guess_kind("VicRoads", "Registration renewal") == "registration"
    assert car.guess_kind("Bob Jane T-Marts", "") == "parts" and car.guess_kind("Budget Direct", "Your car insurance") == "insurance"
    assert car.guess_kind("Officeworks", "Monitor") is None and car.guess_kind("Netflix", "Your subscription") is None


# 12.33.1: a logbook kept elsewhere (the ATO's myDeductions), imported, with km and no odometer readings.

MYDEDUCTIONS = """Date,km,destination,purpose
2026-07-01,199,Shepparton,Drive to Shepparton for Goulburn Valley Water
2026-07-02,185,,
2026-10-14,301,Shepparton,GVW secondment and Shepparton
"""


def test_a_logbook_imports_by_km_once_and_needs_readings_for_the_share(client):
    r = client.post("/api/v1/tax/car/trips/import", json={"csv": MYDEDUCTIONS}).json()
    assert r == {"added": 3, "skipped": 0, "problems": [], "too_many": False}
    assert client.post("/api/v1/tax/car/trips/import", json={"csv": MYDEDUCTIONS}).json()["skipped"] == 3   # twice adds nothing
    y = client.get("/api/v1/tax/car?fy=2027").json()
    assert y["work_km"] == 685 and y["trips"] == 3
    trip = next(t for t in y["trip_list"] if t["date"] == "2026-07-02")
    assert trip["start_km"] is None and trip["destination"] == "Shepparton" and trip["purpose"].startswith("Work trip")
    assert any("can't be worked out yet" in c["text"] for c in y["checks"])
    # The 1 July reading and today's: 685 of 2,740 km.
    client.put("/api/v1/tax/car/opening/2027", json={"km": 60000})
    client.post("/api/v1/tax/car/readings", json={"date": "2026-10-20", "km": 62740})
    y = client.get("/api/v1/tax/car?fy=2027").json()
    assert (y["total_km"], y["work_pct"]) == (2740, 25)
    assert not any("can't be worked out" in c["text"] or "after your latest" in c["text"] for c in y["checks"])
    client.post("/api/v1/tax/car/trips", json={"date": "2026-11-10", "km": 227})
    assert any("1 work trip is after your latest odometer reading" in c["text"] for c in client.get("/api/v1/tax/car?fy=2027").json()["checks"])
    assert ",,199,Shepparton" in client.get("/api/v1/tax/car/export?fy=2027").text


def test_import_reads_odometer_columns_australian_dates_and_says_what_it_skipped(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_TAX_CAR_PATH", str(tmp_path / "tax-car.json"))
    text = ("Vehicle,ZBN313\n\nDate,Odometer start,Odometer end,Purpose\n"
            "01/07/2026,50000,50199,GVW\n2 Jul 2026,50300,50485,GVW\nnot a date,1,2,x\n15/07/2026,500,400,backwards\n")
    r = car.import_trips(text)
    assert r["added"] == 2 and len(r["problems"]) == 2 and "Row 6" in r["problems"][0] and "more than the start" in r["problems"][1]
    trips = sorted(car.load()["trips"], key=lambda t: t["date"])
    assert [(t["date"], t["start_km"], t["km"]) for t in trips] == [("2026-07-01", 50000, 199), ("2026-07-02", 50300, 185)]
    with pytest.raises(ValueError, match="Date column"):
        car.import_trips("a,b\n1,2\n")
    with pytest.raises(ValueError, match="No km"):
        car.import_trips("Date,Purpose\n2026-07-01,x\n")


def test_a_trip_needs_both_readings_or_the_km(client):
    assert client.post("/api/v1/tax/car/trips", json={"date": "2026-08-01", "start_km": 100}).status_code == 422
    assert client.post("/api/v1/tax/car/trips", json={"date": "2026-08-01"}).status_code == 422
    trip = client.post("/api/v1/tax/car/trips", json={"date": "2026-08-01", "km": 190}).json()
    assert trip["km"] == 190 and trip["start_km"] is None
    assert client.put(f"/api/v1/tax/car/trips/{trip['id']}", json={"km": 195}).json()["km"] == 195


def test_likely_tax_back_is_the_deduction_at_your_marginal_rate(client):
    """12.34.1: the deduction comes off taxable income, so it's worth the deduction × the marginal rate."""
    client.get("/api/v1/tax/car?fy=2027")
    client.put("/api/v1/tax/car/opening/2027", json={"km": 50000})
    client.post("/api/v1/tax/car/trips", json={"date": "2026-08-04", "start_km": 50100, "end_km": 50300})
    client.post("/api/v1/tax/car/readings", json={"date": "2026-09-30", "km": 51000})
    y = client.get("/api/v1/tax/car?fy=2027").json()
    assert y["tax_rate"] == 32
    assert y["tax_back"] == round(y["deduction"] * 0.32, 2)
    assert client.put("/api/v1/tax/car/rate", json={"rate": 39}).status_code == 200
    y = client.get("/api/v1/tax/car?fy=2027").json()
    assert y["tax_rate"] == 39 and y["tax_back"] == round(y["deduction"] * 0.39, 2)
    assert y["history"][0]["tax_back"] == y["tax_back"]
    assert client.put("/api/v1/tax/car/rate", json={"rate": 60}).status_code == 422
    assert client.put("/api/v1/tax/car/rate", json={"rate": "lots"}).status_code == 422
    assert client.get("/api/v1/tax?fy=2027").json()["car_logbook"]["tax_back"] == y["tax_back"]
