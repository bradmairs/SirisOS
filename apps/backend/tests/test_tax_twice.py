"""Fuel claimed from email goes in the car log, and one purchase counts once across Claims and the car log."""

from __future__ import annotations

import httpx
import pytest
from fastapi.testclient import TestClient

from app import car as garage
from app.entrypoint import app
from app.hub import service as hub_service
from app.hub.service import reset_hub
from app.tax import car, service, twice
from tests.test_hub import AUTH, ENV


def receipt(n: int, sender: str, title: str, total: str, day: str = "2026-12-17", **k):
    return {"id": n, "added_at": f"{day}T09:00:00", "title": title, "sender": sender, "summary": f"{sender}, {total}", "kind": "receipt", **k}


@pytest.fixture
def emails():
    return []


@pytest.fixture
def client(monkeypatch, tmp_path, emails):
    for name in ("TAX", "TAX_CAR", "CAR"):
        monkeypatch.setenv(f"SIRISOS_{name}_PATH", str(tmp_path / f"{name}.json"))
    monkeypatch.setattr(hub_service, "transport", httpx.MockTransport(
        lambda r: httpx.Response(200, json=emails) if r.url.path == "/siris/documents" else httpx.Response(404)))
    reset_hub(ENV)
    return TestClient(app, headers=AUTH)


def tax(client):
    return client.get("/api/v1/tax?fy=2027").json()


def log(client):
    return client.get("/api/v1/tax/car?fy=2027").json()


def spend(client, **k):
    r = client.post("/api/v1/tax/car/expenses", json={"date": "2026-12-17", "vendor": "Corner Fuel", "kind": "fuel", "amount": 65.2, **k})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def claim(client, **k):
    r = client.post("/api/v1/tax/claims", json={"date": "2026-12-17", "vendor": "Corner Fuel", "description": "Petrol", "amount": 65.2, "category": "travel", **k})
    assert r.status_code == 200, r.text
    return r.json()


def test_fuel_claimed_from_email_goes_in_the_car_log_only(client, emails):
    emails.append(receipt(31, "United Petroleum", "Fuel", "$65.20"))
    first = log(client)["expenses"][0]
    client.delete(f"/api/v1/tax/car/expenses/{first['id']}?not_car=true")   # taken out of the log once
    row = tax(client)["to_sort"][0]
    assert row["doc_id"] == 31 and row["car_kind"] == "fuel" and "like" not in row
    body = {k: row[k] for k in ("doc_id", "date", "vendor", "description", "amount", "category")}
    assert client.post("/api/v1/tax/claims", json=body).json()["in"] == "car"   # an older app, which doesn't say
    y = tax(client)
    assert y["claims"] == [] and y["to_sort"] == [] and [(e["doc_id"], e["kind"], e["amount"]) for e in log(client)["expenses"]] == [(31, "fuel", 65.2)]
    assert client.post("/api/v1/tax/claims", json={**body, "car": "fuel"}).status_code == 422 and len(car.load()["expenses"]) == 1
    assert "claims" not in client.post("/api/v1/tax/claims", json={**body, "car": False, "doc_id": 99}).json() and len(service.load()["claims"]) == 1   # a hire car


def test_fuel_sirisai_read_on_a_receipt_from_a_name_it_doesnt_know(client, emails):
    emails += [receipt(32, "Corner Street", "Receipt", "$50.00", fuel=True), receipt(33, "Paper Shop", "Pens", "$9.00", fuel=False)]
    service.not_tax(32)
    assert log(client)["expenses"] == []   # put aside before: left aside
    service.not_tax(32, False)
    assert [e["doc_id"] for e in log(client)["expenses"]] == [32] and [r["doc_id"] for r in tax(client)["to_sort"]] == [33]


def test_a_typed_fill_up_and_its_email_count_once_and_become_one(client, emails):
    fill = client.post("/api/v1/car/fills", json={"date": "2026-12-16", "litres": 36.2, "amount": 65.2, "where": "United"}).json()
    emails.append(receipt(31, "United Petroleum", "Fuel", "$65.20"))
    y = log(client)
    assert len(y["expenses"]) == 2 and y["spent"] == 65.2
    [p] = y["twice"]
    assert p["counted"]["id"] == fill["id"] and p["held"]["doc_id"] == 31 and tax(client)["twice"] == [p]
    assert client.get("/api/v1/car").json()["costs"]["last_12"]["total"] in (0, 65.2)
    assert client.post("/api/v1/tax/twice", json={"keep": fill["id"], "other": p["held"]["id"], "same": True}).status_code == 200
    y = log(client)
    assert [(e["id"], e["doc_id"]) for e in y["expenses"]] == [(fill["id"], 31)] and y["twice"] == [] and y["spent"] == 65.2
    assert tax(client)["to_sort"] == [] and garage.load()["fills"][fill["id"]]["litres"] == 36.2


