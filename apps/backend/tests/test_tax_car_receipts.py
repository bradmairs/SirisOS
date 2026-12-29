"""12.34.0: car receipts uploaded and read by SirisAI, and regular car costs."""

from __future__ import annotations

from datetime import date

import httpx
import pytest
from fastapi.testclient import TestClient

from app.entrypoint import app
from app.hub import service as hub_service
from app.hub.service import reset_hub
from app.tax import car, car_read
from tests.test_hub import AUTH, ENV

FUEL = """AMPOL SHEPPARTON
123 Benalla Rd, Shepparton VIC
TAX INVOICE  ABN 40 004 201 307
Date: 03/09/2026  Time 07:42
Pump 4  Unleaded 91  52.31 L @ 1.899
SUBTOTAL  $90.36
GST  $9.04
TOTAL  $99.40
EFTPOS  $99.40
Odometer 61,240
"""

SERVICE = """Ultra Tune Kew - Tax invoice 55102
Invoice date 18 October 2026
Logbook service 60,000 km, labour and oil filter
Sub total 381.82
GST 38.18
Total $420.00
"""


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_TAX_PATH", str(tmp_path / "tax.json"))
    monkeypatch.setenv("SIRISOS_TAX_CAR_PATH", str(tmp_path / "tax-car.json"))
    monkeypatch.delenv("OLLAMA_URL", raising=False)
    monkeypatch.setattr(car, "_today", lambda: date(2026, 12, 11))
    uploads = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/siris/documents" and request.method == "POST":
            uploads["n"] += 1
            body = request.content.decode("latin-1")
            text, sender = (SERVICE, "Ultra Tune Kew") if "service.pdf" in body else (FUEL, "Ampol")
            return httpx.Response(200, json={"id": 100 + uploads["n"], "added_at": "2026-12-11T08:00:00", "title": "Tax invoice",
                                             "sender": sender, "kind": "receipt", "summary": "A receipt", "text": text, "files": []})
        if request.url.path == "/siris/documents":
            return httpx.Response(200, json=[])
        return httpx.Response(404)

    monkeypatch.setattr(hub_service, "transport", httpx.MockTransport(handler))
    reset_hub(ENV)
    return TestClient(app, headers=AUTH)


def test_rules_read_a_fuel_docket_and_a_service_invoice():
    fuel = car_read.by_rules({"text": FUEL, "sender": "Ampol", "title": "Tax invoice"})
    assert (fuel["date"], fuel["total"], fuel["kind"], fuel["litres"], fuel["odometer"]) == ("2026-09-03", 99.40, "fuel", 52.31, 61240)
    service = car_read.by_rules({"text": SERVICE, "sender": "", "title": "Tax invoice 55102"})
    assert (service["date"], service["total"], service["kind"]) == ("2026-10-18", 420.0, "service")
    assert car_read.total_in("Subtotal $10.00\nGST $1.00") == 10.0   # no total line: the largest amount
    assert car_read.date_in("Due 01/01/2099, paid 02/09/2026", latest=date(2026, 12, 11)) == "2026-09-02"   # never the future


def test_uploads_are_read_and_added_to_check(client):
    r = client.post("/api/v1/tax/car/expenses/read", files={"file": ("fuel.jpg", b"jpeg", "image/jpeg")}).json()
    e = r["expense"]
    assert (e["date"], e["vendor"], e["amount"], e["kind"], e["source"], e["check"], e["doc_id"]) == ("2026-09-03", "Ampol", 99.4, "fuel", "upload", True, 101)
    assert e["note"] == "52.31 L, odometer 61,240" and r["read"]["read_by"] == "rules" and r["same_as"] is None
    # Several at once, one after another: the second is the same purchase, and says so.
    client.post("/api/v1/tax/car/expenses/read", files={"file": ("service.pdf", b"%PDF", "application/pdf")})
    again = client.post("/api/v1/tax/car/expenses/read", files={"file": ("fuel2.jpg", b"jpeg", "image/jpeg")}).json()
    assert again["same_as"]["id"] == e["id"]
    y = client.get("/api/v1/tax/car?fy=2027").json()
    assert len(y["to_check"]) == 3 and y["spent"] == 519.4 and [p["held"]["id"] for p in y["twice"]] == [again["expense"]["id"]]   # counted once
    # Looked at: saved, no longer to check.
    assert client.put(f"/api/v1/tax/car/expenses/{e['id']}", json={"check": False}).json()["check"] is False
    assert client.post("/api/v1/tax/car/expenses/read", files={"file": ("empty.jpg", b"", "image/jpeg")}).status_code == 422


