"""12.64: off-site backups, the outside watchdog, changes and undo, and speed."""

import asyncio
import io
import json
import re
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import pytest
from fastapi.testclient import TestClient

from app import changes, speed, watchdog
from app.auth import require_user
from app.backup import offsite, service
from app.entrypoint import app
from app.services import json_store

PHRASE = "correct horse battery"


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SIRISOS_BACKUP_DIR", str(tmp_path / "backups"))
    monkeypatch.setenv("SIRISOS_CHANGES", "1")
    (tmp_path / "data").mkdir()
    monkeypatch.setattr(speed, "_days", None)
    app.dependency_overrides[require_user] = lambda: "brad"
    yield TestClient(app, raise_server_exceptions=False)
    changes.settle()
    app.dependency_overrides.clear()


@pytest.fixture
def bucket(monkeypatch):
    """A tiny S3: PUT, GET, DELETE and a listing in pages of two."""
    kept: dict[str, bytes] = {}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):  # noqa: ANN002
            pass

        def _say(self, status, body=b""):
            self.send_response(status)
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _key(self):
            assert re.match(r"AWS4-HMAC-SHA256 Credential=KEY/\d{8}/us-east-1/s3/aws4_request, SignedHeaders=host;x-amz-content-sha256;x-amz-date, Signature=[0-9a-f]{64}$",
                            self.headers["authorization"])
            return unquote(urlparse(self.path).path).removeprefix("/siris").lstrip("/")

        def do_PUT(self):
            kept[self._key()] = self.rfile.read(int(self.headers["content-length"]))
            self._say(200)

        def do_DELETE(self):
            kept.pop(self._key(), None)
            self._say(204)

        def do_GET(self):
            key = self._key()
            if key:
                return self._say(200, kept[key]) if key in kept else self._say(404, b"<Error><Code>NoSuchKey</Code></Error>")
            q = parse_qs(urlparse(self.path).query)
            names = sorted(k for k in kept if k.startswith(q["prefix"][0]))
            at = int(q.get("continuation-token", ["0"])[0])
            more = f"<NextContinuationToken>{at + 2}</NextContinuationToken>" if len(names) > at + 2 else ""
            rows = "".join(f"<Contents><Key>{n}</Key><Size>{len(kept[n])}</Size></Contents>" for n in names[at:at + 2])
            self._say(200, f'<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">{rows}{more}</ListBucketResult>'.encode())

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    for k, v in {"ENDPOINT": f"http://127.0.0.1:{server.server_port}", "BUCKET": "siris", "KEY_ID": "KEY", "SECRET": "SECRET", "PASSPHRASE": PHRASE, "KEEP": "3", "PREFIX": "home"}.items():
        monkeypatch.setenv(f"SIRISOS_OFFSITE_{k}", v)
    yield kept
    server.shutdown()
    server.server_close()


# -- off-site --------------------------------------------------------------------------------------------


@pytest.mark.parametrize("size", [0, 1, offsite.CHUNK, offsite.CHUNK + 5])
def test_encrypting_round_trips_at_every_edge(size):
    plain, sealed, back = bytes(i % 251 for i in range(size)), io.BytesIO(), io.BytesIO()
    offsite.encrypt(io.BytesIO(plain), sealed, PHRASE)
    sealed.seek(0)
    offsite.decrypt(sealed, back, PHRASE)
    assert back.getvalue() == plain


def test_a_wrong_passphrase_a_changed_byte_or_a_cut_file_all_show():
    sealed = io.BytesIO()
    offsite.encrypt(io.BytesIO(b"x" * (offsite.CHUNK + 10)), sealed, PHRASE)
    raw = sealed.getvalue()
    flipped = raw[:50] + bytes([raw[50] ^ 1]) + raw[51:]
    first_chunk_only = raw[:24 + 4 + offsite.CHUNK + 16]
    for data, phrase in ((raw, "another passphrase"), (flipped, PHRASE), (first_chunk_only, PHRASE), (b"nonsense", PHRASE)):
        with pytest.raises(offsite.OffsiteError):
            offsite.decrypt(io.BytesIO(data), io.BytesIO(), phrase)


def test_a_backup_goes_off_site_is_checked_and_comes_back(client, bucket, tmp_path):
    client.post("/api/v1/tasks", json={"title": "Pay the rego"})
    made = client.post("/api/v1/backups").json()
    sent = client.post("/api/v1/backups/offsite/send")
    assert sent.status_code == 200, sent.text
    assert list(bucket) == [f"home/{made['name']}.enc"]
    assert b"rego" not in bucket[f"home/{made['name']}.enc"] and bucket[f"home/{made['name']}.enc"].startswith(offsite.MAGIC)
    checked = client.post("/api/v1/backups/offsite/check").json()
    assert checked["ok"] and checked["files"] >= 1
    status = client.get("/api/v1/backups").json()["offsite"]
    assert status["configured"] and status["sent"] == made["name"] and status["check"]["ok"] and PHRASE not in json.dumps(status)

    (service.backup_dir() / made["name"]).unlink()  # the server's own copy is lost
    assert client.post(f"/api/v1/backups/offsite/{made['name']}.enc/fetch").json() == {"name": made["name"]}
    assert service.check(made["name"])["ok"]
    assert client.post("/api/v1/backups/offsite/sirisos-20200101-000000-nightly.tar.gz.enc/fetch").status_code == 404
    assert not [p for p in service.backup_dir().iterdir() if p.name.startswith(".offsite-")]


