"""A receipt with no price in its summary takes the total SirisAI read in the receipt itself, or says there's none."""

from __future__ import annotations

import pytest

from app.tax import car, service

SHOP = {"id": 1, "added_at": "2026-12-14T00:00:00", "sender": "Harbour Hardware", "title": "Order", "summary": "Harbour Hardware, 14 Dec 2026"}
FUEL = {"id": 2, "added_at": "2026-12-17T00:00:00", "sender": "Ampol", "title": "Fuel receipt", "summary": "Ampol, 17 Dec 2026"}


@pytest.fixture(autouse=True)
def _own_files(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "_path", lambda: tmp_path / "tax.json")
    monkeypatch.setattr(car, "_path", lambda: tmp_path / "car.json")


def test_where_the_price_comes_from() -> None:
    assert service.amount_of({**SHOP, "summary": "Harbour Hardware, 14 Dec 2026, $27.47", "total": 30.0}) == 27.47
    assert service.amount_of({**SHOP, "total": 30.0}) == 30.0
    for none in (SHOP, {**SHOP, "total": None}, {**SHOP, "total": 0}, {**SHOP, "total": True}, {**SHOP, "total": "30"}):
        assert service.amount_of(none) is None


def test_to_sort_says_why_there_is_none() -> None:
    def row(r):
        return service.year(2027, [r])["to_sort"][0]

    assert row({**SHOP, "total": 30.0, "no_total": None})["amount"] == 30.0 and "no_amount" not in row({**SHOP, "total": 30.0})
    assert row({**SHOP, "total": None, "no_total": "returned"})["no_amount"] == "returned"
    assert row(SHOP)["amount"] is None and row(SHOP)["no_amount"] is None   # an older SirisAI


def test_a_car_receipt_already_there_gets_its_price_to_check() -> None:
    assert car.take_from_email([FUEL]) == 1 and car.load()["expenses"][0]["amount"] is None
    assert car.take_from_email([{**FUEL, "total": 65.2}]) == 0
    e = car.load()["expenses"][0]
    assert e["amount"] == 65.2 and e["check"] is True
    # One you've looked at yourself is left as you left it.
    car.change_expense(e["id"], {"amount": None, "check": False})
    car.take_from_email([{**FUEL, "total": 65.2}])
    assert car.load()["expenses"][0]["amount"] is None


def test_a_new_one_is_to_check_only_when_its_summary_had_no_price() -> None:
    car.take_from_email([{**FUEL, "total": 65.2}, {**FUEL, "id": 3, "summary": "Ampol, 17 Dec 2026, $50.00", "total": 50.0}])
    by = {e["doc_id"]: e for e in car.load()["expenses"]}
    assert by[2]["amount"] == 65.2 and by[2]["check"] is True and by[3]["amount"] == 50.0 and "check" not in by[3]
