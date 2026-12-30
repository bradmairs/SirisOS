"""Pictures in Siris notes, passed on from SirisAI to the signed-in page."""

from __future__ import annotations

import httpx
import pytest
from fastapi.testclient import TestClient

from app.entrypoint import app
from app.hub import service
from app.hub.service import reset_hub
from tests.test_hub import AUTH, ENV


@pytest.fixture
def client(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path != "/siris/brain/picture":
            return httpx.Response(404)
        name = request.url.params["name"]
        if name == "Old/1.0.0 Home.jpg":
            return httpx.Response(200, content=b"jpg", headers={"content-type": "image/jpeg"})
        if name == "page.jpg":
            return httpx.Response(200, content=b"<script>", headers={"content-type": "text/html"})
        return httpx.Response(404, json={"detail": "That picture isn't in Siris."})

    monkeypatch.setattr(service, "transport", httpx.MockTransport(handler))
    reset_hub(ENV)
    with TestClient(app) as c:
        yield c


def test_a_notes_picture_comes_through_signed_in(client):
    got = client.get("/api/v1/brain/picture", params={"name": "Old/1.0.0 Home.jpg"}, headers=AUTH)
    assert (got.status_code, got.content, got.headers["content-type"]) == (200, b"jpg", "image/jpeg")
    assert got.headers["cache-control"].startswith("private") and got.headers["x-content-type-options"] == "nosniff"
    assert client.get("/api/v1/brain/picture", params={"name": "Old/1.0.0 Home.jpg"}).status_code == 401


def test_only_pictures_come_through(client):
    for name in ("page.jpg", "missing.jpg"):
        assert client.get("/api/v1/brain/picture", params={"name": name}, headers=AUTH).status_code == 404