def test_the_script_opens_one_without_sirisos(client, bucket, tmp_path):
    json_store.write(tmp_path / "data" / "tasks.json", {"tasks": []})
    made = service.create("manual")
    offsite.send(made["name"])
    alone = tmp_path / f"{made['name']}.enc"
    alone.write_bytes(bucket[f"home/{made['name']}.enc"])
    script = Path(__file__).resolve().parents[3] / "scripts" / "offsite-restore.py"
    wrong = subprocess.run([sys.executable, str(script), str(alone)], input="not it at all\n", capture_output=True, text=True)
    assert wrong.returncode != 0 and "couldn't be decrypted" in wrong.stderr and not (tmp_path / made["name"]).exists()
    subprocess.run([sys.executable, str(script), str(alone)], input=PHRASE + "\n", check=True, capture_output=True, text=True)
    assert service.verify_archive(tmp_path / made["name"])[1] == []


def test_old_ones_are_cleared_and_other_files_left(client, bucket):
    bucket["home/holiday.jpg"] = b"mine"
    for i in range(1, 6):
        bucket[f"home/sirisos-2026010{i}-030000-nightly.tar.gz.enc"] = b"old"
    offsite.send(service.create("manual")["name"])
    names = sorted(bucket)
    assert "home/holiday.jpg" in names and len(names) == 4
    assert "home/sirisos-20260105-030000-nightly.tar.gz.enc" in names and "home/sirisos-20260103-030000-nightly.tar.gz.enc" not in names


def test_a_refusal_is_said_in_plain_words_without_the_secret(client, bucket, monkeypatch):
    monkeypatch.setenv("SIRISOS_OFFSITE_ENDPOINT", "http://127.0.0.1:9")
    r = client.post("/api/v1/backups/offsite/send")
    assert r.status_code == 502 and "SECRET" not in r.text
    assert client.get("/api/v1/backups").json()["offsite"]["error"]
    monkeypatch.setenv("SIRISOS_OFFSITE_ENDPOINT", "http://example.com")
    assert "https" in client.post("/api/v1/backups/offsite/send").json()["detail"]
    monkeypatch.delenv("SIRISOS_OFFSITE_SECRET")
    assert client.post("/api/v1/backups/offsite/send").status_code == 409


# -- the watchdog ----------------------------------------------------------------------------------------


def test_the_watchdog_checks_in_and_never_shows_its_address(monkeypatch, bucket):
    import httpx

    assert watchdog.url() is None and asyncio.run(watchdog.ping()) is False
    monkeypatch.setenv("SIRISOS_WATCHDOG_URL", "https://hc.example/secret-token")
    seen = []
    real = httpx.AsyncClient

    def fake(status):
        return lambda **kw: real(transport=httpx.MockTransport(lambda r: (seen.append(str(r.url)), httpx.Response(status))[1]))

    monkeypatch.setattr(watchdog.httpx, "AsyncClient", fake(200))
    assert asyncio.run(watchdog.ping()) and seen == ["https://hc.example/secret-token"]
    monkeypatch.setattr(watchdog.httpx, "AsyncClient", fake(404))
    with pytest.raises(RuntimeError) as said:
        asyncio.run(watchdog.ping())
    assert "secret-token" not in str(said.value) and "secret-token" not in json.dumps(watchdog.status())


# -- changes ---------------------------------------------------------------------------------------------


def _saves(client, **q):
    return client.get("/api/v1/changes", params=q).json()["saves"]


def test_adding_changing_and_deleting_a_task_all_show_and_undo(client):
    a = client.post("/api/v1/tasks", json={"title": "Pay the rego", "due": None}).json()
    b = client.post("/api/v1/tasks", json={"title": "Mow", "due": None}).json()
    client.patch(f"/api/v1/tasks/sirisos:{a['id']}", json={"title": "Pay the rego today"})
    client.delete(f"/api/v1/tasks/sirisos:{a['id']}")
    saves = _saves(client)
    assert [s["changes"][0]["action"] for s in saves] == ["removed", "changed", "added", "added"]
    assert saves[1]["changes"][0]["detail"] == ["title: Pay the rego → Pay the rego today"] and saves[0]["who"] == "you" and saves[0]["area"] == "Tasks"

    assert client.post(f"/api/v1/changes/{saves[0]['id']}/undo").status_code == 200
    tasks = json_store.read(json_store.data_path("SIRISOS_TASKS_PATH", "tasks.json"), {})["tasks"]
    assert [t["title"] for t in tasks] == ["Pay the rego today", "Mow"]  # back, and in its place
    assert client.post(f"/api/v1/changes/{saves[0]['id']}/undo").status_code == 404  # once is enough
    client.patch(f"/api/v1/tasks/sirisos:{a['id']}", json={"notes": "bring the letter"})
    client.post(f"/api/v1/changes/{saves[1]['id']}/undo")
    t = next(t for t in json_store.read(json_store.data_path("SIRISOS_TASKS_PATH", "tasks.json"), {})["tasks"] if t["id"] == a["id"])
    assert t["title"] == "Pay the rego" and t["notes"] == "bring the letter"  # what changed since is kept
    assert _saves(client)[0]["area"] == "Tasks"  # undoing is a change too
    assert b["id"] in json.dumps(tasks)


