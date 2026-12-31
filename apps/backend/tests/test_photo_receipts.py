"""Receipts from Apple Photos. A photo is only offered for deletion once its entry and its picture are both surely here."""

import asyncio
import hashlib
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import car as garage
from app import jobs
from app.entrypoint import app
from app.hub import sirisai_api
from app.photo_receipts import service
from app.tax import car
from app.tax import service as tax
from tests.test_hub import AUTH

TAKEN = datetime(2026, 12, 26, 3, tzinfo=timezone.utc)
NOW = datetime(2026, 12, 26, 16, tzinfo=timezone.utc)
FUEL = "AMPOL SHEPPARTON\n26/12/2026\nUnleaded 91 42.50 L\nTOTAL $80.40"


def jpeg(n: int) -> bytes:
    return b"\xff\xd8\xff\xe0" + bytes([n]) * 300


class SirisAI:
    """Keeps files as SirisAI does, and answers what a test tells it to for each picture."""

    def __init__(self) -> None:
        self.says: dict[str, dict] = {}
        self.docs: dict[int, dict] = {}
        self.files: dict[int, bytes] = {}
        self.sent: list[str] = []
        self.status = 200

    def expect(self, data: bytes, **says) -> None:
        self.says[hashlib.sha256(data).hexdigest()] = says

    async def raw(self, hub, method, path, timeout=60.0, **kw):
        def reply(status, body=None, content=b"x"):
            return SimpleNamespace(status_code=status, json=lambda: body, content=content, text="")
        if self.status != 200:
            return reply(self.status)
        if method == "POST" and path == "/siris/documents/receipts/photo":
            _, data, _ = kw["files"]["file"]
            self.sent.append(kw["data"]["taken"])
            says = dict(self.says[hashlib.sha256(data).hexdigest()])
            if not says.get("receipt", True):
                return reply(200, says)
            n = len(self.docs) + 1
            text = says.pop("text", "")
            self.docs[n] = {"id": n, "title": says.pop("title", "Receipt"), "text": text, "files": ["email.txt", "r.jpg"], "receipt_file": "r.jpg"}
            self.files[n] = data
            return reply(200, {"receipt": True, "car": None, "duplicate_of": None, "things": [], "already": 0, "bought": "2026-12-26", **says, "document": self.docs[n]})
        n = int(path.split("/")[3])
        if n not in self.docs:
            return reply(404)
        return reply(200, content=self.files[n]) if "/files/" in path else reply(200, self.docs[n])


@pytest.fixture
def ai(monkeypatch, tmp_path):
    for name, file in {"PHOTO_RECEIPTS": "photo-receipts.json", "TAX_CAR": "tax-car.json", "CAR": "car.json", "TAX": "tax.json"}.items():
        monkeypatch.setenv(f"SIRISOS_{name}_PATH", str(tmp_path / file))
    fake = SirisAI()
    monkeypatch.setattr(sirisai_api, "raw", fake.raw)
    return fake


def send(n: int, now: datetime = NOW) -> dict:
    item = service.add(jpeg(n), f"P{n}/L0/001", TAKEN)
    asyncio.run(service.process(None, now))
    return next(i for i in service.load()["items"] if i["id"] == item["id"])


def ready() -> list[str]:
    return [r["apple"] for r in asyncio.run(service.ready(None))]


def test_a_fuel_docket_goes_in_the_car_logbook_with_its_litres(ai, tmp_path) -> None:
    ai.expect(jpeg(1), shop="Ampol Shepparton", total=80.4, car="fuel", text=FUEL)
    item = send(1)
    (e,) = car.load()["expenses"]
    assert (e["kind"], e["amount"], e["date"], e["doc_id"], e["source"], e["check"]) == ("fuel", 80.4, "2026-12-26", 1, "photo", True)
    assert garage.load()["fills"][e["id"]]["litres"] == 42.5
    assert item["state"] == "filed" and service.where(item) == "Car logbook" and ai.sent == ["2026-12-26"]
    assert ready() == ["P1/L0/001"]
    assert not list((tmp_path / "photo-receipts").iterdir())  # SirisAI has the picture; no copy is left here
    assert car.take_from_email([{"id": 1, "sender": "Ampol", "title": "Fuel", "added_at": "2026-12-26", "summary": "$80.40"}]) == 0


