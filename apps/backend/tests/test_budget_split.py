"""11.12: splitting the budget between incomes."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.budget import split
from app.entrypoint import app
from tests.test_hub import AUTH

BUDGET = {
    "currency": "AUD",
    "income": [{"id": "sam", "name": "Sam's Pay", "amount": 6000, "every": "monthly"},
               {"id": "alex", "name": "Alex's Pay", "amount": 1846.15, "every": "fortnightly"},   # 4000 a month
               {"id": "allow", "name": "Car Allowance", "amount": 1000, "every": "monthly"}],
    "sections": {
        "expenses": [{"id": "rent", "name": "Rent", "amount": 3000, "every": "monthly"},
                     {"id": "power", "name": "Electricity", "amount": 600, "every": "quarterly"},   # 200 a month
                     {"id": "gymb", "name": "Gym - Sam", "amount": 100, "every": "monthly"}],
        "savings": [{"id": "house", "name": "House", "amount": 2000, "every": "monthly"}],
        "spending": [{"id": "ss", "name": "Sam", "amount": 500, "every": "monthly"},
                     {"id": "sa", "name": "Alex", "amount": 500, "every": "monthly"},
                     {"id": "joint", "name": "Joint", "amount": 1700, "every": "monthly"}],
    },
}


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_BUDGET_PATH", str(tmp_path / "budget.json"))
    monkeypatch.setenv("SIRISOS_BUDGET_SPLIT_PATH", str(tmp_path / "budget-split.json"))
    c = TestClient(app, headers=AUTH)
    assert c.put("/api/v1/budget", json=BUDGET).status_code == 200
    return c


def by(result, sid):
    return next(s for s in result["sources"] if s["id"] == sid)


def test_by_income_everyone_puts_in_the_same_share_and_personal_lines_stay_with_their_owner(client):
    r = client.post("/api/v1/budget/split/preview", json={"sources": ["sam", "alex"], "method": "income"}).json()
    assert r["total"] == 8000 and r["income"] == pytest.approx(10000, abs=0.05) and r["short"] == 0
    sam, alex = by(r, "sam"), by(r, "alex")
    assert sam["total"] == pytest.approx(4800, abs=1) and alex["total"] == pytest.approx(3200, abs=1)  # 60/40, like their pay
    assert sam["percent_of_income"] == alex["percent_of_income"] == 80.0
    assert {line["name"] for line in sam["lines"] if line["personal"]} == {"Gym - Sam", "Sam"}
    assert {line["name"] for line in alex["lines"] if line["personal"]} == {"Alex"}
    assert alex["per_pay"] == pytest.approx(3200 * 12 / 26, abs=1)  # Alex's part per fortnightly pay
    assert r["left_out"] == [{"id": "allow", "name": "Car Allowance", "income": 1000.0}]


def test_equally_and_by_whole_lines(client):
    eq = client.post("/api/v1/budget/split/preview", json={"sources": ["sam", "alex"], "method": "equal"}).json()
    assert by(eq, "sam")["total"] == pytest.approx(4000, abs=1) == by(eq, "alex")["total"]
    lines = client.post("/api/v1/budget/split/preview", json={"sources": ["sam", "alex"], "method": "lines"}).json()
    every = [line for s in lines["sources"] for line in s["lines"]]
    assert all(line["whole"] for line in every) and len(every) == 7  # each line paid by one
    assert abs(by(lines, "sam")["total"] - 4800) <= 1700  # as near 60/40 as whole lines allow


def test_a_line_can_be_given_to_someone_or_shared(client):
    r = client.post("/api/v1/budget/split/preview", json={"sources": [], "method": "income", "personal": {"ss": "shared", "rent": "alex"}}).json()
    assert "ss" not in r["personal"] and r["personal"]["rent"] == "alex"
    assert next(line for line in by(r, "alex")["lines"] if line["id"] == "rent")["personal"]
    assert len(r["sources"]) == 3 and r["left_out"] == []  # empty: every income


def test_short_when_the_chosen_incomes_dont_cover_it(client):
    r = client.post("/api/v1/budget/split/preview", json={"sources": ["alex"]}).json()
    assert r["short"] == pytest.approx(4000, abs=1) and by(r, "alex")["left"] == pytest.approx(-4000, abs=1)
    assert client.post("/api/v1/budget/split/preview", json={"sources": ["nope"]}).status_code == 422


def test_a_kept_split_notices_the_budget_changing_and_redoes_on_the_same_choices(client):
    kept = client.put("/api/v1/budget/split", json={"sources": ["sam", "alex"], "method": "income"}).json()
    assert kept["stale"] is False and kept["saved"]["made_at"] and kept["settings"]["sources"] == ["sam", "alex"]
    changed = {**BUDGET, "sections": {**BUDGET["sections"], "expenses": [{**BUDGET["sections"]["expenses"][0], "amount": 3400}, *BUDGET["sections"]["expenses"][1:]]}}
    client.put("/api/v1/budget", json=changed)
    got = client.get("/api/v1/budget/split").json()
    assert got["stale"] is True and got["changes"] == ["Rent up from $3,000 to $3,400 a month"]
    assert got["now"]["total"] == 8400 and got["saved"]["result"]["total"] == 8000
    again = client.put("/api/v1/budget/split", json=got["settings"]).json()
    assert again["stale"] is False and again["now"]["total"] == 8400


def test_saving_the_budget_keeps_the_split(client, tmp_path):
    client.put("/api/v1/budget/split", json={"sources": [], "method": "equal"})
    client.put("/api/v1/budget", json=BUDGET)
    assert client.get("/api/v1/budget/split").json()["settings"]["method"] == "equal"


def test_owners_come_from_the_income_names():
    assert split.owner({"name": "Sam's Pay"}) == "sam" and split.owner({"name": "Alex’s pay"}) == "alex"
    assert split.owner({"name": "Car Allowance"}) == "" and split.owner({"name": "Sam pay"}) == "sam"


# -- 11.13: blocks ---------------------------------------------------------------------------------------------------

def _budget_with_relocation(client):
    b = {**BUDGET, "sections": {**BUDGET["sections"], "savings": [*BUDGET["sections"]["savings"],
                                                                 {"id": "reloc", "name": "Relocation", "amount": 500, "every": "monthly"},
                                                                 {"id": "travel", "name": "Travel", "amount": 300, "every": "monthly"}]}}
    client.put("/api/v1/budget", json=b)


def test_blocks_are_whole_expenses_whole_spending_and_each_savings_type_with_relocation_shared(client):
    _budget_with_relocation(client)
    r = client.post("/api/v1/budget/split/preview", json={"sources": ["sam", "alex"]}).json()  # blocks is the default
    assert r["method"] == "blocks"
    blocks = {b["name"]: b for b in r["blocks"]}
    assert list(blocks) == ["Expenses", "Spending", "House", "Relocation", "Travel"]
    assert blocks["Expenses"]["monthly"] == 3300 and blocks["Spending"]["monthly"] == 2700
    assert blocks["Relocation"]["rule"] == "shared" and [p["share"] for p in blocks["Relocation"]["paid_by"]] == [60.0, 40.0]
    for name in ("Expenses", "House", "Travel"):
        assert len(blocks[name]["paid_by"]) == 1  # whole, to one income
    sam, alex = by(r, "sam"), by(r, "alex")
    # 12.54: exactly 60/40 of 8800, with part of one line of Alex's own making up the difference
    assert sam["total"] == pytest.approx(5280, abs=0.02) and alex["total"] == pytest.approx(3520, abs=0.02)
    assert sam["percent_of_income"] == alex["percent_of_income"]
    assert [x["name"] for x in r["split_lines"]] == ["Alex"]
    assert {b["name"] for b in sam["blocks"]} | {b["name"] for b in alex["blocks"]} >= {"Expenses", "Spending", "House", "Travel", "Relocation"}
    assert next(b for b in sam["blocks"] if b["name"] == "Relocation")["shared"]


def test_a_block_can_be_given_to_an_income_or_shared(client):
    _budget_with_relocation(client)
    r = client.post("/api/v1/budget/split/preview", json={"sources": ["sam", "alex"], "blocks": {"expenses": "alex", "reloc": "auto", "house": "shared"}}).json()
    blocks = {b["name"]: b for b in r["blocks"]}
    assert blocks["Expenses"]["paid_by"] == [{"id": "alex", "name": "Alex's Pay", "monthly": 3300.0, "share": 100.0}]
    assert len(blocks["House"]["paid_by"]) == 2 and len(blocks["Relocation"]["paid_by"]) == 1
    kept = client.put("/api/v1/budget/split", json={"sources": ["sam", "alex"], "method": "blocks", "blocks": {"expenses": "alex"}}).json()
    assert kept["settings"]["blocks"] == {"expenses": "alex"} and kept["now"]["rules"]["expenses"] == "alex"


def test_the_assignment_is_the_closest_one_not_just_biggest_first():
    from app.budget import split

    # targets 50 / 50; biggest-first gives 6+2 against 5+... ; the best is {6, 4} / {5, 3+2}
    got = split._assign([6, 5, 4, 3, 2], {"a": 10, "b": 10})
    load = {"a": 0, "b": 0}
    for size, who in zip([6, 5, 4, 3, 2], got):
        load[who] += size
    assert sorted(load.values()) == [10, 10]


# -- 12.54: exact, and the 4-week month --------------------------------------------------------------------------------

def _doc(income, expenses=(), savings=(), spending=()):
    def line(n, amount, every="monthly", **more):
        return {"id": n.lower(), "name": n, "amount": amount, "every": every, **more}
    return {"income": [line(*i[:3], **(i[3] if len(i) > 3 else {})) for i in income],
            "sections": {"expenses": [line(*x) for x in expenses], "savings": [line(*x) for x in savings], "spending": [line(*x) for x in spending]}}


def test_expenses_and_savings_from_one_pay_spending_from_the_other_and_one_personal_line_split():
    doc = _doc([("Sam's Pay", 2500, "fortnightly", {"four_weeks": True}), ("Alex's Pay", 2000, "fortnightly", {"four_weeks": True})],
               [("Rent", 2600), ("Power", 400)], [("House", 1500)], [("Joint", 3500), ("Sam", 500), ("Alex", 500)])
    r = split.compute(doc)
    sam, alex = r["sources"]
    assert (sam["income"], alex["income"], r["income"], r["total"]) == (5000, 4000, 9000, 9000)   # exactly 2 pays a month
    assert sam["left"] == alex["left"] == 0 and sam["percent_of_income"] == alex["percent_of_income"] == 100.0
    assert (sam["per_pay"], alex["per_pay"]) == (2500, 2000)  # each pay is used up to the cent
    assert {b["name"] for b in sam["blocks"] if not b["shared"]} == {"Expenses", "House"}
    assert [x["name"] for x in r["split_lines"]] == ["Sam"] or not r["split_lines"]
    part = next(b for b in sam["blocks"] if b["name"] == "Spending")
    assert part["shared"] and part["monthly"] == 500 and part["lines"][0]["name"] == "Sam"


def test_every_split_is_exact_whatever_the_budget():
    import random

    rnd = random.Random(12)
    for n in range(300):
        people = rnd.randint(2, 4)
        doc = _doc([(f"P{i}", rnd.randint(900, 6000) + rnd.random(), rnd.choice(["weekly", "fortnightly", "monthly"]), {"four_weeks": rnd.random() < .5}) for i in range(people)],
                   *[[(f"{s}{i}", round(rnd.uniform(5, 2500), 2), rnd.choice(["weekly", "monthly", "quarterly", "yearly"])) for i in range(rnd.randint(1, 6))] for s in ("E", "S", "D")])
        r = split.compute(doc)
        exact = {i["id"]: split.service.monthly(i) for i in doc["income"]}
        assert sum(s["total"] for s in r["sources"]) == pytest.approx(r["total"], abs=0.001), n
        for s in r["sources"]:
            assert s["total"] == pytest.approx(r["total"] * exact[s["id"]] / sum(exact.values()), abs=0.011), n
        assert len(r["split_lines"]) <= people - 1, n
        for line in r["lines"]:  # each line is paid in full, once
            assert sum(x["monthly"] for s in r["sources"] for x in s["lines"] if x["id"] == line["id"]) == pytest.approx(line["monthly"], abs=0.001)


def test_a_block_you_gave_to_someone_stays_whole_and_the_rest_evens_out():
    doc = _doc([("A", 5000, "monthly"), ("B", 5000, "monthly")], [("Rent", 3000)], [("House", 1000)], [("Fun", 1000), ("Food", 1000)])
    r = split.compute(doc, blocks={"expenses": "a", "house": "b"})
    assert [b["paid_by"][0]["id"] for b in r["blocks"] if b["key"] in ("expenses", "house")] == ["a", "b"]
    assert [s["total"] for s in r["sources"]] == [3000, 3000]
    r = split.compute(doc, blocks={"expenses": "a", "house": "a"})  # 4000 is already more than half: B pays all the rest
    assert [s["total"] for s in r["sources"]] == [4000, 2000] and r["split_lines"] == []


def test_a_kept_split_from_before_is_offered_again_once(client):
    from app.services import json_store

    client.put("/api/v1/budget/split", json={"sources": ["sam", "alex"], "method": "blocks"})
    saved = json_store.read(split._path(), None)
    saved.pop("engine")
    json_store.write(split._path(), saved)
    got = client.get("/api/v1/budget/split").json()
    assert got["stale"] and got["changes"] == ["Splits now come out exact, with a line or so shared"]
    assert client.put("/api/v1/budget/split", json=got["settings"]).json()["stale"] is False


def test_a_four_week_month_counts_two_fortnightly_pays(client):
    pay = {"id": "sam", "name": "Sam's Pay", "amount": 2500, "every": "fortnightly", "pay_day": "2026-12-17"}
    plain = client.put("/api/v1/budget", json={**BUDGET, "income": [pay]}).json()
    assert plain["totals"]["income"] == 5416.67 and "four_weeks" not in plain["income"][0]
    client.put("/api/v1/budget/split", json={"sources": [], "method": "blocks"})
    four = client.put("/api/v1/budget", json={**BUDGET, "income": [{**pay, "four_weeks": True}]}).json()
    assert four["totals"]["income"] == 5000 and four["income"][0]["four_weeks"] is True and four["pay_days"] == plain["pay_days"]
    got = client.get("/api/v1/budget/split").json()
    assert got["stale"] and got["changes"] == ["Sam's Pay down from $5,417 to $5,000 a month"]
    assert got["now"]["sources"][0]["per_pay"] == got["now"]["total"] / 2
    weekly = client.put("/api/v1/budget", json={**BUDGET, "income": [{**pay, "every": "weekly", "amount": 1000, "four_weeks": True}]}).json()
    assert weekly["totals"]["income"] == 4000
    # Only weekly and fortnightly income can: not monthly pay, and not a bill
    body = {**BUDGET, "income": [{**pay, "every": "monthly", "four_weeks": True}],
            "sections": {"expenses": [{"id": "r", "name": "Rent", "amount": 500, "every": "fortnightly", "four_weeks": True}]}}
    other = client.put("/api/v1/budget", json=body).json()
    assert "four_weeks" not in other["income"][0] and other["totals"]["expenses"] == 1083.33


# -- 12.56: Relocation between the salaries, or an ordinary savings line -------------------------------------------------

def test_relocation_is_split_between_the_two_salaries_only_and_everyone_still_pays_the_same_share(client):
    _budget_with_relocation(client)
    r = client.post("/api/v1/budget/split/preview", json={"sources": []}).json()  # the car allowance shares the budget too
    reloc = next(b for b in r["blocks"] if b["key"] == "reloc")
    assert [s["id"] for s in reloc["salaries"]] == ["sam", "alex"]
    assert {p["id"]: p["share"] for p in reloc["paid_by"]} == {"sam": 60.0, "alex": 40.0}
    assert len({s["percent_of_income"] for s in r["sources"]}) == 1 and len(r["sources"]) == 3
    assert all("salaries" not in b for b in r["blocks"] if b["key"] != "reloc")


def test_relocation_turned_off_is_an_ordinary_savings_line_and_stays_off(client):
    _budget_with_relocation(client)
    kept = client.put("/api/v1/budget/split", json={"sources": ["sam", "alex"], "method": "blocks", "blocks": {"reloc": "auto"}}).json()
    reloc = next(b for b in kept["now"]["blocks"] if b["key"] == "reloc")
    assert reloc["rule"] == "auto" and len(reloc["paid_by"]) == 1 and len(reloc["salaries"]) == 2
    assert client.get("/api/v1/budget/split").json()["settings"]["blocks"] == {"reloc": "auto"}


def test_salaries_are_each_persons_main_pay():
    def src(n, amount):
        return {"id": n, "name": n, "amount": amount, "every": "monthly"}
    assert split.salaries([src("Sam's Pay", 5000), src("Sam's Car Allowance", 900), src("Alex's Pay", 4000), src("Dividends", 9000)]) == ["Sam's Pay", "Alex's Pay"]
    assert split.salaries([src("Work", 5000), src("Alex's Pay", 4000)]) == ["Work", "Alex's Pay"]  # can't tell: all of them


def test_a_kept_split_is_only_offered_again_when_relocation_moves(client):
    from app.services import json_store

    _budget_with_relocation(client)
    for sources, moves in ((["sam", "alex"], False), ([], True)):
        client.put("/api/v1/budget/split", json={"sources": sources, "method": "blocks"})
        saved = json_store.read(split._path(), None)
        saved["engine"] = 2
        if moves:  # as it was: the car allowance paid part of it
            saved["result"]["sources"][0]["total"] -= 10
        json_store.write(split._path(), saved)
        got = client.get("/api/v1/budget/split").json()
        assert got["stale"] is moves
        assert got["changes"] == (["Relocation is now split between the salaries only"] if moves else [])