def test_a_claim_and_the_car_log_count_once_until_you_say(client):
    e, c = spend(client), claim(client)["id"]
    y = tax(client)
    assert y["claims"][0]["held"] and y["claims"][0]["claimable"] == 0 and y["total"] == 65.2 * log(client)["work_pct"] / 100
    assert len(y["claims"]) == 1 and len(car.load()["expenses"]) == 1   # nothing went
    client.post("/api/v1/tax/twice", json={"keep": e, "other": c, "same": False})
    y = tax(client)
    assert y["twice"] == [] and y["claims"][0]["claimable"] == 65.2
    assert client.post("/api/v1/tax/twice", json={"keep": e, "other": "tx_none", "same": True}).status_code == 404


def test_keeping_the_claim_takes_the_receipt_and_the_email_isnt_offered_again(client, emails):
    emails.append(receipt(31, "United Petroleum", "Fuel", "$65.20"))
    c = claim(client, vendor="United")["id"]
    e = log(client)["expenses"][0]["id"]
    client.post("/api/v1/tax/twice", json={"keep": c, "other": e, "same": True})
    y = tax(client)
    assert log(client)["expenses"] == [] and y["to_sort"] == [] and y["claims"][0]["doc_id"] == 31 and y["claims"][0]["claimable"] == 65.2


def test_a_second_receipt_for_one_purchase_is_put_aside(client, emails):
    emails += [receipt(31, "United Petroleum", "Fuel", "$65.20"), receipt(32, "United United Petroleum", "Tax invoice", "$65.20", day="2026-12-18")]
    [p] = log(client)["twice"]
    client.post("/api/v1/tax/twice", json={"keep": p["counted"]["id"], "other": p["held"]["id"], "same": True})
    assert len(log(client)["expenses"]) == 1 and tax(client)["to_sort"] == []


def test_the_same_receipt_in_both_can_only_count_once(client):
    e, c = spend(client, doc_id=7), claim(client, doc_id=7, car=False, amount=60)["id"]
    [p] = tax(client)["twice"]
    assert p["same_receipt"] and client.post("/api/v1/tax/twice", json={"keep": e, "other": c, "same": False}).status_code == 422


@pytest.mark.parametrize("other", [{"amount": 65.21}, {"date": "2026-12-21"}, {"vendor": "Lamp Shop", "description": "Lamp"}, {"reimbursed": True}])
def test_what_isnt_one_purchase(client, other):
    spend(client)
    claim(client, **other)
    assert tax(client)["twice"] == []


def test_two_claims_are_never_paired(client):
    claim(client)
    claim(client)
    assert tax(client)["twice"] == [] and tax(client)["total"] == 130.4


def test_a_receipt_to_sort_says_its_like_one_in_the_log(client, emails):
    e = spend(client, vendor="United")
    emails.append(receipt(31, "United Petroleum", "Fuel", "$65.20"))
    book = car.load()
    book["not_car"] = [31]
    car._save(book)
    assert tax(client)["to_sort"][0]["like"]["id"] == e
    # The log's own row can open it, though it was never linked.
    row = log(client)["expenses"][0]
    assert row["receipt_like"] == 31 and "doc_id" not in row and "receipt_like" not in car.load()["expenses"][0]


def test_a_claim_moves_to_the_log_when_you_say(client):
    c = claim(client)["id"]
    assert client.post(f"/api/v1/tax/claims/{c}/to-car").json()["kind"] == "fuel"
    assert service.load()["claims"] == [] and car.load()["expenses"][0]["amount"] == 65.2
    assert client.post(f"/api/v1/tax/claims/{c}/to-car").status_code == 404


def test_one_car_is_claimed_one_way(client):
    spend(client, amount=100)
    client.put("/api/v1/tax/years/2027", json={"car_km": 1000})   # $880 at cents per km
    client.post("/api/v1/tax/car/trips", json={"date": "2026-12-17", "km": 100})
    y = tax(client)
    assert y["car_logbook"]["deduction"] == 100 and y["total"] == 880 and y["car"]["counted"] and not y["car_logbook"]["counted"]
    assert "logbook method" not in client.get("/api/v1/tax/export?fy=2027").text
    client.put("/api/v1/tax/years/2027", json={"car_other": True})
    y = tax(client)
    assert y["total"] == 980 and "counted" not in y["car"]


def test_a_regular_cost_claimed_too_is_pointed_out(client):
    client.post("/api/v1/tax/car/regular", json={"name": "RACV", "kind": "roadside", "amount": 120, "every": "year", "start": "2026-10-01"})
    claim(client, vendor="RACV", description="Membership", amount=120)
    assert any("regular costs" in c["text"] for c in tax(client)["checks"])