@pytest.mark.parametrize("day", ["2026-12-26", "2026-12-27"])
def test_a_purchase_typed_in_already_gets_the_receipt_and_nothing_else_changes(ai, day) -> None:
    mine = garage.add_fill(day, 42.5, 80.4, None, True, "Ampol by hand")
    ai.expect(jpeg(1), shop="Ampol", total=80.4, car="fuel", text=FUEL)
    item = send(1)
    (e,) = car.load()["expenses"]
    assert e == {**mine, "doc_id": 1, "has_receipt": True}
    assert item["already"] and service.where(item) == "Already in Car logbook" and ready() == ["P1/L0/001"]


def test_a_second_photo_or_an_emailed_twin_adds_nothing(ai) -> None:
    car.add_expense({"date": "2026-12-26", "vendor": "Ampol app", "kind": "fuel", "amount": 80.4, "doc_id": 900}, source="auto")
    ai.expect(jpeg(1), shop="Ampol", total=80.4, car="fuel", text=FUEL)
    ai.expect(jpeg(2), shop="Ampol", total=80.4, car="fuel", text=FUEL, duplicate_of=1)
    assert send(1)["state"] == send(2)["state"] == "filed"
    assert len(car.load()["expenses"]) == 1 and car.load()["expenses"][0]["doc_id"] == 900
    assert car.take_from_email([{"id": 1, "sender": "Ampol", "title": "Fuel", "added_at": "2026-12-26", "summary": "$80.40"}]) == 0
    assert 1 in tax.load()["not_tax"] and sorted(ready()) == ["P1/L0/001", "P2/L0/001"]


def test_the_tax_page_opened_mid_read_doesnt_make_two(ai) -> None:
    mine = car.add_expense({"date": "2026-12-26", "vendor": "Mine", "kind": "fuel", "amount": 80.4})
    car.take_from_email([{"id": 1, "sender": "Ampol", "title": "Fuel", "added_at": "2026-12-26", "summary": "$80.40"}])
    ai.expect(jpeg(1), shop="Ampol", total=80.4, car="fuel", text=FUEL)
    assert send(1)["expense_id"] == mine["id"]
    assert [e["vendor"] for e in car.load()["expenses"]] == ["Mine"]


def test_the_same_amount_a_few_days_off_is_only_a_maybe_so_the_photo_stays(ai) -> None:
    car.add_expense({"date": "2026-12-23", "vendor": "Ampol", "kind": "fuel", "amount": 80.4})
    ai.expect(jpeg(1), shop="Ampol", total=80.4, car="fuel", text=FUEL)
    item = send(1)
    assert item["state"] == "unsure" and "23 Dec" in item["why"] and ready() == [] and len(car.load()["expenses"]) == 1


def test_other_receipts_and_a_coffee_from_the_servo_stay_out_of_the_car(ai) -> None:
    claim = tax.add({"date": "2026-12-26", "description": "Boots", "category": "other-work", "amount": 189})
    ai.expect(jpeg(1), shop="Totally Workwear", total=189.0, text="Boots 189.00", things=["Work boots"])
    ai.expect(jpeg(2), shop="7-Eleven", total=4.5, text="Large coffee 4.50")
    assert service.where(send(1)) == "Receipts and Things" and service.where(send(2)) == "Receipts"
    assert car.load()["expenses"] == [] and car.load()["not_car"] == [2]
    assert next(c for c in tax.load()["claims"] if c["id"] == claim["id"])["doc_id"] == 1
    assert len(ready()) == 2


def test_what_isnt_surely_a_receipt_stays_in_photos(ai) -> None:
    ai.expect(jpeg(1), receipt=False, unsure=True, why="Looks like a receipt, but the total couldn't be read for sure.")
    ai.expect(jpeg(2), receipt=False, unsure=False, why="It isn't a receipt.")
    assert send(1)["state"] == "unsure" and send(2)["state"] == "no" and ready() == []
    assert [i["state"] for i in service.overview()["items"]] == ["unsure"]


def test_a_photo_isnt_offered_unless_its_entry_and_picture_are_there_right_now(ai) -> None:
    ai.expect(jpeg(1), shop="Ampol", total=80.4, car="fuel", text=FUEL)
    item = send(1)
    whole = ai.files[1]
    ai.files[1] = whole[:-1]                       # not the same picture any more
    assert ready() == [] and "read back" in service.load()["items"][0]["held"]
    ai.files[1] = whole
    ai.status = 503                                # SirisAI away
    assert ready() == []
    ai.status = 200
    assert ready() == ["P1/L0/001"] and service.load()["items"][0]["held"] is None
    car.remove_expense(item["expense_id"], not_car=True)  # Brad took the entry out
    assert ready() == [] and "logbook" in service.load()["items"][0]["held"]
    ai.expect(jpeg(2), shop="Bunnings", total=20.0, text="x")
    send(2)
    assert ready() == ["P2/L0/001"]
    del ai.docs[2]
    assert ready() == []