def test_changes_can_be_found_by_list_person_and_words(client):
    client.post("/api/v1/tasks", json={"title": "Pay 100% of it", "due": None})
    json_store.write(json_store.data_path("SIRISOS_BINS_PATH", "bins.json"), {"bins": [{"id": "r", "name": "Recycling"}]})
    assert [s["area"] for s in _saves(client, area="Bins")] == ["Bins"]
    assert [s["who"] for s in _saves(client, by="SirisOS")] == ["SirisOS"]
    assert [s["area"] for s in _saves(client, by="me")] == ["Tasks"]
    assert len(_saves(client, q="100%")) == 1 and _saves(client, q="100x") == []
    first = client.get("/api/v1/changes", params={"limit": 1}).json()
    assert first["more"] and len(_saves(client, before=first["more"])) == 1


def test_the_journal_is_listed_without_its_words(client):
    path = json_store.data_path("SIRISOS_MIND_PATH", "mind.json")
    json_store.write(path, {"journal": [{"id": "1", "text": "a hard day"}], "habits": [{"id": "h", "name": "Read"}]})
    text = client.get("/api/v1/changes").text
    assert "hard day" not in text and "Read" in text and "Something private" in text
    assert _saves(client, q="hard day") == []


def test_a_batch_undoes_together_and_one_can_go_alone(client):
    path = json_store.data_path("SIRISOS_GIFTS_PATH", "gifts.json")
    json_store.write(path, {"list": [{"id": n, "name": n} for n in "abcde"]})
    json_store.write(path, {"list": [{"id": "c", "name": "c"}]})
    whole = _saves(client)[0]
    assert whole["total"] == 4
    client.post(f"/api/v1/changes/{whole['changes'][0]['id']}/undo")
    assert [i["id"] for i in json_store.read(path, {})["list"]] == ["a", "c"]
    client.post(f"/api/v1/changes/{whole['id']}/undo")
    assert [i["id"] for i in json_store.read(path, {})["list"]] == list("abcde")


def test_keys_are_never_kept(client):
    json_store.write(json_store.data_path("SIRISOS_PASSKEYS_PATH", "passkeys.json"), {"keys": [{"id": "k"}]})
    assert _saves(client) == []


def test_a_restore_keeps_the_changes(client):
    client.post("/api/v1/tasks", json={"title": "One", "due": None})
    made = client.post("/api/v1/backups").json()
    changes.settle()
    client.post("/api/v1/tasks", json={"title": "Two", "due": None})
    client.post(f"/api/v1/backups/{made['name']}/restore", json={"confirm": "restore"})
    assert len(_saves(client)) == 2


# -- speed -----------------------------------------------------------------------------------------------


def test_requests_screens_and_errors_are_counted(client):
    client.get("/api/v1/tasks/nothing-here-get")
    client.post("/api/v1/tasks", json={"title": "x"})
    client.delete("/api/v1/tasks/some-private-name")
    client.post("/api/v1/speed/report", json={"screens": [{"screen": "/budget", "ms": 1800}, {"screen": "/budget", "ms": 2200}],
                                              "errors": [{"screen": "/gym", "what": "TypeError: x is undefined"}, {"screen": "/gym", "what": "TypeError: x is undefined"}]})
    body = client.get("/api/v1/speed").json()
    assert body["screens"][0]["name"] == "/budget" and body["screens"][0]["average_ms"] == 2000 and body["screens"][0]["slow_ms"] == 2200
    assert body["errors"][0]["n"] == 2 and body["errors"][0]["on"] == "screen" and body["requests"] >= 3
    speed.flush()
    kept = json_store.data_path("SIRISOS_SPEED_PATH", "speed.json").read_text()
    assert "DELETE /api/v1/tasks/{task_id}" in kept and "some-private-name" not in kept
    assert client.post("/api/v1/speed/report", json={"screens": [{"screen": "/projects/Some Name?x=1", "ms": 5}]}).status_code == 422


def test_a_crash_is_an_error_on_the_page(client, monkeypatch):
    from app.tasks import store

    monkeypatch.setattr(store, "load", lambda: 1 / 0)
    assert client.post("/api/v1/tasks", json={"title": "x"}).status_code == 500
    e = client.get("/api/v1/speed").json()["errors"][0]
    assert e["what"] == "ZeroDivisionError" and e["where"] == "POST /api/v1/tasks"
