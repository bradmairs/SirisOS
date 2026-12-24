"""Three notices: a screen getting slower, what's new after an update, and How rested answered from a notification."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from app import speed
from app.auth import require_user
from app.brief.service import zone
from app.entrypoint import app
from app.health import morning
from app.hub import service as hub_service
from app.hub.service import reset_hub
from app.push import actions, digest, notifier, smart, store
from app.updates import news
from tests.test_hub import ENV

DAY = datetime(2027, 1, 5, 7, 0, tzinfo=zone())


@pytest.fixture(autouse=True)
def own_files(monkeypatch, tmp_path):
    for env, name in (("SIRISOS_PUSH_SENT_PATH", "sent.json"), ("SIRISOS_PUSH_SMART_PATH", "smart.json"), ("SIRISOS_PUSH_ACTIONS_PATH", "used.json"),
                      ("SIRISOS_WHATS_NEW_PATH", "whats-new.json"), ("SIRISOS_SPEED_PATH", "speed.json")):
        monkeypatch.setenv(env, str(tmp_path / name))
    app.dependency_overrides[require_user] = lambda: "brad"
    yield
    app.dependency_overrides.pop(require_user, None)


# -- slower screens ---------------------------------------------------------------------------------------

def screens(monkeypatch, before: dict, now: dict) -> None:
    today = datetime.fromisoformat(speed._today())

    def day(rows):
        return {"routes": {}, "errors": {}, "screens": {k: {"n": n, "ms": float(ms * n), "max": ms, "failed": 0, "in": {"30000": n}} for k, (n, ms) in rows.items()}}

    monkeypatch.setattr(speed, "_days", {(today - timedelta(days=9)).date().isoformat(): day(before), (today - timedelta(days=1)).date().isoformat(): day(now)})


def test_only_a_clear_change_counts(monkeypatch):
    screens(monkeypatch, {"/tasks": (20, 500), "/budget": (20, 1000), "/car": (3, 500), "/work": (20, 100)},
            {"/tasks": (20, 1100), "/budget": (20, 1200), "/car": (20, 5000), "/work": (20, 300), "/life": (20, 9000)})
    assert [s["name"] for s in speed.slower()] == ["/tasks"]  # small, too few visits, too little, or nothing to compare


def test_one_stuck_load_isnt_a_trend(monkeypatch):
    screens(monkeypatch, {"/tasks": (10, 500)}, {"/tasks": (10, 500)})
    week = max(speed._days)
    speed._days[week]["screens"]["/tasks"].update(ms=9 * 500 + 60000.0, max=60000)
    assert speed.slower() == []


def test_told_once_and_the_rest_still_heard_about(monkeypatch):
    screens(monkeypatch, {"/tasks": (20, 500), "/budget": (20, 500)}, {"/tasks": (20, 1500), "/budget": (20, 520)})
    now = datetime.fromisoformat(speed._today()).replace(hour=9, tzinfo=zone())
    [first] = speed.push_messages(now)
    assert first["title"] == "Tasks is getting slower" and "1.5 s" in first["body"] and "0.5 s" in first["body"] and first["url"] == "/speed"
    store.mark_sent([first["key"]])
    assert speed.push_messages(now + timedelta(days=3)) == []
    speed._days[sorted(speed._days)[-2]]["screens"]["/budget"].update(ms=40000.0, max=2000)
    [second] = speed.push_messages(now + timedelta(days=3))
    assert second["title"] == "Budget is getting slower"


# -- what's new -------------------------------------------------------------------------------------------

@pytest.fixture
def notes(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_RELEASE_NOTES_DIR", str(tmp_path))
    monkeypatch.setattr(news, "API_VERSION", "13.10.0")
    for v, text in {"13.9.0": "**Nine.**\n\n- plain point\n", "13.10.0": "**Ten.**\n\n- **First thing.** More.\n\n**For the record**\n\n- **Not this**\n",
                    "13.11.0": "**Not out here yet**\n", "13.2.0": "**Two**\n"}.items():
        (tmp_path / f"{v}.md").write_text(f"# SirisOS {v}\n\n{text}")
    (tmp_path / "README.md").write_text("**No**")


def test_whats_new_is_what_came_since(notes):
    c = TestClient(app)
    first = c.get("/api/v1/updates/new").json()  # the first time: only this version, not years of them
    assert first["items"] == [{"version": "13.10.0", "headline": "Ten.", "points": ["First thing"], "pictures": []}]
    from app.services import json_store

    json_store.write(news._path(), {"seen": "13.2.0"})
    assert [i["version"] for i in c.get("/api/v1/updates/new").json()["items"]] == ["13.10.0", "13.9.0"]
    assert c.post("/api/v1/updates/new/seen").json()["items"] == []
    assert c.get("/api/v1/updates/new").json()["items"] == []


def test_whats_new_has_the_notes_pictures(notes, tmp_path):
    (tmp_path / "images").mkdir()
    (tmp_path / "images" / "ten.jpg").write_bytes(b"\xff\xd8picture")
    (tmp_path / "secret.jpg").write_bytes(b"no")
    (tmp_path / "13.10.0.md").write_text(
        "# SirisOS 13.10.0\n\n![Ten, on Home](images/ten.jpg)\n\n**Ten.**\n\n- **First thing.** More.\n\n![Not there](images/gone.jpg)\n"
        "![Whole address](https://raw.example.com/images/ten.jpg)\n\n**For the record**\n\n![Not this](images/ten.jpg)\n")
    c = TestClient(app)
    [item] = c.get("/api/v1/updates/new").json()["items"]
    assert item == {"version": "13.10.0", "headline": "Ten.", "points": ["First thing"],
                    "pictures": [{"name": "ten.jpg", "alt": "Ten, on Home"}, {"name": "ten.jpg", "alt": "Whole address"}]}
    got = c.get("/api/v1/updates/new/pictures/ten.jpg")
    assert got.status_code == 200 and got.headers["content-type"] == "image/jpeg" and got.content == b"\xff\xd8picture"
    assert c.get("/api/v1/updates/new/pictures/gone.jpg").status_code == 404
    for name in ("..%2Fsecret.jpg", "13.10.0.md", "TEN.jpg"):
        assert c.get(f"/api/v1/updates/new/pictures/{name}").status_code in (404, 422)


def test_every_picture_in_the_real_notes_is_there_and_small():
    found = set()
    for note in [*news.notes_dir().glob("*.md"), *news.notes_dir().glob("next/*.md")]:
        for line in note.read_text(encoding="utf-8").split("**For the record**")[0].splitlines():
            if line.startswith("!["):
                m = news._PICTURE_LINE.match(line)
                assert m and m.group(1), f"{note.name}: {line}"
                path = news.picture(m.group(2))
                assert path and path.stat().st_size < 250_000, f"{note.name}: {line}"
                found.add(path.name)
    assert found == {p.name for p in (news.notes_dir() / "images").iterdir()}, "a picture no note uses"


def test_the_real_notes_can_be_read():
    assert news.notes_dir().is_dir()
    assert news.whats_new()["items"], "this version's own note"


# -- how rested, from a notification ----------------------------------------------------------------------

class Siris:
    def __init__(self) -> None:
        self.rated: int | None = None
        self.night: dict | None = {"hours": 7.4, "start": "2027-01-04 22:40:00 +1100", "end": "2027-01-05 06:20:00 +1100"}
        self.sent: list[dict] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/health/overview"):
            return httpx.Response(200, json={"sleep": {"last_night": self.night}})
        if path.endswith("/health/days"):
            return httpx.Response(200, json={"days": [{"date": self.today, "metrics": {"rested": self.rated} if self.rated else {}}]})
        if path.endswith("/health/rested"):
            self.sent.append(json.loads(request.content))
            return httpx.Response(200, json={"date": self.sent[-1]["date"], "rating": self.sent[-1]["rating"], "pct": self.sent[-1]["rating"] * 20})
        return httpx.Response(404)


@pytest.fixture
def siris(monkeypatch):
    s = Siris()
    s.today = DAY.date().isoformat()
    monkeypatch.setattr("app.tasks.service.today", lambda: DAY.date())
    monkeypatch.setattr(morning, "_answered", None)
    monkeypatch.setattr(hub_service, "transport", httpx.MockTransport(s))
    reset_hub(ENV)
    return s


def ask(at: datetime = DAY) -> list[dict]:
    return asyncio.run(morning.push_message(hub_service.get_hub(), at))


def test_asks_once_youre_up_with_five_buttons(siris):
    [m] = ask()
    assert m["title"] == "How rested do you feel?" and [a["title"] for a in m["actions"]] == ["Great", "Rested", "OK", "Tired", "Exhausted"]
    assert digest.straight_away(m) and "rested".startswith(smart.EXPLICIT)  # never held for a roundup hours later
    store.mark_sent([m["key"]])
    assert ask() == []


def test_waits_for_last_nights_sleep_or_nine(siris):
    siris.night = None
    assert ask() == []
    assert len(ask(DAY.replace(hour=9, minute=15))) == 1
    assert ask(DAY.replace(hour=14)) == []


def test_not_once_answered_on_home(siris):
    siris.rated = 4
    assert ask() == []
    siris.rated = None
    assert ask() == []  # and it doesn't keep asking SirisAI


def test_a_button_saves_that_mornings_answer(siris):
    [m] = ask()
    token = notifier.payload_for(m)["url"].split("t=")[1]
    c = TestClient(app)
    assert c.get("/api/v1/push/act", params={"t": token}).json()["title"] == "How rested do you feel?"
    done = c.post("/api/v1/push/act", json={"token": token, "action": "rested-4"})
    assert done.status_code == 200 and done.json()["message"] == "Rested: 80% rested. Saved."
    assert siris.sent == [{"rating": 4, "date": DAY.date().isoformat()}]
    assert c.post("/api/v1/push/act", json={"token": token, "action": "rested-9"}).status_code == 409
    assert actions.verify(token)["t"] == f"rested:{DAY.date().isoformat()}"
