from app.api.engineering_standards import (
    _citation,
    _normalise_metadata,
    _safe_filename,
    _snippet,
)


def test_citation_prefers_reference_and_preserves_provenance() -> None:
    metadata = {
        "title": "Concrete structures",
        "authority": "Standards Australia",
        "reference": "AS 3600",
        "edition": "2018",
    }

    assert _citation(metadata, 42) == "AS 3600 · 2018 · Standards Australia · p. 42"


def test_citation_includes_library_revision_after_replacement() -> None:
    metadata = {
        "title": "Concrete structures",
        "authority": "Standards Australia",
        "reference": "AS 3600",
        "edition": "2018",
        "revision": 3,
    }

    assert _citation(metadata, 42) == (
        "AS 3600 · 2018 · library rev. 3 · Standards Australia · p. 42"
    )


def test_citation_falls_back_to_title() -> None:
    metadata = {
        "title": "Technical specification",
        "authority": "Sydney Water",
        "reference": None,
        "edition": None,
    }

    assert _citation(metadata, 7) == "Technical specification · Sydney Water · p. 7"


def test_legacy_metadata_defaults_to_active_revision_one() -> None:
    metadata = _normalise_metadata({"id": "abc", "indexed": True})

    assert metadata["active"] is True
    assert metadata["revision"] == 1
    assert metadata["supersedes_id"] is None
    assert metadata["superseded_by_id"] is None
    assert metadata["archived_at"] is None


def test_snippet_is_compact_and_query_centred() -> None:
    text = "A" * 200 + " minimum cover is 600 mm beneath the roadway " + "B" * 200
    snippet = _snippet(text, "minimum cover", radius=30)

    assert snippet is not None
    assert "minimum cover" in snippet
    assert snippet.startswith("…")
    assert snippet.endswith("…")


def test_safe_filename_removes_path_characters() -> None:
    assert _safe_filename("../AS:3600?.pdf") == "_AS_3600_.pdf"


def test_a_standard_has_a_topic_and_its_details_can_be_corrected(tmp_path, monkeypatch) -> None:
    """11.20: standards are filed under a topic, kept through a new revision, and changed without uploading again."""
    from types import SimpleNamespace

    from fastapi.testclient import TestClient

    from app.api import engineering_standards as es
    from app.entrypoint import app
    from tests.test_hub import AUTH

    monkeypatch.setattr(es, "LIBRARY_ROOT", tmp_path)
    monkeypatch.setattr(es, "extract_standard_pages", lambda path: SimpleNamespace(
        pages=[{"page": 1, "text": "Design rainfall"}], indexed=True, extraction_method="native", ocr_attempted=False, ocr_error=None))
    c = TestClient(app, headers=AUTH)
    pdf = ("arr.pdf", b"%PDF-1.4 test", "application/pdf")
    made = c.post("/api/v1/engineering/standards", files={"file": pdf},
                  data={"title": "ARR Book 2", "authority": "Geoscience Australia", "category": "Hydrology and flooding"}).json()
    assert made["category"] == "Hydrology and flooding"
    hits = c.get("/api/v1/engineering/standards", params={"query": "hydrology"}).json()["hits"]
    assert hits and hits[0]["document"]["id"] == made["id"]                    # the topic is searchable
    changed = c.patch(f"/api/v1/engineering/standards/{made['id']}", json={"category": "Flooding", "edition": "2019 v4.2"}).json()
    assert changed["category"] == "Flooding" and changed["edition"] == "2019 v4.2" and changed["title"] == "ARR Book 2"
    newer = c.post(f"/api/v1/engineering/standards/{made['id']}/replace", files={"file": pdf}).json()
    assert newer["category"] == "Flooding" and newer["revision"] == 2         # a new revision keeps its topic
    assert c.patch(f"/api/v1/engineering/standards/{made['id']}", json={"title": ""}).status_code == 422


def test_an_id_that_isnt_one_of_ours_is_not_found(tmp_path, monkeypatch) -> None:
    from fastapi.testclient import TestClient

    from app.api import engineering_standards as es
    from app.entrypoint import app
    from tests.test_hub import AUTH

    monkeypatch.setattr(es, "LIBRARY_ROOT", tmp_path)
    c = TestClient(app, headers=AUTH)
    for bad in ("..%2F..%2Fetc", "abc", "Z" * 32):
        assert c.patch(f"/api/v1/engineering/standards/{bad}", json={"category": "x"}).status_code == 404