def test_the_model_reads_it_when_there_is_one_and_rules_fill_the_gaps(client, monkeypatch):
    from app.services import ollama_service

    async def complete(self, *, system, prompt):
        return 'Sure: {"date": "2026-09-04", "vendor": "Ampol Shepparton", "description": "Unleaded 52.31 L", "total": 99.4, "kind": "fuel", "litres": null, "odometer": null}'

    monkeypatch.setenv("OLLAMA_URL", "http://ollama")
    monkeypatch.setenv("SIRISOS_OLLAMA_CHAT_MODEL", "qwen")
    monkeypatch.setattr(ollama_service.OllamaChatClient, "complete", complete)
    r = client.post("/api/v1/tax/car/expenses/read", files={"file": ("fuel.jpg", b"jpeg", "image/jpeg")}).json()
    assert r["read"]["read_by"] == "model" and r["expense"]["date"] == "2026-09-04" and r["expense"]["vendor"] == "Ampol Shepparton"
    assert r["read"]["litres"] == 52.31   # the model had none; the rules did


def test_regular_costs_count_on_their_dates_and_estimate_the_year(client):
    client.put("/api/v1/tax/car/opening/2027", json={"km": 60000})
    client.post("/api/v1/tax/car/trips", json={"date": "2026-08-01", "km": 500})
    client.post("/api/v1/tax/car/readings", json={"date": "2026-12-10", "km": 62000})   # 25% work
    ins = client.post("/api/v1/tax/car/regular", json={"name": "RACV car insurance", "kind": "insurance", "amount": 80, "every": "month", "start": "2026-01-15"}).json()
    client.post("/api/v1/tax/car/regular", json={"kind": "registration", "amount": 220, "every": "quarter", "start": "2026-08-31"})
    y = client.get("/api/v1/tax/car?fy=2027").json()
    regs = {r["kind"]: r for r in y["regular"]}
    # Insurance: 15 Jul to 15 Nov so far (5), 15 Dec to 15 Jun to come (7). Rego: 31 Aug, 30 Nov so far; 28 Feb, 31 May to come.
    assert (regs["insurance"]["times"], regs["insurance"]["to_come"]) == (5, 7) and regs["insurance"]["name"] == "RACV car insurance"
    assert (regs["registration"]["times"], regs["registration"]["to_come"]) == (2, 2)
    assert y["spent"] == 840 and y["deduction"] == 210 and y["year_estimate"] == 1840 and y["deduction_by_june"] == 460
    assert any("still to come by 30 June" in c["text"] for c in y["checks"])
    # A receipt for the same insurance: possibly counted twice.
    client.post("/api/v1/tax/car/expenses", json={"date": "2026-10-15", "vendor": "RACV", "kind": "insurance", "amount": 80})
    assert any("counted twice" in c["text"] for c in client.get("/api/v1/tax/car?fy=2027").json()["checks"])
    # Ended: none after.
    client.put(f"/api/v1/tax/car/regular/{ins['id']}", json={"end": "2026-09-30"})
    y = client.get("/api/v1/tax/car?fy=2027").json()
    assert next(r for r in y["regular"] if r["kind"] == "insurance")["times"] == 3
    assert "RACV car insurance" in client.get("/api/v1/tax/car/export?fy=2027").text
    assert client.post("/api/v1/tax/car/regular", json={"amount": 10, "every": "daily", "start": "2026-08-01"}).status_code == 422
    assert client.delete(f"/api/v1/tax/car/regular/{ins['id']}").status_code == 200


def test_month_steps_keep_the_day_or_the_months_last():
    assert car._step(date(2026, 1, 31), "month", 1) == date(2026, 2, 28) and car._step(date(2026, 1, 31), "month", 2) == date(2026, 3, 31)
    assert car._step(date(2026, 7, 1), "fortnight", 2) == date(2026, 7, 29) and car._step(date(2026, 8, 31), "year", 1) == date(2027, 8, 31)