def test_the_pairing_keeps_the_entry_with_more_about_it(client):
    plain = spend(client)
    fill = client.post("/api/v1/car/fills", json={"date": "2026-12-17", "litres": 36.2, "amount": 65.2, "where": "Corner Fuel"}).json()["id"]
    [p] = twice.pairs()
    assert (p["counted"]["id"], p["held"]["id"]) == (fill, plain)


# -- a fill-up's receipt, its km, or both (12.106.0) ---------------------------------------------------

def fuel(client):
    return client.get("/api/v1/car").json()["fuel"]


def put(client, id_, **k):
    return client.put(f"/api/v1/car/fills/{id_}", json=k)


def test_km_and_litres_go_on_a_fuel_receipt_from_email(client, emails):
    emails += [receipt(31, "United Petroleum", "Receipt", "$65.20", "2026-12-10"), receipt(32, "Ampol", "Receipt", "$60.00")]
    assert client.post("/api/v1/tax/car/from-email").json() == {"added": 2} and client.post("/api/v1/tax/car/from-email").json() == {"added": 0}
    newer, older = fuel(client)["fills"]
    assert older["doc_id"] == 31 and older["litres"] is None and older["km"] is None and older["full"] is True and older["amount"] == 65.2
    assert put(client, older["id"], litres=36, km=30000).status_code == 200
    assert put(client, newer["id"], km=30500).status_code == 200      # the km alone
    assert fuel(client)["per_100"] is None                            # its litres aren't known, so nothing's made up
    assert put(client, newer["id"], litres=35).status_code == 200
    f = fuel(client)
    assert f["per_100"] == 7.0 and [x["doc_id"] for x in f["fills"]] == [32, 31]
    y = log(client)
    assert y["spent"] == 125.2 and y["latest_km"] == 30500 and [r["km"] for r in y["readings"]] == [30500, 30000]
    assert y["expenses"][0]["fill"] == {"litres": 35, "km": 30500, "full": True} and y["expenses"][0]["description"] == "Receipt"


def test_changing_the_km_or_date_moves_its_reading_and_never_goes_backwards(client):
    a = client.post("/api/v1/car/fills", json={"date": "2026-12-01", "litres": 40, "amount": 70, "km": 1000}).json()["id"]
    b = client.post("/api/v1/car/fills", json={"date": "2026-12-10", "litres": 40, "amount": 71, "km": 1500}).json()["id"]
    r = put(client, a, km=1600)
    assert r.status_code == 422 and "only at 1,500" in r.json()["detail"]
    assert put(client, a, km=900, date="2026-12-02").status_code == 200
    readings = lambda: [(r["date"], r["km"]) for r in car.load()["readings"]]  # noqa: E731
    assert sorted(readings()) == [("2026-12-02", 900), ("2026-12-10", 1500)]
    client.put(f"/api/v1/tax/car/expenses/{b}", json={"date": "2026-12-11"})   # changed in the logbook instead
    assert sorted(readings()) == [("2026-12-02", 900), ("2026-12-11", 1500)]
    assert put(client, b, km=None).status_code == 200 and readings() == [("2026-12-02", 900)]
    client.delete(f"/api/v1/tax/car/expenses/{a}")
    assert readings() == [] and a not in garage.load()["fills"]


def test_a_typed_fill_up_is_given_its_receipt(client, emails):
    fill = client.post("/api/v1/car/fills", json={"date": "2026-12-16", "litres": 36.2, "amount": 65.2, "km": 1000, "where": "United"}).json()["id"]
    assert put(client, fill, doc_id=90).status_code == 200            # a photo just kept
    assert fuel(client)["fills"][0]["doc_id"] == 90 and car.load()["expenses"][0]["has_receipt"] is True
    assert put(client, fill, doc_id=None).status_code == 200 and "doc_id" not in fuel(client)["fills"][0]
    emails.append(receipt(31, "United Petroleum", "Receipt", "$65.20"))
    log(client)
    row, = fuel(client)["fills"]                                      # one row: the email is offered on it, and isn't a second cost
    assert row["id"] == fill and row["maybe"]["doc_id"] == 31 and log(client)["spent"] == 65.2
    assert put(client, fill, doc_id=31).status_code == 200
    e, = log(client)["expenses"]
    assert (e["id"], e["doc_id"], e["amount"], e["fill"]["km"]) == (fill, 31, 65.2, 1000) and car.load()["not_car"] == []
    assert put(client, fill, doc_id=None).status_code == 200          # taken off again: the emailed one comes back
    assert len(log(client)["expenses"]) == 2


