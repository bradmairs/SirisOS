"""12.19: sections and cards not used in three months, asked about on Home: keep, remove (and bring back), or not now."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app.assist import featureuse, homeuse
from app.entrypoint import app
from tests.test_hub import AUTH

TODAY = date(2026, 12, 6)


@pytest.fixture
def data(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_DATA_DIR", str(tmp_path))
    return tmp_path


def test_unused_for_three_months_is_asked_about_longest_first(data):
    start = TODAY - timedelta(days=120)
    sections = [{"id": "/house", "kind": "section", "label": "Smart Home"}, {"id": "/meals", "kind": "section", "label": "Meals"},
                {"id": "/travel", "kind": "section", "label": "Trips"}, {"id": "/", "kind": "section", "label": "Home"}]
    cards = [{"id": "/house#Network watch", "label": "Network watch", "section": "Smart Home"},
             {"id": "/house#Lights", "label": "Lights", "section": "Smart Home"}, {"id": "/meals#Shopping", "label": "Shopping", "section": "Meals"}]
    featureuse.record(sections + cards, [], start)
    featureuse.record([], ["/house", "/house#Lights", "/meals#Shopping"], TODAY - timedelta(days=10))
    featureuse.record([], ["/meals"], TODAY - timedelta(days=100))
    featureuse.record(sections + cards, [], TODAY)                       # still in the app
    due = featureuse.due(TODAY)
    assert [(d["id"], d["idle_days"]) for d in due] == [("/travel", 120), ("/meals", 100), ("/house#Network watch", 120)]
    assert due[2]["section"] == "Smart Home" and due[0]["last_used"] is None
    assert featureuse.due(TODAY - timedelta(days=40)) == []             # not three months known yet


def test_a_section_starts_from_the_visits_already_counted(data):
    homeuse.record([{"phase": "work", "widget": "/gym", "kind": "visit"}], TODAY - timedelta(days=89))
    homeuse.record([{"phase": "work", "widget": "/tasks", "kind": "visit"}], TODAY - timedelta(days=5))
    featureuse.record([{"id": "/gym", "kind": "section", "label": "SirisGym"}, {"id": "/career", "kind": "section", "label": "Career"},
                       {"id": "/tasks", "kind": "section", "label": "Tasks"}], [], TODAY)
    f = featureuse._load()["features"]
    assert f["/gym"]["first"] == (TODAY - timedelta(days=89)).isoformat() and f["/gym"]["used"] == f["/gym"]["first"]
    assert [d["id"] for d in featureuse.due(TODAY + timedelta(days=2))] == ["/career", "/gym"]


def test_keep_remove_later_and_bring_back(data, monkeypatch):
    c = TestClient(app)
    old = TODAY - timedelta(days=100)
    featureuse.record([{"id": "/house#Network watch", "label": "Network watch", "section": "Smart Home"},
                       {"id": "/career", "kind": "section", "label": "Career"}, {"id": "/travel", "kind": "section", "label": "Trips"}], [], old)
    featureuse.record([{"id": "/house#Network watch", "label": "Network watch"}], [], TODAY)
    from app.assist import api

    monkeypatch.setattr(api, "_now", lambda: __import__("datetime").datetime(2026, 12, 6, 10))
    body = c.get("/api/v1/features", headers=AUTH).json()
    assert [d["id"] for d in body["due"]] == ["/house#Network watch"]               # Career and Trips not seen in the app for 30+ days
    featureuse.record([{"id": "/career", "kind": "section", "label": "Career"}, {"id": "/travel", "kind": "section", "label": "Trips"}], [], TODAY)
    body = c.get("/api/v1/features", headers=AUTH).json()
    assert [d["id"] for d in body["due"]] == ["/career", "/travel", "/house#Network watch"]
    out = c.post("/api/v1/features/decide", json={"id": "/house#Network watch", "choice": "remove"}, headers=AUTH).json()
    assert out["text"] == "Removed Network watch and turned off its notifications. Bring it back any time from Sections you use."
    assert out["removed_ids"] == ["/house#Network watch"]
    from app.push import smart
    assert smart.mode(smart.load(), "netdev") == "off"
    out = c.post("/api/v1/features/decide", json={"id": "/career", "choice": "keep"}, headers=AUTH).json()
    assert [d["id"] for d in out["due"]] == ["/travel"]
    featureuse.record([{"id": "/career", "kind": "section", "label": "Career"}], [], TODAY + timedelta(days=181))
    assert "/career" in [d["id"] for d in featureuse.due(TODAY + timedelta(days=181))]   # six months on, still unused: asked again
    out = c.post("/api/v1/features/decide", json={"id": "/travel", "choice": "later"}, headers=AUTH).json()
    assert out["due"] == [] and [d["id"] for d in featureuse.due(TODAY + timedelta(days=8))] == ["/travel"]
    out = c.post("/api/v1/features/decide", json={"id": "/house#Network watch", "choice": "restore"}, headers=AUTH).json()
    assert out["removed"] == [] and smart.mode(smart.load(), "netdev") == "normal"
    assert c.post("/api/v1/features/decide", json={"id": "/nope", "choice": "keep"}, headers=AUTH).status_code == 404


def test_opening_a_section_or_using_a_card_counts(data):
    c = TestClient(app)
    c.post("/api/v1/features/seen", json={"present": [{"id": "/meals#Shopping", "kind": "sub", "label": "Shopping", "section": "Meals"}],
                                         "used": ["/meals#Shopping"]}, headers=AUTH)
    c.post("/api/v1/home/usage", json={"events": [{"phase": "", "widget": "/meals", "kind": "visit"}]}, headers=AUTH)
    f = featureuse._load()["features"]
    assert f["/meals#Shopping"]["used"] and f["/meals"]["used"]


def test_the_notifications_map_names_real_pages_and_cards():
    """A card is found by its name on the page (aria-label); a renamed one would quietly stop turning notifications off."""
    from pathlib import Path

    web = Path(__file__).resolve().parents[2] / "web" / "src"
    source = "\n".join(p.read_text(encoding="utf-8") for p in web.rglob("*.tsx") if ".test." not in p.name)
    sections = (web / "components" / "Sections.tsx").read_text(encoding="utf-8")
    from app.push import smart

    for fid, kinds in featureuse.NOTIFIES.items():
        page, _, card = fid.partition("#")
        assert f'to: "{page}"' in sections, page
        if card:
            assert f'aria-label="{card}"' in source, card
        assert all(k in smart.LABELS for k in kinds), kinds