def test_broken_characters_in_a_pdfs_text_dont_fail_the_upload(tmp_path, monkeypatch) -> None:
    """11.20.1: ARR Book 1's maths extracts as lone surrogates, which can't be written as UTF-8."""
    from types import SimpleNamespace

    from app.api import engineering_standards as es

    monkeypatch.setattr(es, "LIBRARY_ROOT", tmp_path)
    monkeypatch.setattr(es, "extract_standard_pages", lambda path: SimpleNamespace(
        pages=[{"page": 1, "text": "Q = \ud835 x"}], indexed=True, extraction_method="native", ocr_attempted=False, ocr_error=None))
    stored = es._store_document(filename="b.pdf", data=b"%PDF", title="T", authority="A", reference=None, edition=None)
    assert "Q = ? x" in (tmp_path / stored["id"] / "index.json").read_text(encoding="utf-8")

    def boom(path):
        raise RuntimeError("extraction failed")

    monkeypatch.setattr(es, "extract_standard_pages", boom)
    try:
        es._store_document(filename="c.pdf", data=b"%PDF", title="T", authority="A", reference=None, edition=None)
    except RuntimeError:
        pass
    assert [p.name for p in tmp_path.iterdir()] == [stored["id"]]   # the failed one left nothing behind


def test_search_ranks_across_the_whole_library_not_whichever_came_first(tmp_path, monkeypatch) -> None:
    """11.20.2: the best match wins even when other standards are read first."""
    import json as _json

    from app.api import engineering_standards as es

    monkeypatch.setattr(es, "LIBRARY_ROOT", tmp_path)
    for n, text in enumerate(["storm", "storm", "storm", "critical storm duration critical storm duration"]):
        doc_id = f"{n:032x}"
        (tmp_path / doc_id).mkdir()
        (tmp_path / doc_id / "metadata.json").write_text(_json.dumps({"id": doc_id, "title": f"Doc {n}", "authority": "A", "filename": "x.pdf",
                                                                      "uploaded_at": "2026-11-28", "pages": 1, "indexed": True}))
        (tmp_path / doc_id / "index.json").write_text(_json.dumps([{"page": 1, "text": text}]))
    hits = es._search("critical storm duration", None, False, 2).hits
    assert hits[0].document.title == "Doc 3"
    assert len(es._search("", None, False, 2).hits) == 2


def test_a_pdf_opens_from_a_plain_link_for_the_home_screen_app(tmp_path, monkeypatch) -> None:
    """12.11.1: the iPhone home-screen app opens PDFs in its own browser, which can't sign in: a read-only link token."""
    import time
    from types import SimpleNamespace

    from fastapi.testclient import TestClient

    from app.api import engineering_standards as es
    from app.entrypoint import app
    from tests.test_hub import AUTH

    monkeypatch.setattr(es, "LIBRARY_ROOT", tmp_path)
    monkeypatch.setattr(es, "extract_standard_pages", lambda path: SimpleNamespace(
        pages=[{"page": 1, "text": "Pits"}], indexed=True, extraction_method="native", ocr_attempted=False, ocr_error=None))
    signed_in = TestClient(app, headers=AUTH)
    made = signed_in.post("/api/v1/engineering/standards", files={"file": ("am6.pdf", b"%PDF-1.4 pit", "application/pdf")},
                          data={"title": "Mixing tank pit", "authority": "MRWA"}).json()
    token = signed_in.get("/api/v1/engineering/standards/file-link").json()["token"]
    anyone = TestClient(app)
    r = anyone.get(f"/api/v1/engineering/standards/{made['id']}/file", params={"link": token})
    assert r.status_code == 200 and r.content == b"%PDF-1.4 pit" and r.headers["content-disposition"].startswith("inline")
    assert anyone.get(f"/api/v1/engineering/standards/{made['id']}/file").status_code == 401                  # no token, no PDF
    assert anyone.get(f"/api/v1/engineering/standards/{made['id']}/file", params={"link": token[:-1] + ("1" if token[-1] == "0" else "0")}).status_code == 401
    old, _ = es.make_file_link(now=time.time() - 13 * 3600)
    assert not es.file_link_ok(old)                                                                            # 12 hours
    assert anyone.get("/api/v1/engineering/standards/file-link").status_code == 401
    assert anyone.get("/api/v1/engineering/standards", params={"link": token}).status_code == 401              # opens PDFs only
