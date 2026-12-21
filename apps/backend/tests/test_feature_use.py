"""12.19: sections and cards not used in three months, asked about on Home: keep, remove (and bring back), or not now."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app.assist import featureuse, homeuse, tools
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
    for ago in (30, 20, 10):
        featureuse.record([], ["/house", "/house#Lights", "/meals#Shopping"], TODAY - timedelta(days=ago))
    featureuse.record([], ["/meals"], TODAY - timedelta(days=100))
    featureuse.record(sections + cards, [], TODAY)                       # still in the app
    due = [d for d in featureuse.due(TODAY) if d["kind"] != "tool"]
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
    assert [(d["id"], d["why"]) for d in featureuse.due(TODAY + timedelta(days=2)) if d["kind"] != "tool"] == [("/career", "unused"), ("/gym", "unused")]
    assert f["/gym"]["days"] == [f["/gym"]["first"]]


def test_keep_remove_later_and_bring_back(data, monkeypatch):
    monkeypatch.setattr(tools, "BY_ID", {})  # tools have their own tests below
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


# -- 12.67: tools, tabs and pages, and "hardly used" ----------------------------------------------------------------


def _due(day, **want):
    return {d["id"]: d for d in featureuse.due(day)}


def test_a_tool_counts_only_when_it_is_really_used(data):
    c = TestClient(app)
    c.post("/api/v1/tasks", json={"text": "Call the plumber"}, headers=AUTH)
    c.post("/api/v1/gifts/ideas", json={"nonsense": 1}, headers=AUTH)            # refused, so not a use
    c.get("/api/v1/tasks", headers=AUTH)
    rows = {r["id"]: r for r in c.get("/api/v1/features/parts", headers=AUTH).json()["parts"]}
    assert rows["tool:tasks"]["days_used"] == 1 and rows["tool:gift-ideas"]["days_used"] == 0
    assert rows["tool:wrapup"]["label"] == "Evening wrap-up" and rows["tool:wrapup"]["counted_days"] == 0


def test_every_tool_has_a_route_and_something_to_take_away():
    """A renamed route or card would quietly stop counting a tool, or leave it on screen once removed."""
    import re
    from pathlib import Path

    from app.push import smart

    web = Path(__file__).resolve().parents[2] / "web" / "src"
    source = "\n".join(p.read_text(encoding="utf-8") for p in web.rglob("*.tsx") if ".test." not in p.name)
    sections = (web / "components" / "Sections.tsx").read_text(encoding="utf-8")
    routes = [(m.upper(), re.sub(r"\{[^}]+\}", "x1", p.replace("{on}", "2026-12-01"))) for p, ms in app.openapi()["paths"].items() for m in ms]
    hit = {i for m, p in routes for i in tools.used_by(m, p)}
    assert set(tools.BY_ID) - hit == {"tool:search"}                             # found on the page itself
    assert '"tool:search"' in source
    for t in tools.TOOLS:
        assert all(k in smart.LABELS for k in t.notifies), t.id
        if not t.hides:
            assert f'tool="{t.id}"' in source, t.id
        for h in t.hides:
            page, _, card = h.partition("#")
            tab = page.partition("?tab=")[2]
            assert not card or f'"{card}"' in source, h
            assert not tab or f'"{tab}"' in source, h
            assert page == "*" or f'to: "{page.split("?")[0]}"' in sections, h
    for quiet in (("PUT", "gym/active"), ("POST", "health/import/app"), ("POST", "gym/setstra/sync"), ("PUT", "meals/staples"), ("POST", "push/active")):
        assert tools.used_by(quiet[0], "/api/v1/" + quiet[1]) == []


def test_hardly_used_depends_on_how_often_it_is_for(data):
    start = TODAY - timedelta(days=100)
    featureuse.record([], ["tool:wrapup", "tool:minutes", "tool:shopping"], start)
    for ago in (60, 40, 20):
        featureuse.record([], ["tool:wrapup", "tool:minutes", "tool:shopping"], TODAY - timedelta(days=ago))
    due = _due(TODAY)
    assert due["tool:wrapup"]["why"] == "rare" and due["tool:wrapup"]["days_used"] == 3      # for every day, used on 3
    assert "tool:shopping" not in due and "tool:minutes" not in due                        # 3 is enough for a weekly one
    assert due["tool:meals"]["why"] == "unused" and "tool:car-work" not in due             # once a year: not after 100 days
    order = [d["why"] for d in featureuse.due(TODAY)]
    assert order == sorted(order, reverse=True)                                            # not used at all comes first
    assert _due(TODAY - timedelta(days=30)) == {}                                          # not three months yet


def test_a_tool_stands_for_its_card_and_page_and_takes_them_with_it(data):
    start = TODAY - timedelta(days=100)
    seen = [{"id": "/wrapup", "kind": "section", "label": "Tonight"}, {"id": "/work", "kind": "section", "label": "Work"},
            {"id": "/work#Work wrap-up", "label": "Work wrap-up", "section": "Work"}, {"id": "/work#CPD", "label": "CPD", "section": "Work"},
            {"id": "/week#Garden", "label": "Garden"}]
    for d in (start, TODAY):
        featureuse.record(seen, ["/work", "/work#Work wrap-up"], d)                         # seen, never saved
    for ago in (50, 30):
        featureuse.record([], ["/work"], TODAY - timedelta(days=ago))
    due = _due(TODAY)
    assert "tool:work-wrapup" in due and "tool:wrapup" in due
    assert not {"/wrapup", "/work#Work wrap-up", "/work#CPD", "/week#Garden"} & set(due)
    out = featureuse.decide("tool:wrapup", "remove", TODAY)
    from app.push import smart
    assert "/wrapup" in out["removed_ids"] and "tool:wrapup" in out["removed_ids"] and smart.mode(smart.load(), "wrapup") == "off"
    assert [r["label"] for r in out["removed"]] == ["Evening wrap-up"]
    assert "tool:wrapup" not in [r["id"] for r in featureuse.parts(TODAY)["parts"]]
    assert featureuse.decide("tool:wrapup", "restore", TODAY)["removed_ids"] == []


def test_a_tool_with_nothing_on_its_page_is_not_asked_about(data):
    """SETSTRA took over from Today's workout, so the card isn't there to use."""
    start = TODAY - timedelta(days=100)
    gym = {"id": "/gym", "kind": "section", "label": "SETSTRA"}
    for ago in (100, 50, 30, 10, 0):
        featureuse.record([gym], ["/gym"], TODAY - timedelta(days=ago))
    assert "tool:workouts" not in _due(TODAY)
    featureuse.record([gym, {"id": "/gym#Today's workout", "label": "Today's workout"}], [], TODAY)
    assert "tool:workouts" in _due(TODAY) and start < TODAY


def test_a_card_hardly_ever_shown_is_not_called_hardly_used(data):
    tab = {"id": "/health?tab=Vitals", "kind": "tab", "label": "Vitals", "section": "Health"}
    card = {"id": "/health#Energy", "label": "Energy", "section": "Health"}
    rare = {"id": "/health#Heads-up", "label": "Heads-up", "section": "Health"}
    featureuse.record([tab, card, rare], ["/health?tab=Vitals", "/health#Energy", "/health#Heads-up"], TODAY - timedelta(days=95))
    for ago in range(12):
        featureuse.record([card, tab], ["/health"], TODAY - timedelta(days=ago))
    featureuse.record([rare], ["/health#Heads-up", "/health#Energy", "/health?tab=Vitals"], TODAY)
    due = _due(TODAY)
    assert due["/health#Energy"]["why"] == "rare" and due["/health?tab=Vitals"]["days_used"] == 1
    assert "/health#Heads-up" not in due


def test_tools_with_a_history_start_from_it(data):
    from app.services import json_store

    json_store.write(data / "wrapup.json", {(TODAY - timedelta(days=n)).isoformat(): {"top3": []} for n in (55, 30, 2)})
    featureuse.record([], [], TODAY)
    row = {r["id"]: r for r in featureuse.parts(TODAY)["parts"]}["tool:wrapup"]
    assert row["days_used"] == 3 and row["counted_days"] == 55 and row["last_used"] == (TODAY - timedelta(days=2)).isoformat()
