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