def test_sirisai_away_means_wait_and_try_again(ai) -> None:
    ai.expect(jpeg(1), shop="Ampol", total=80.4, car="fuel", text=FUEL)
    ai.status = 503
    assert send(1)["state"] == "waiting"
    ai.status = 200
    assert asyncio.run(service.process(None, NOW + timedelta(minutes=5))) == 0   # not yet
    assert asyncio.run(service.process(None, NOW + timedelta(minutes=20))) == 1
    assert ready() == ["P1/L0/001"]


def test_the_morning_notification_comes_once_a_batch_without_amounts(ai) -> None:
    ai.expect(jpeg(1), shop="Ampol", total=80.4, car="fuel", text=FUEL)
    send(1)
    filed = datetime.fromisoformat(service.load()["items"][0]["filed"])
    morning = filed.replace(hour=7, minute=30) + timedelta(days=1 if filed.hour >= 7 else 0)
    m = service.message(morning)
    assert m["title"] == "1 receipt filed from your photos" and m["body"] == "Ampol. Tap to delete the photo."
    assert service.message(morning.replace(hour=5)) is None
    service.seen_phone(True)
    assert service.message(morning)["body"] == "Ampol."
    service.gone(["P1/L0/001"])
    assert service.message(morning) is None


def test_the_routes_the_app_uses(ai) -> None:
    c = TestClient(app)
    ai.expect(jpeg(1), shop="Ampol", total=80.4, car="fuel", text=FUEL)
    def post(data=jpeg(1)):
        return c.post("/api/v1/photo-receipts", headers=AUTH, files={"photo": ("p.jpg", data, "image/jpeg")}, data={"apple": "P1/L0/001", "taken": "2026-12-26T14:00:00+11:00"})
    assert c.get("/api/v1/photo-receipts").status_code == 401
    assert post(b"GIF89a").status_code == 422
    assert post().json()["skipped"] is False and post().json()["skipped"] is True
    asyncio.run(service.process(None))
    body = c.get("/api/v1/photo-receipts/phone?album=true", headers=AUTH).json()
    assert body["on"] and body["days"] == 30 and body["have"] == body["filed"] == ["P1/L0/001"] and body["waiting"] == 0
    (r,) = body["ready"]
    assert {"id", "apple", "shop", "total", "bought", "place"} <= set(r) and r["place"] == "Car logbook"
    listed = c.get("/api/v1/photo-receipts", headers=AUTH).json()
    assert listed["phone"]["album"] and listed["items"][0]["where"] == "Car logbook" and "apple" not in listed["items"][0]
    assert c.post("/api/v1/photo-receipts/gone", headers=AUTH, json={"apple": ["P1/L0/001", "other"]}).json() == {"deleted": 1}
    assert c.post(f"/api/v1/photo-receipts/{r['id']}/leave", headers=AUTH).status_code == 404
    assert c.get("/api/v1/photo-receipts/phone", headers=AUTH).json()["ready"] == []


def test_leaving_one_in_photos_and_turning_it_off(ai, monkeypatch, tmp_path) -> None:
    ai.expect(jpeg(1), shop="Bunnings", total=20.0, text="x")
    service.leave(send(1)["id"])
    assert ready() == [] and service.overview()["items"][0]["state"] == "kept"
    monkeypatch.setattr(jobs, "turned_off", lambda: {"photo-receipts": "now"})
    assert asyncio.run(service.for_phone(None, False))["on"] is False


# -- parking and tolls: 12.110.0 put them in the car log, and Brad had that taken back ---------------------------------------------

def test_parking_goes_in_receipts_and_is_offered_to_claims(ai) -> None:
    for n, day in ((1, "2026-12-09"), (2, "2026-12-10")):
        ai.expect(jpeg(n), shop="Care Park P/L", title="Care Park: parking", total=9.0, text="CARE PARK TOTAL $9.00", bought=day)
        assert service.where(send(n)) == "Receipts"
    emailed = [{"id": n, "sender": "Care Park P/L", "title": "Parking", "added_at": f"2026-12-{8 + n:02}", "summary": "$9.00"} for n in (1, 2)]
    assert car.take_from_email(emailed) == 0 and car.load()["expenses"] == []
    assert [r["doc_id"] for r in tax.year(2027, emailed)["to_sort"]] == [2, 1]
    assert len(ready()) == 2


