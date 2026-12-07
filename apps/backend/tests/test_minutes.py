"""12.17: meeting minutes from a transcript, as a Word document, and the learning sent to SirisAI."""

import io
import time
import zipfile

import pytest
from fastapi.testclient import TestClient

from app.engineering import minutes, minutes_api, minutes_docx
from app.entrypoint import app
from tests.test_hub import AUTH

VTT = """WEBVTT

1
00:00:02.000 --> 00:00:09.000
<v Alex Chen>Morning all. This is the design review for the sewer pump station.</v>

2
00:00:09.500 --> 00:00:20.000
<v Alex Chen>First item is the wet well.</v>

3
00:00:21.000 --> 00:00:48.000
<v Sam Patel>The wet well is sized for 420 equivalent tenements, ten starts an hour at most.</v>
"""


@pytest.fixture(autouse=True)
def folder(tmp_path, monkeypatch):
    monkeypatch.setenv("SIRISOS_MINUTES_PATH", str(tmp_path / "minutes"))


def _docx(paragraphs: list[str]) -> bytes:
    body = "".join(f'<w:p><w:r><w:t xml:space="preserve">{p}</w:t></w:r></w:p>' for p in paragraphs)
    xml = f'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>{body}</w:body></w:document>'
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("word/document.xml", xml)
    return out.getvalue()


def test_teams_transcripts_in_each_form_become_speaker_lines() -> None:
    lines = minutes.read_transcript("meeting.vtt", VTT.encode())
    assert lines[0] == ("Alex Chen", "Morning all. This is the design review for the sewer pump station. First item is the wet well.")  # one turn
    assert minutes.speakers(lines) == ["Alex Chen", "Sam Patel"]
    word = minutes.read_transcript("t.docx", _docx(["Alex Chen   0:03", "Morning all.", "Sam Patel   0:21", "The wet well is sized.", "It's fine."]))
    assert word == [("Alex Chen", "Morning all."), ("Sam Patel", "The wet well is sized. It's fine.")]
    pasted = minutes.read_transcript("pasted.txt", b"Alex Chen: Morning.\nSam Patel: Hello there.\nmore from Sam")
    assert pasted == [("Alex Chen", "Morning."), ("Sam Patel", "Hello there."), ("", "more from Sam")]
    assert len(minutes.chunks("\n".join(["x" * 100] * 300), size=1000)) == 34   # nine 100-character turns a section


def test_the_models_answer_is_made_tidy() -> None:
    m = minutes.tidy({"summary": "S", "items": [{"heading": "Pump", "points": ["a", "", "b"], "decisions": "not a list"}, {"heading": ""}],
                      "actions": [{"action": "Check C-210", "owner": "", "due": "N/A"}, {"owner": "x"}]})
    assert m["items"] == [{"heading": "Pump", "points": ["a", "b"], "decisions": []}]
    assert m["actions"] == [{"action": "Check C-210", "owner": "TBC", "due": "", "status": "Open"}]


def test_a_transcript_becomes_minutes_a_word_document_and_learning(monkeypatch) -> None:
    async def fake_minutes(text, meta, progress=lambda d, t: None):
        assert "Sam Patel: The wet well" in text
        progress(1, 1)
        return minutes.tidy({"summary": "The wet well was reviewed.", "items": [{"heading": "Wet well", "points": ["Sized for 420 ET."], "decisions": ["Keep it."]}],
                             "actions": [{"action": "Add the clause reference", "owner": "Sam Patel", "due": "Friday"}], "next_meeting": "18 Dec"})

    sent = {}

    def fake_learn(mid):
        sent["mid"] = mid
        d = minutes.load(mid)
        d["learning"] = {"status": "done", "filed": [{"topic": "Wet wells", "learning": "Ten starts an hour.", "note": "Pump Stations", "action": "updated", "path": ""}], "error": None}
        minutes.save(d)

    monkeypatch.setattr(minutes, "make_minutes", fake_minutes)
    monkeypatch.setattr(minutes, "learn_now", fake_learn)
    c = TestClient(app)
    made = c.post("/api/v1/engineering/minutes", headers=AUTH, files={"file": ("meeting.vtt", VTT.encode(), "text/vtt")},
                  data={"title": "Pump station review", "project": "Riverside", "date": "2026-12-04"}).json()
    assert made["meta"]["attendees"] == ["Alex Chen", "Sam Patel"] and made["meta"]["location"] == "Microsoft Teams" and "transcript" not in made
    for _ in range(50):
        got = c.get(f"/api/v1/engineering/minutes/{made['id']}", headers=AUTH).json()
        if got["status"] == "done" and got["learning"]:
            break
        time.sleep(0.05)
    assert got["minutes"]["actions"][0]["owner"] == "Sam Patel" and sent["mid"] == made["id"] and got["learning"]["filed"][0]["note"] == "Pump Stations"
    # corrected before download
    changed = c.patch(f"/api/v1/engineering/minutes/{made['id']}", headers=AUTH, json={"minutes": {**got["minutes"], "actions": [
        {"action": "Add the MRWA clause reference", "owner": "Sam Patel", "due": "5 Dec", "status": "Open"}]}}).json()
    assert changed["minutes"]["actions"][0]["due"] == "5 Dec"
    # the Word document, signed in or by its link (for the home-screen app)
    signed = c.get(f"/api/v1/engineering/minutes/{made['id']}/docx", headers=AUTH)
    assert signed.status_code == 200 and signed.content[:2] == b"PK"
    url = c.get(f"/api/v1/engineering/minutes/{made['id']}/link", headers=AUTH).json()["url"]
    anyone = TestClient(app)
    assert anyone.get(url).status_code == 200 and anyone.get(f"/api/v1/engineering/minutes/{made['id']}/docx").status_code == 401
    other = minutes.create({"title": "Other"}, [("A", "x" * 100)])["id"]
    assert anyone.get(url.replace(made["id"], other)).status_code == 401                      # a link opens its own minutes only
    xml = zipfile.ZipFile(io.BytesIO(signed.content)).read("word/document.xml").decode()
    for text in ("MEETING MINUTES", "Pump station review", "1  Summary", "2.1  Wet well", "Decision: ", "3  Actions", "Add the MRWA clause reference", "4  Next meeting", "18 Dec"):
        assert text in xml, text
    assert c.get("/api/v1/engineering/minutes", headers=AUTH).json()[0]["learned"] == 1
    assert c.delete(f"/api/v1/engineering/minutes/{made['id']}", headers=AUTH).json() == {"ok": True}