def test_adding_a_fill_up_with_a_receipt_already_here_is_one_cost(client, emails):
    emails.append(receipt(31, "United Petroleum", "Receipt", "$65.20"))
    log(client)
    r = client.post("/api/v1/car/fills", json={"date": "2026-12-17", "km": 1000, "doc_id": 31})
    e, = log(client)["expenses"]
    assert r.json()["id"] == e["id"] and e["amount"] == 65.2 and e["fill"]["km"] == 1000 and e["vendor"] == "United Petroleum"
    r = client.post("/api/v1/car/fills", json={"date": "2026-12-17", "amount": 5, "doc_id": 31})
    assert r.status_code == 422 and "already on another" in r.json()["detail"]
    assert client.post("/api/v1/car/fills", json={"date": "2026-12-17", "litres": 5}).status_code == 422   # no cost and no receipt


def test_a_receipt_on_a_claim_or_a_service_isnt_taken(client):
    claim(client, doc_id=50, vendor="Hardware", description="Gloves")
    spend(client, kind="service", vendor="Mechanic", doc_id=51)
    fill = client.post("/api/v1/car/fills", json={"date": "2026-12-16", "litres": 36.2, "amount": 60}).json()["id"]
    for doc in (50, 51):
        assert put(client, fill, doc_id=doc).status_code == 422
    assert len(car.load()["expenses"]) == 2


def test_removing_an_emailed_one_here_keeps_it_out(client, emails):
    emails.append(receipt(31, "United Petroleum", "Receipt", "$65.20"))
    log(client)
    assert client.delete(f"/api/v1/car/fills/{fuel(client)['fills'][0]['id']}").status_code == 200
    assert log(client)["expenses"] == [] and fuel(client)["fills"] == []
    assert put(client, "car_0123456789", km=5).status_code == 404


def test_km_on_a_receipt_whose_price_wasnt_read(client, emails):
    emails.append(receipt(31, "United Petroleum", "Receipt", None))
    log(client)
    row, = fuel(client)["fills"]
    r = put(client, row["id"], date=row["date"], litres=None, amount=None, km=1000, full=True, where=row["where"], doc_id=31)
    assert r.status_code == 200, r.text
    e, = log(client)["expenses"]
    assert e["amount"] is None and e["fill"]["km"] == 1000 and e["doc_id"] == 31
    assert put(client, row["id"], amount=65.2).status_code == 200
    book = car.load()
    book["expenses"][0]["check"] = True                               # a price to look at
    car._save(book)
    put(client, row["id"], amount=65.2, km=1010)
    assert car.load()["expenses"][0]["check"] is True                 # the km doesn't say it's right
    put(client, row["id"], amount=56.2)
    assert not car.load()["expenses"][0].get("check")


def test_parking_from_email_stays_out_of_the_log_and_is_offered_to_claims(client, emails):
    emails.append(receipt(60, "Linkt", "Toll account", "$12.00"))
    assert log(client)["expenses"] == []
    (r,) = tax(client)["to_sort"]
    assert r["doc_id"] == 60 and r["category"] == "travel" and "car_kind" not in r
    claim(client, vendor="Linkt", description="Toll account", amount=12, doc_id=60)
    page = tax(client)
    assert page["twice"] == [] and page["total"] == 12 and page["to_sort"] == []


def test_parking_typed_in_the_log_doesnt_stop_a_claim_for_it(client):
    spend(client, kind="parking", vendor="Care Park", amount=9)
    claim(client, vendor="Care Park", description="Parking", amount=9)
    assert tax(client)["twice"] == [] and tax(client)["total"] == 9


def test_two_the_same_on_one_day_are_asked_about(client):
    spend(client, kind="parking", vendor="Care Park", amount=9, date="2026-12-09")
    spend(client, kind="parking", vendor="Care Park", amount=9, date="2026-12-10")
    assert log(client)["twice"] == []
    spend(client, kind="parking", vendor="Care Park", amount=9, date="2026-12-10")
    assert len(log(client)["twice"]) == 1


@pytest.mark.parametrize(("shop", "title", "kind"), [("Care Park P/L", "", None), ("Wilson Parking", "", None), ("Linkt", "Tolls", None),
                                                     ("Supercheap Auto", "Parking sensor kit", "parts"), ("Toll IPEC", "Delivery", None), ("Village Roadshow Theme Parks", "Tickets", None),
                                                     ("National Windscreens", "", "service")])
def test_parking_isnt_picked_up_as_the_cars(shop, title, kind):
    assert car.guess_kind(shop, title) == kind


def test_the_export_leaves_parking_out_of_the_work_share(client):
    spend(client, kind="parking", vendor="Care Park", amount=9, date="2026-12-09")
    text = client.get("/api/v1/tax/car/export", params={"fy": 2027}).text
    assert "none: see Tax claims" in text and "Total spent,0.00" in text and "Parking and tolls,9.00" in text