def _item(ai, n: int, shop: str, total: float, day: str, state: str = "filed", title: str = "Receipt", **more) -> None:
    ai.docs[n], ai.files[n] = {"id": n, "title": title, "text": "", "files": ["r.jpg"], "receipt_file": "r.jpg"}, jpeg(n)
    service._edit(lambda doc: doc["items"].append(  # noqa: SLF001
        {"id": f"pr_{n}", "apple": f"P{n}/L0/001", "taken": f"{day}T03:00:00+00:00", "added": f"{day}T04:00:00+00:00", "state": state, "filed": f"{day}T04:00:00+00:00",
         "sha": hashlib.sha256(jpeg(n)).hexdigest(), "tries": 0, "doc_id": n, "main_doc": n, "shop": shop, "title": title, "bought": day, "total": total,
         "things": [], "already": False, "place": "receipts", **more}))


def _parked(n: int, day: str, source: str = "photo", **more) -> str:
    """An entry as 12.110.0 made it."""
    return car.add_expense({"date": day, "vendor": "Care Park P/L", "description": "Parking", "kind": "parking", "amount": 9, "doc_id": n, "has_receipt": True, **more}, source=source)["id"]


def test_parking_put_in_the_car_log_by_itself_comes_out_once_and_what_you_typed_stays(ai) -> None:
    mine = car.add_expense({"date": "2026-12-08", "vendor": "Wilson Parking", "kind": "parking", "amount": 20})["id"]
    fuel = car.add_expense({"date": "2026-12-08", "vendor": "Ampol", "kind": "fuel", "amount": 50, "doc_id": 9, "has_receipt": True}, source="photo")["id"]
    claim = tax.add({"date": "2026-12-09", "vendor": "Care Park", "category": "travel", "amount": 9, "doc_id": 1})
    _item(ai, 1, "Care Park P/L", 9.0, "2026-12-09", place="car", expense_id=_parked(1, "2026-12-09"))
    _item(ai, 2, "Care Park P/L", 9.0, "2026-12-10", state="deleted", place="car", already=True, expense_id=_parked(2, "2026-12-10", source="auto"))
    _item(ai, 3, "Care Park P/L", 9.0, "2026-12-16", place="car", expense_id="car_gone")   # its entry taken out by hand already
    _item(ai, 4, "Wilson Parking", 20.0, "2026-12-08", place="car", expense_id=mine)
    _item(ai, 9, "Ampol", 50.0, "2026-12-08", place="car", expense_id=fuel)
    assert service.undo_parking() == 2 and service.undo_parking() == 0
    assert {e["id"] for e in car.load()["expenses"]} == {mine, fuel}
    assert [service.where(i) for i in service.load()["items"]] == ["Receipts", "Receipts", "Receipts", "Car logbook", "Car logbook"]
    assert [c["id"] for c in tax.load()["claims"]] == [claim["id"]]
    assert service.refile() == 0
    assert set(ready()) == {f"P{n}/L0/001" for n in (1, 3, 4, 9)}   # every receipt still has its picture
    y = car.year(2027)
    assert y["spent"] == 50 and y["parking"]["spent"] == 20 and "parking" in [k["id"] for k in y["kinds"]]
    car.change_expense(fuel, {"kind": "parking"})   # put there by you, after the undo
    assert service.undo_parking() == 0 and len(car.load()["expenses"]) == 2


def test_nothing_to_undo_changes_nothing(ai) -> None:
    _item(ai, 1, "Care Park P/L", 9.0, "2026-12-09")
    before = (car.load(), service.load())
    assert service.undo_parking() == 0 and (car.load(), service.load()) == before
    assert "parking" not in [k["id"] for k in car.year(2027)["kinds"]]


def test_starting_up_takes_the_parking_out(ai) -> None:
    from fastapi.testclient import TestClient

    from app.entrypoint import app

    _parked(1, "2026-12-09")
    with TestClient(app):
        assert car.load()["expenses"] == []


def test_a_windscreen_filed_before_still_joins_the_car_log_once(ai) -> None:
    _item(ai, 1, "National Windscreens", 300.0, "2026-12-09")
    _item(ai, 2, "United Petroleum", 7.2, "2026-12-10")   # food from a servo
    assert service.refile() == 1 and service.refile() == 0
    assert [(e["kind"], e["doc_id"]) for e in car.load()["expenses"]] == [("service", 1)]
