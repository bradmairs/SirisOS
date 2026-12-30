"""12.107.0: the work register. Every entry here is made up."""

from __future__ import annotations

import io
import json
import re
import zipfile
from datetime import date, datetime

import httpx
import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook

from app.entrypoint import app
from app.hub import service as hub_service
from app.hub.service import reset_hub
from app.register import service, sheet
from tests.test_hub import AUTH, ENV

PNG = b"\x89PNG\r\n\x1a\n"
DECISIONS = ["#", "Date", " Project ", "Description", "Action", "Reviewed By (If needed)", "Reviewed Date", "Closed Out"]
D1 = ["=ROW()-1", datetime(2026, 3, 2), "Example Creek", "Use twin 450 culverts at the crossing", "Update the drawings ", "Sam Sample", datetime(2026, 3, 9), None]
D2 = ["=ROW()-1", datetime(2925, 3, 10), "Example Creek", "Keep the old headwall and patch it", None, None, None, datetime(2026, 4, 1)]
D3 = ["=ROW()-1", datetime(2026, 3, 20), "Sample Street", "Lay the main on the north side of the road", "Tell the surveyor", None, None, None]
ADVICE = ["#", "Date", "Sector", "Area", "Topic", "Role", "Advice", "Person", "Company", "Source", None, "Examples"]
LEARNINGS = ["#", "Date", "Area", "Topic", "Specific Topic", "Role", "Learning", "Person", "Company", "Evidence"]
CHECKS = ["#", "Date", "Project", "Client", "Project Stage", "Topic", "Reviewer", "Outcome"]


def workbook(decisions=(D1, D2, D3), pictures=((b"one", 2), (b"far", 60)), extra=None, loose=(), heads=DECISIONS) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Decisions"
    for r in [heads, *decisions, ["=ROW()-1"], ["=ROW()-1"]]:
        ws.append(list(r))
    ws = wb.create_sheet("Advice")
    for r in [ADVICE, [1, datetime(2026, 1, 5), None, "Design", "Checking", "Designer", "Check the levels before anything else", "Pat Example", None, None, None, 3],
              [2, "12/2/2026", "Water", "Design", "Scope", "Lead", "Write down what's out of scope", "Pat Example", "Example Co", "Course", "a stray note", None]]:
        ws.append(r)
    ws = wb.create_sheet("Learnings")
    for r in [LEARNINGS, [1, datetime(2026, 2, 1), "Survey", "Datum", "Heights", "Designer", "Ask which datum it's in\nbefore starting", None, None, None],
              [2, datetime(2026, 2, 3), "Survey", "Pits", None, None, None, None, None, None], [None, None, None, None, None, None, "Figure: the pit that was missed"]]:
        ws.append(r)
    ws = wb.create_sheet("Review and Checks")
    for r in [CHECKS, [1, datetime(2026, 4, 4), "Example Creek", "Example Water", "Concept", "Levels", "Sam Sample", "Raise the pit lid"]]:
        ws.append(r)
    if extra:
        ws = wb.create_sheet(extra[0])
        for r in extra[1]:
            ws.append(r)
    out = io.BytesIO()
    wb.save(out)
    # Excel keeps each formula's last answer; openpyxl doesn't write one, so put them in. And the pictures, as Excel does.
    done = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(out.getvalue())) as z, zipfile.ZipFile(done, "w") as to:
        for n in z.namelist():
            raw = z.read(n)
            if n == "xl/worksheets/sheet1.xml":
                raw = re.sub(rb'r="A(\d+)"(>.*?)(?:<v ?/>|<v></v>)', lambda m: b'r="A' + m[1] + b'"' + m[2] + b"<v>" + str(int(m[1]) - 1).encode() + b"</v>", raw)
            to.writestr(n, raw)
        ns = 'xmlns:xdr="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
        rel = '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{}</Relationships>'
        to.writestr("xl/worksheets/_rels/sheet1.xml.rels", rel.format('<Relationship Id="rId1" Type="drawing" Target="../drawings/drawing1.xml"/>'))
        to.writestr("xl/drawings/drawing1.xml", f"<xdr:wsDr {ns}>" + "".join(
            f'<xdr:oneCellAnchor><xdr:from><xdr:col>9</xdr:col><xdr:row>{row - 1}</xdr:row></xdr:from><xdr:pic><xdr:blipFill><a:blip r:embed="rId{i}"/></xdr:blipFill></xdr:pic></xdr:oneCellAnchor>'
            for i, (_, row) in enumerate(pictures, 1)) + "</xdr:wsDr>")
        to.writestr("xl/drawings/_rels/drawing1.xml.rels", rel.format("".join(f'<Relationship Id="rId{i}" Type="image" Target="../media/image{i}.png"/>' for i, _ in enumerate(pictures, 1))))
        for i, (data, _) in enumerate(pictures, 1):
            to.writestr(f"xl/media/image{i}.png", PNG + data)
        for i, (name, data) in enumerate(loose):
            to.writestr(f"xl/media/{name}", data)
    return done.getvalue()