def test_nothing_to_minute_and_old_links(monkeypatch) -> None:
    c = TestClient(app)
    assert c.post("/api/v1/engineering/minutes", headers=AUTH, data={"title": "x"}).status_code == 422
    assert c.post("/api/v1/engineering/minutes", headers=AUTH, data={"transcript": "Alex: hi"}).status_code == 422
    old = minutes_api.make_link("m_0123456789", now=time.time() - 13 * 3600)
    assert not minutes_api.link_ok("m_0123456789", old)
    assert c.get("/api/v1/engineering/minutes/m_zz", headers=AUTH).status_code == 422
    assert minutes_docx.filename({"title": "Pump / review?", "date": "2026-12-04"}) == "2026-12-04 Pump  review minutes.docx"


def test_the_learning_goes_to_sirisai(monkeypatch) -> None:
    import httpx

    doc = minutes.create({"title": "Review", "date": "2026-12-04"}, [("Sam", "The wet well is sized for ten starts an hour, as the authority asks, with four hours of storage.")])
    doc.update(status="done", minutes=minutes.tidy({"summary": "S"}))
    minutes.save(doc)
    posted = {}

    class Conn:
        base_url = "http://sirisai.test"
        def headers(self): return {"X-API-Key": "k"}

    class Client:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def post(self, url, headers=None, json=None):
            posted.update(url=url, json=json)
            return httpx.Response(200, json={"filed": [{"topic": "Wet wells", "learning": "...", "note": "Pump Stations", "action": "created", "path": "p"}]})

    from app.hub import sirisai_api

    monkeypatch.setattr(sirisai_api, "connector", lambda hub: Conn())
    monkeypatch.setattr(minutes.httpx, "Client", Client)
    out = minutes.learn_now(doc["id"])
    assert out["status"] == "done" and posted["url"].endswith("/siris/hub/v1/meetings/learn") and "ten starts an hour" in posted["json"]["transcript"]
    assert "# Review" in posted["json"]["minutes"]
    monkeypatch.setattr(sirisai_api, "connector", lambda hub: None)
    assert minutes.learn_now(doc["id"])["status"] == "failed"


# -- 12.27: the 4 Dec workshop lost its attendees, numbers and a third of its actions ----------------------------------

def _teams_docx(turns: list[tuple[str, str, list[str]]]) -> bytes:
    """Teams' own layout: one paragraph a turn, "Name   0:03", then the words, split by line breaks (<w:br/>)."""
    body = "".join("<w:p><w:r><w:t xml:space=\"preserve\">" + f"{who}   {t}" + "</w:t><w:br/>" + "<w:br/>".join(
        f'<w:t xml:space="preserve">{x}</w:t>' for x in said) + "</w:r></w:p>" for who, t, said in turns)
    body = '<w:p><w:r><w:t>Melrose BoD Workshop-Meeting Transcript</w:t><w:br/><w:t>1h 12m 54s</w:t></w:r></w:p>' + body
    body += '<w:p><w:r><w:t>Silsby, Latham stopped transcription</w:t></w:r></w:p>'
    xml = f'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>{body}</w:body></w:document>'
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("word/document.xml", xml)
    return out.getvalue()


