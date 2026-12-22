"""12.67.5: no route that saves crashes on a blank, an emoji or a day that doesn't exist: it saves, or says what's wrong.
New routes are covered by themselves."""

from __future__ import annotations

import copy
import re
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app.entrypoint import app
from tests.test_hub import AUTH

ODD = ["   ", "é😀", "2026-02-30"]
SPEC = app.openapi()
PARTS = 4


def look(schema: dict[str, Any]) -> dict[str, Any]:
    while "$ref" in schema:
        schema = SPEC["components"]["schemas"][schema["$ref"].split("/")[-1]]
    return schema


def plain(schema: dict[str, Any], depth: int = 0) -> Any:
    """A value the field takes."""
    schema = look(schema)
    if schema.get("default") is not None:
        return schema["default"]
    if "enum" in schema or "const" in schema:
        return schema.get("const", schema.get("enum", [None])[0])
    for kind in ("anyOf", "oneOf", "allOf"):
        if kind in schema:
            return plain(schema[kind][0], depth)
    pattern = schema.get("pattern") or ""
    match schema.get("type"):
        case "string":
            if r"\d{4}-\d{2}-\d{2}" in pattern or schema.get("format") == "date":
                return "2026-12-01"
            if schema.get("format") == "date-time":
                return "2026-12-01T10:00:00Z"
            return "2026-12" if r"\d{4}-\d{2}" in pattern else "08:30" if ":" in pattern else "x"
        case "integer" | "number":
            return schema.get("minimum", schema.get("exclusiveMinimum", 0) + 1)
        case "boolean":
            return True
        case "array":
            return [plain(schema["items"], depth + 1)] if depth < 4 and "items" in schema else []
        case _:
            return {k: plain(v, depth + 1) for k, v in schema.get("properties", {}).items()} if depth < 4 else {}


def strings(schema: dict[str, Any]) -> bool:
    schema = look(schema)
    return schema.get("type") == "string" or any(strings(s) for k in ("anyOf", "oneOf") for s in schema.get(k, []))


def writes() -> list[tuple[str, str, dict[str, Any]]]:
    return [(method, path, op) for path, ops in sorted(SPEC["paths"].items()) for method, op in ops.items() if method != "get"]


@pytest.mark.parametrize("part", range(PARTS))
def test_no_save_crashes_on_odd_input(monkeypatch, part):
    async def offline(self, request):  # no test goes out to the internet
        raise httpx.ConnectError("offline", request=request)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", offline)
    client = TestClient(app, raise_server_exceptions=False)
    crashed = []

    def send(method: str, path: str, query: dict[str, Any], body: Any, what: str) -> None:
        r = client.request(method.upper(), path, params=query, json=body, headers=AUTH)
        if r.status_code >= 500 and r.status_code not in (502, 503, 504):
            crashed.append(f"{method.upper()} {path} {what}: {r.status_code}")

    for method, path, op in writes()[part::PARTS]:
        params = op.get("parameters", [])
        address = re.sub(r"\{[^}]+\}", "x", path)
        query = {p["name"]: plain(p["schema"]) for p in params if p["in"] == "query" and p.get("required")}
        schema = op.get("requestBody", {}).get("content", {}).get("application/json", {}).get("schema")
        body = plain(schema) if schema else None
        for p in params:
            if p["in"] == "query" and strings(p["schema"]):
                for odd in ODD:
                    send(method, address, {**query, p["name"]: odd}, body, f"?{p['name']}={odd!r}")
        if isinstance(body, dict) and schema:
            for name, field in look(schema).get("properties", {}).items():
                if strings(field):
                    for odd in ODD:
                        send(method, address, query, {**copy.deepcopy(body), name: odd}, f"{name}={odd!r}")
    assert not crashed, "\n".join(crashed)


def test_a_day_that_does_not_exist_is_refused_wherever_it_arrives():
    client = TestClient(app, raise_server_exceptions=False)
    for method, path in (("GET", "/api/v1/health/gp-report?start=2026-02-30&end=2026-12-01"),
                         ("DELETE", "/api/v1/health/data?start=2026-02-30&end=2026-12-01"),
                         ("GET", "/api/v1/health/sources?day=2026-02-30"), ("GET", "/api/v1/health/tags?date=2026-02-30")):
        r = client.request(method, path, headers=AUTH)
        assert r.status_code == 422 and "isn't a real date" in r.text, (path, r.status_code, r.text)
    # `day: IsoDay = Query(...)` quietly drops the check.
    for file in Path("app").rglob("*.py"):
        assert not re.search(r"IsoDay(?: \| None)? = (?:Query|Form|Path)\(\w*\"?", file.read_text().replace("`day: IsoDay = Query(...)`", "")), file


def test_a_username_with_an_accent_is_a_wrong_password_not_a_crash(monkeypatch):
    monkeypatch.setattr("app.security.service.blocked_for", lambda client: 0)  # other tests have used up the tries
    r = TestClient(app, raise_server_exceptions=False).post("/api/v1/auth/login", json={"username": "Brád", "password": "é"})
    assert r.status_code == 401


def test_a_blank_project_task_says_what_is_missing():
    r = TestClient(app, raise_server_exceptions=False).post("/api/v1/siris-projects/Kitchen/tasks", json={"text": "   "}, headers=AUTH)
    assert r.status_code == 422 and r.json()["detail"] == "Give the task a title."