@pytest.fixture
def ai(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_REGISTER_PATH", str(tmp_path / "register.json"))
    state = {"drafts": [], "told": [], "captured": [], "up": True}

    def answer(r: httpx.Request) -> httpx.Response:
        path = r.url.path
        if not state["up"]:
            return httpx.Response(503)
        if path == service.DRAFTS:
            return httpx.Response(200, json={"on": True, "guest_mode": state.get("guest", False), "drafts": state["drafts"]})
        if path.startswith(service.DRAFTS):
            state["told"].append((path.rsplit("/", 1)[1], json.loads(r.content)))
            state["drafts"] = [d for d in state["drafts"] if d["id"] != state["told"][-1][0]]
            return httpx.Response(200, json={})
        if path == "/siris/brain/capture":
            state["captured"].append(json.loads(r.content))
            return httpx.Response(200, json={"saved": True, "title": state["captured"][-1]["title"]})
        if path == "/siris/brain/search":
            return httpx.Response(200, json=[{"title": "Datum Notes", "path": "Work/Datum Notes.md", "snippet": "Heights"}, {"title": "Recipes", "path": "Notes/Recipes.md"}])
        return httpx.Response(404)

    monkeypatch.setattr(hub_service, "transport", httpx.MockTransport(answer))
    reset_hub(ENV)
    return state


@pytest.fixture
def client(ai):
    return TestClient(app, headers=AUTH)


def bring(client, raw: bytes, look: bool = False) -> dict:
    r = client.post(f"/api/v1/register/import{'?look=true' if look else ''}", files={"file": ("r.xlsx", raw)})
    assert r.status_code == 200, r.text
    return r.json()


def page(client) -> dict:
    return client.get("/api/v1/register").json()


def by(client, said: str) -> dict:
    return next(e for e in page(client)["entries"] if any(said in v for v in e["fields"].values()))


def test_every_sheet_comes_in_as_it_is_and_looking_first_changes_nothing(client):
    raw = workbook()
    seen = bring(client, raw, look=True)["report"]
    assert page(client)["entries"] == [] and page(client)["tray"] == {"pictures": [], "rows": []}
    got = bring(client, raw)
    assert got["report"] == seen
    assert [(s["title"], s["kind"], s["new"], s["empty"]) for s in seen["sheets"]] == [
        ("Decisions", "decision", 3, 2), ("Advice", "advice", 2, 0), ("Learnings", "learning", 2, 0), ("Review and Checks", "review", 1, 0)]
    assert seen["pictures"] == 2 and seen["rows"] == 1 and seen["warnings"] == []
    one = by(client, "twin 450")
    assert one["number"] == "1" and one["fields"] == {"date": "2026-03-02", "project": "Example Creek", "description": "Use twin 450 culverts at the crossing",
                                                      "action": "Update the drawings", "reviewed_by": "Sam Sample", "reviewed_date": "2026-03-09"}
    assert by(client, "old headwall")["fields"]["date"] == "2925-03-10" and by(client, "old headwall")["odd_date"] == "The year is 2925."
    assert by(client, "out of scope")["fields"]["date"] == "2026-02-12"                # typed as text, day first
    assert "a stray note" in by(client, "out of scope")["fields"].values() and seen["sheets"][1]["headings"] == ["Column K"]
    assert by(client, "which datum")["fields"]["learning"] == "Ask which datum it's in\nbefore starting"
    assert by(client, "Pits")["fields"] == {"date": "2026-02-03", "area": "Survey", "topic": "Pits"}   # no learning written: still an entry
    row, = page(client)["tray"]["rows"]
    assert row["text"] == "Figure: the pit that was missed" and row["sheet"] == "Learnings"


def test_a_newer_copy_adds_whats_new_and_never_undoes_what_you_did(client):
    bring(client, workbook())
    client.patch(f"/api/v1/register/entries/{by(client, 'old headwall')['id']}", json={"fields": {"date": "2026-03-10"}})
    client.delete(f"/api/v1/register/entries/{by(client, 'north side')['id']}")
    client.post("/api/v1/register/entries", json={"kind": "decision", "fields": {"date": "2026-05-01", "description": "Typed in here, not in the file"}})
    changed = [*D2[:4], "Book the crew", *D2[5:]]
    first = [*D1[:3], "Use twin 525 culverts at the crossing", *D1[4:]]
    new = ["=ROW()-1", datetime(2026, 6, 1), "Sample Street", "Move the valve out of the driveway", None, None, None, None]
    line = bring(client, workbook(decisions=(new, first, changed, D3)))["report"]["sheets"][0]   # and a row put in above, so every # moved
    assert (line["new"], line["changed"], line["deleted"], line["kept_yours"]) == (1, 2, 1, 0)
    said = [e for e in page(client)["entries"] if e["kind"] == "decision"]
    assert len(said) == 4
    assert by(client, "old headwall")["fields"] == {"date": "2026-03-10", "project": "Example Creek", "description": "Keep the old headwall and patch it",
                                                    "action": "Book the crew", "closed_out": "2026-04-01"}
    assert by(client, "twin 525")["number"] == "2" and by(client, "Typed in here")
    client.patch(f"/api/v1/register/entries/{by(client, 'twin 525')['id']}", json={"fields": {"action": "Mine"}})
    line = bring(client, workbook(decisions=(new, [*first[:4], "Theirs", *first[5:]], changed, D3)))["report"]["sheets"][0]
    assert line["kept_yours"] == 1 and by(client, "twin 525")["fields"]["action"] == "Mine"
    again = bring(client, workbook(decisions=(new, [*first[:4], "Theirs", *first[5:]], changed, D3)))["report"]
    assert all(s["new"] == s["changed"] == s["kept_yours"] == 0 for s in again["sheets"]) and again["pictures"] == again["rows"] == 0


def test_two_entries_that_read_alike_stay_two(client):
    a = ["=ROW()-1", datetime(2026, 3, 2), "Example Creek", "Approve the pipe change at chainage 100", None, None, None, None]
    b = ["=ROW()-1", datetime(2026, 3, 2), "Example Creek", "Approve the pipe change at chainage 200", None, None, None, None]
    bring(client, workbook(decisions=(a,)))
    assert bring(client, workbook(decisions=(a, b)))["report"]["sheets"][0]["new"] == 1
    assert bring(client, workbook(decisions=(a, a, b)))["report"]["sheets"][0]["new"] == 1    # written twice in the file: two entries


def test_one_like_a_deleted_or_typed_one_but_for_a_number_still_comes_in(client, ai):
    def pipe(n: int) -> list:
        return ["=ROW()-1", datetime(2026, 3, 2), "Example Creek", f"Approve the pipe change at chainage {n}", None, None, None, None]

    bring(client, workbook(decisions=(pipe(100),)))
    client.delete(f"/api/v1/register/entries/{by(client, 'chainage 100')['id']}")
    client.post("/api/v1/register/entries", json={"kind": "decision", "fields": {"date": "2026-03-02", "description": "Approve the pipe change at chainage 300"}})
    line = bring(client, workbook(decisions=(pipe(100), pipe(200), pipe(300))))["report"]["sheets"][0]
    assert (line["deleted"], line["new"], line["same"]) == (1, 1, 1)
    ai["drafts"] = [draft("reg_1", description="Approve the pipe change at chainage 400")]
    assert len(client.get("/api/v1/register/drafts").json()["drafts"]) == 1


def test_a_heading_or_sheet_it_doesnt_know_keeps_its_name(client):
    heads = [*DECISIONS, "Cost impact"]
    raw = workbook(decisions=([*D1, "About $4,000"],), heads=heads, extra=("Questions", [["#", "Date", "Question", "Asked of"], [1, datetime(2026, 5, 5), "Who owns the easement?", "Pat Example"]]))
    got = bring(client, raw)
    assert got["report"]["sheets"][0]["headings"] == ["Cost impact"]
    kinds = {k["id"]: k for k in got["page"]["kinds"]}
    assert kinds["decision"]["fields"][-1] == {"key": "x_cost_impact", "label": "Cost impact", "type": "text"}
    assert by(client, "twin 450")["fields"]["x_cost_impact"] == "About $4,000"
    q = by(client, "easement")
    assert kinds[q["kind"]]["label"] == "Questions" and kinds[q["kind"]]["main"] == "x_question"
    assert client.post("/api/v1/register/entries", json={"kind": q["kind"], "fields": {"x_question": "And who pays?"}}).status_code == 200
    assert bring(client, raw)["report"]["sheets"][-1]["same"] == 1


def test_pictures_wait_to_be_put_on_an_entry(client):
    bring(client, workbook(loose=(("cell.png", PNG + b"cell"), ("plan.emf", b"emf"))))
    tray = page(client)["tray"]["pictures"]
    one = by(client, "twin 450")
    assert [(p["row"], p["near"], p["shown"]) for p in tray] == [(2, one["id"], True), (60, None, True), (None, None, True), (None, None, False)]
    assert one["pictures"] == []                                                   # suggested, never assumed
    far = tray[1]["id"]
    client.put(f"/api/v1/register/pictures/{far}", json={"entry": one["id"]})
    assert [p["id"] for p in by(client, "twin 450")["pictures"]] == [far] and len(page(client)["tray"]["pictures"]) == 3
    other = by(client, "north side")["id"]
    client.put(f"/api/v1/register/pictures/{far}", json={"entry": other})          # moved
    assert by(client, "twin 450")["pictures"] == [] and by(client, "north side")["pictures"][0]["id"] == far
    r = client.get(f"/api/v1/register/pictures/{far}")
    assert r.content == PNG + b"far" and r.headers["content-type"] == "image/png"
    assert "attachment" in client.get(f"/api/v1/register/pictures/{tray[3]['id']}").headers["content-disposition"]
    client.delete(f"/api/v1/register/entries/{other}")
    assert far in [p["id"] for p in page(client)["tray"]["pictures"]]              # its entry went: it didn't
    client.delete(f"/api/v1/register/pictures/{far}")
    assert client.get(f"/api/v1/register/pictures/{far}").status_code == 404
    assert bring(client, workbook())["report"]["pictures"] == 0                    # and isn't brought back
    r = client.post(f"/api/v1/register/entries/{one['id']}/pictures", files={"file": ("a.jpg", b"\xff\xd8\xff" + b"x")})
    assert r.status_code == 200 and len(by(client, "twin 450")["pictures"]) == 1
    assert client.post(f"/api/v1/register/entries/{one['id']}/pictures", files={"file": ("a.svg", b"<svg/>")}).status_code == 422
    assert client.put(f"/api/v1/register/pictures/{'0' * 12}", json={"entry": None}).status_code == 404


def test_a_row_that_wasnt_an_entry_can_be_one(client):
    bring(client, workbook())
    row = page(client)["tray"]["rows"][0]["id"]
    assert client.post(f"/api/v1/register/rows/{row}", json={"kind": "learning"}).json()["tray"]["rows"] == []
    assert by(client, "pit that was missed")["kind"] == "learning"
    assert bring(client, workbook())["report"]["rows"] == 0


def test_a_date_out_of_step_is_pointed_out_until_you_say(client):
    rows = [["=ROW()-1", datetime(2026, m, 1), "P", f"Decision number {m} about something", None, None, None, None] for m in range(1, 8)]
    rows[3][1] = datetime(2025, 4, 1)
    bring(client, workbook(decisions=rows))
    odd = [e for e in page(client)["entries"] if e["odd_date"]]
    assert [e["fields"]["date"] for e in odd] == ["2025-04-01"] and "2026" in odd[0]["odd_date"]
    client.patch(f"/api/v1/register/entries/{odd[0]['id']}", json={"date_ok": True})
    assert not [e for e in page(client)["entries"] if e["odd_date"]]


def test_new_learnings_are_notes_and_the_rest_are_entries(client, ai):
    r = client.post("/api/v1/register/entries", json={"kind": "learning", "fields": {"date": "2026-12-30", "topic": "Datum", "learning": "Ask which datum it's in before starting"}})
    assert "note" in r.json() and r.json()["page"]["entries"] == []
    sent, = ai["captured"]
    assert sent["title"] == "Datum – Ask which datum it's in before starting" or "datum" in sent["title"].lower()
    assert sent["tags"] == ["work", "learning"] and "**Lesson:** Ask which datum" in sent["text"] and "- Topic: Datum" in sent["text"]
    ai["up"] = False
    r = client.post("/api/v1/register/entries", json={"kind": "learning", "fields": {"learning": "Check it twice"}})
    assert r.status_code == 502 and "isn't saved" in r.json()["detail"]
    r = client.post("/api/v1/register/entries", json={"kind": "review", "fields": {"outcome": "Raise the lid", "made_up": "x"}})
    assert r.json()["page"]["entries"][0]["fields"] == {"outcome": "Raise the lid"}
    r = client.post("/api/v1/register/entries", json={"kind": "advice", "fields": {"advice": "Check it twice", "project": "Example Creek"}})
    assert "note" not in r.json() and by(client, "Check it twice")["fields"]["project"] == "Example Creek"
    assert client.post("/api/v1/register/entries", json={"kind": "decision", "fields": {"project": "P"}}).status_code == 422
    assert client.post("/api/v1/register/entries", json={"kind": "nope", "fields": {}}).status_code == 422


def draft(id_: str, kind: str = "decision", source: dict | None = None, **fields) -> dict:
    return {"id": id_, "kind": kind, "status": "waiting", "fields": fields, "missing": ["date", "something new"], "optional": [], "quote": "We're going with it.",
            "source": source or {"type": "chat", "label": "A chat with SirisAI", "date": "2026-12-30", "ref": "chat-1"}}


NOTE = {"type": "note", "label": "Your note Example Creek", "date": "2026-05-02", "ref": "Work/Projects/Example Creek.md"}


def asked(client) -> list[dict]:
    return client.get("/api/v1/register/drafts").json()["drafts"]


def test_what_sirisai_finds_goes_in_at_once_and_asks_for_the_rest(client, ai):
    ai["drafts"] = [draft("reg_1", source=NOTE, description="Move the valve", project="Example Creek", unknown="x"), draft("reg_2", "advice", source=NOTE, advice="Check the outlet first"),
                    draft("reg_3", "review", topic="Levels", project_stage="Concept"), draft("reg_4", "learning", learning="Check the lids"), draft("reg_5", "poem", poem="x")]
    got = {d["kind"]: d for d in asked(client)}
    assert set(got) == {"decision", "advice", "review"} and len(asked(client)) == 3 and ai["told"] == []
    one = got["decision"]
    assert one["fields"] == {"description": "Move the valve", "project": "Example Creek"} and one["missing"] == ["date"]
    assert one["note"] == "Example Creek" and one["where"] == "Your note Example Creek" and got["review"]["note"] is None
    e = by(client, "Move the valve")
    assert got["advice"]["missing"] == ["date", "project"] and service._note_of({"type": "decision_log", "ref": ""}) == "Decision Log"
    assert (e["id"], e["from"], e["waiting"], e["note"]) == (one["id"], "Siris", True, "Example Creek") and by(client, "Levels")["from"] == "SirisAI"
    ai["drafts"][0]["fields"].update(date="2026-05-02", project="Something else")        # it's found the day since; what's here stays
    assert next(d for d in asked(client) if d["kind"] == "decision")["fields"] == {"description": "Move the valve", "project": "Example Creek", "date": "2026-05-02"}
    client.patch(f"/api/v1/register/entries/{e['id']}", json={"fields": {"action": "Tell the crew"}, "done": True})
    client.patch(f"/api/v1/register/entries/{got['review']['id']}", json={"done": True})
    client.delete(f"/api/v1/register/entries/{got['advice']['id']}")
    assert [(d, b["outcome"]) for d, b in ai["told"]] == [("reg_1", "completed"), ("reg_3", "completed"), ("reg_2", "declined")]
    assert ai["told"][0][1]["entry_id"] == e["id"] and ai["told"][0][1]["fields"]["action"] == "Tell the crew"
    assert ai["told"][1][1]["fields"] == {"topic": "Levels", "project_stage": "Concept"}      # by SirisAI's name for it
    client.patch(f"/api/v1/register/entries/{e['id']}", json={"fields": {"action": "Tell the crew and Pat"}})
    client.delete(f"/api/v1/register/entries/{e['id']}")
    assert [b["outcome"] for _, b in ai["told"][3:]] == ["changed", "declined"] and asked(client) == []


def test_sirisai_being_away_loses_nothing_and_guests_see_nothing(client, ai):
    ai["drafts"] = [draft("reg_1", description="Move the valve"), draft("reg_2", description="Paint the lids")]
    one = next(d for d in asked(client) if "valve" in d["fields"]["description"])
    ai["up"] = False
    client.delete(f"/api/v1/register/entries/{one['id']}")
    assert [d["fields"]["description"] for d in asked(client)] == ["Paint the lids"]      # still asked while it's away
    ai["up"] = True
    assert len(asked(client)) == 1 and ai["told"] == [("reg_1", {"outcome": "declined", "entry_id": None, "fields": {}})] and service.load()["answers"] == []
    ai["guest"] = True
    assert asked(client) == []


def test_found_and_imported_is_there_once_whichever_came_first(client, ai):
    bring(client, workbook())
    gone = by(client, "north side")["id"]
    client.delete(f"/api/v1/register/entries/{gone}")
    ai["drafts"] = [draft("reg_1", description="Use twin 450 culverts at the crossing."), draft("reg_2", description="Lay the main on the north side of the road")]
    assert asked(client) == []
    assert [(d, b["outcome"], b["entry_id"]) for d, b in ai["told"]] == [("reg_1", "completed", by(client, "twin 450")["id"]), ("reg_2", "declined", None)]


def test_importing_after_it_was_found_fills_it_in(client, ai):
    ai["drafts"] = [draft("reg_1", source=NOTE, description="Use twin 450 culverts at the crossing", date="2026-05-02"), draft("reg_2", "advice", source=NOTE, advice="Write down what's out of scope")]
    assert len(asked(client)) == 2
    sheets = bring(client, workbook())["report"]["sheets"]
    assert (sheets[0]["new"], sheets[0]["same"], sheets[1]["new"], sheets[1]["same"]) == (2, 1, 1, 1)
    e = by(client, "twin 450")
    assert e["fields"]["date"] == "2026-03-02" and e["fields"]["reviewed_by"] == "Sam Sample" and not e["waiting"] and e["note"] == "Example Creek"
    assert asked(client) == [] and {d for d, _ in ai["told"]} == {"reg_1", "reg_2"}


def test_a_review_of_the_same_topic_is_the_same_one_only_on_its_job_and_day(client, ai):
    bring(client, workbook())
    ai["drafts"] = [draft("reg_1", "review", topic="Levels", project="Example Creek", date="2026-04-04"), draft("reg_2", "review", topic="Levels", project="Example Creek", date="2026-05-04"), draft("reg_3", "review", topic="Levels")]
    assert sorted(d["fields"].get("date", "") for d in asked(client)) == ["", "2026-05-04"]


def test_home_doesnt_ask_on_days_off(client, monkeypatch):
    from app.register import api
    monkeypatch.setattr(api.schedule, "day_off", lambda day: day == date(2026, 12, 30))
    monkeypatch.setattr(api, "_today", lambda: date(2026, 12, 30))
    assert client.get("/api/v1/register/drafts").json()["ask"] is False
    monkeypatch.setattr(api, "_today", lambda: date(2027, 1, 6))
    assert client.get("/api/v1/register/drafts").json()["ask"] is True


def test_search_finds_entries_and_the_page_shows_notes(client):
    bring(client, workbook())
    groups = client.get("/api/v1/search", params={"q": "headwall"}).json()["groups"]
    hits = next(g["hits"] for g in groups if g["id"] == "register")
    assert hits[0]["url"] == f"/register?entry={by(client, 'old headwall')['id']}"
    assert client.get("/api/v1/register/notes", params={"q": "datum"}).json() == {
        "notes": [{"title": "Datum Notes", "snippet": "Heights", "work": True}, {"title": "Recipes", "snippet": "", "work": False}], "reached": True}


@pytest.mark.parametrize("raw", [b"", b"not a workbook", b"PK\x03\x04broken"])
def test_a_file_that_isnt_one_says_so(client, raw):
    r = client.post("/api/v1/register/import", files={"file": ("x.xlsx", raw)})
    assert r.status_code == 422 and "workbook" in r.json()["detail"]


def test_an_empty_workbook_and_unsaved_formulas_are_said(client):
    wb = Workbook()
    out = io.BytesIO()
    wb.save(out)
    assert client.post("/api/v1/register/import", files={"file": ("x.xlsx", out.getvalue())}).status_code == 422
    row = ["=ROW()-1", datetime(2026, 3, 2), "Example Creek", "Something decided", '="Un" & "saved"', None, None, None]
    assert "no saved answer" in sheet.read(workbook(decisions=(row,))).warnings[0]