def test_teams_word_transcripts_keep_each_speaker() -> None:
    data = _teams_docx([("Silsby, Latham", "0:03", ["We will want a permanent generator.", "Any discussion?"]),
                        ("Brad Mairs", "1:16", ["Yes, this is a big one."]), ("", "3:27", ["Uh..."]),
                        ("Silsby, Latham", "17:24", ["I've taken that as an action."])])
    lines = minutes.read_transcript("t.docx", data)
    assert lines == [("", "Melrose BoD Workshop-Meeting Transcript"),
                     ("Latham Silsby", "We will want a permanent generator. Any discussion?"), ("Brad Mairs", "Yes, this is a big one."),
                     ("", "Uh..."), ("Latham Silsby", "I've taken that as an action.")]
    assert minutes.speakers(lines) == ["Latham Silsby", "Brad Mairs"]           # the attendees
    doc = minutes.create({"title": "BoD Workshop 2"}, lines)
    assert doc["meta"]["attendees"] == ["Latham Silsby", "Brad Mairs"]


def test_owners_are_attendees_full_names() -> None:
    people = ["Latham Silsby", "Brad Mairs", "Lachlan McGregor", "Steven Newham"]
    assert minutes.owner_name("Silsby, Latham", people) == "Latham Silsby"
    assert minutes.owner_name("Latham and Brad", people) == "Latham Silsby, Brad Mairs"
    assert minutes.owner_name("Steve", people) == "Steve"                       # not a first name anyone has: left as said
    assert minutes.owner_name("Newham", people) == "Steven Newham"
    assert minutes.owner_name("", people) == "TBC"


def test_every_point_and_action_the_sections_noted_is_kept() -> None:
    notes = [
        {"section": 1, "topics": [{"heading": "Generator", "points": ["Permanent standby generator with an ATS.", "Switchover takes 30 to 60 seconds."],
                                    "decisions": ["Permanent generator."]}],
         "actions": [{"action": "Look into WA Water Corp's backup standards", "owner": "Silsby, Latham", "due": ""},
                     {"action": "Do a hydraulic check of pressure during an outage", "owner": "Latham", "due": ""}]},
        {"section": 2, "topics": [{"heading": "Backup power", "points": ["Switchover takes 30 to 60 seconds.", "Lower Murray uses a DC bus battery backup on the VSDs."],
                                    "decisions": []},
                                   {"heading": "Pipeline", "points": ["PE100 PN16 assumed.", "Cover 600 mm, 750 mm in local streets, 1 m under the highway."], "decisions": []}],
         "actions": [{"action": "Look into WA Water Corp backup standards", "owner": "Latham", "due": ""},
                     {"action": "Send the hydrant isolator design guideline", "owner": "Norm", "due": ""}]},
    ]
    grouping = {"summary": "S", "items": [{"heading": "Backup generator", "topics": ["t1", "t2"]}], "next_meeting": ""}   # t3 left out by the model
    m = minutes.assemble(notes, grouping, ["Latham Silsby", "Brad Mairs", "Norm Kortum"])
    assert [i["heading"] for i in m["items"]] == ["Backup generator", "Pipeline"]
    assert m["items"][0]["points"] == ["Permanent standby generator with an ATS.", "Switchover takes 30 to 60 seconds.",
                                       "Lower Murray uses a DC bus battery backup on the VSDs."]      # the repeat once
    assert m["items"][1]["points"][1] == "Cover 600 mm, 750 mm in local streets, 1 m under the highway."
    assert [(a["action"], a["owner"]) for a in m["actions"]] == [
        ("Look into WA Water Corp's backup standards", "Latham Silsby"),
        ("Do a hydraulic check of pressure during an outage", "Latham Silsby"),
        ("Send the hydrant isolator design guideline", "Norm Kortum")]


def test_the_model_minutes_each_section_then_only_groups(monkeypatch) -> None:
    import asyncio

    asked = []

    async def fake_ask(system, prompt, client=None, schema=None):
        asked.append(system.split("\n")[0][:60])
        if schema is minutes.SECTION_SCHEMA:
            return {"topics": [{"heading": f"Topic {len(asked)}", "points": [f"Point {len(asked)}"], "decisions": []}],
                    "actions": [{"action": f"Do thing {len(asked)}", "owner": "Brad", "due": ""}]}
        return {"summary": "A workshop.", "items": [{"heading": "All", "topics": ["t1", "t2", "t3"]}], "next_meeting": ""}

    monkeypatch.setattr(minutes, "ask", fake_ask)
    text = "\n".join(f"Brad Mairs: {'word ' * 300}" for _ in range(9))   # about 13,500 characters: three sections
    m = asyncio.run(minutes.make_minutes(text, {"title": "T", "attendees": ["Brad Mairs"]}))
    assert len(asked) == 4 and m["items"][0]["points"] == ["Point 1", "Point 2", "Point 3"]
    assert [a["owner"] for a in m["actions"]] == ["Brad Mairs"] * 3
