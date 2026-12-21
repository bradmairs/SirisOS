"""An encrypted copy of each nightly backup outside the house (12.64).

A backup on the server or the NAS doesn't survive a fire, a theft or a bad power surge. With SIRISOS_OFFSITE_* set, each
nightly backup is encrypted here and sent to S3-style storage (Backblaze B2, Cloudflare R2, Wasabi, AWS S3). The
newest SIRISOS_OFFSITE_KEEP are kept there. Once a week the newest is brought back, decrypted and checked file by file,
the way a real restore would need it.

**The passphrase never leaves the server**, and the storage only ever holds encrypted files. Without the passphrase
they can't be opened by anyone, Brad included: keep it somewhere that isn't the server (a password manager).

**If the server is gone**: `scripts/offsite-restore.py` needs only Python, the `cryptography` package, the file and
the passphrase.

File format: b"SIRISBK1", a 16-byte salt, then chunks of AES-256-GCM: a 4-byte length (its top bit marks the last
chunk) and the ciphertext. The key is scrypt(passphrase, salt); the nonce is the chunk's number; the length word is
authenticated, so chunks can't be cut off, reordered or joined up without it showing.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import re
import struct
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, BinaryIO, Iterator
from urllib.parse import quote, urlparse
from xml.etree import ElementTree

import httpx
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

logger = logging.getLogger(__name__)

MAGIC = b"SIRISBK1"
CHUNK = 4 * 1024 * 1024
LAST = 0x80000000
SUFFIX = ".enc"
STATE_FILE = ".offsite.json"
CHECK_EVERY_DAYS = 7
STALE_HOURS = 48
MIN_PASSPHRASE = 12
SETTINGS = ("SIRISOS_OFFSITE_ENDPOINT", "SIRISOS_OFFSITE_BUCKET", "SIRISOS_OFFSITE_KEY_ID", "SIRISOS_OFFSITE_SECRET", "SIRISOS_OFFSITE_PASSPHRASE")
NAME = re.compile(r"^sirisos-\d{8}-\d{6}-(?:nightly|manual|before-restore)\.tar\.gz\.enc$")


class OffsiteError(Exception):
    """Something Brad can act on, in plain words."""


# -- settings --------------------------------------------------------------------------------------------


def _get(name: str) -> str:
    return os.getenv(name, "").strip()


def missing() -> list[str]:
    return [s for s in SETTINGS if not _get(s)]


def configured() -> bool:
    return not missing()


def _keep() -> int:
    try:
        return max(3, min(365, int(_get("SIRISOS_OFFSITE_KEEP") or 30)))
    except ValueError:
        return 30


def _prefix() -> str:
    raw = _get("SIRISOS_OFFSITE_PREFIX").strip("/")
    return f"{raw}/" if raw else ""


def _passphrase() -> str:
    phrase = os.getenv("SIRISOS_OFFSITE_PASSPHRASE", "")
    if len(phrase) < MIN_PASSPHRASE:
        raise OffsiteError(f"SIRISOS_OFFSITE_PASSPHRASE needs at least {MIN_PASSPHRASE} characters.")
    return phrase


# -- encryption ------------------------------------------------------------------------------------------


def _key(passphrase: str, salt: bytes) -> bytes:
    return Scrypt(salt=salt, length=32, n=2**15, r=8, p=1).derive(passphrase.encode())


def _nonce(i: int) -> bytes:
    return i.to_bytes(12, "big")


def encrypt(source: BinaryIO, out: BinaryIO, passphrase: str) -> None:
    salt = os.urandom(16)
    aes = AESGCM(_key(passphrase, salt))
    out.write(MAGIC + salt)
    i, chunk = 0, source.read(CHUNK)
    while True:
        following = source.read(CHUNK)
        head = struct.pack(">I", (len(chunk) + 16) | (0 if following else LAST))
        out.write(head + aes.encrypt(_nonce(i), chunk, head))
        if not following:
            return
        i, chunk = i + 1, following


def decrypt(source: BinaryIO, out: BinaryIO, passphrase: str) -> None:
    if source.read(len(MAGIC)) != MAGIC:
        raise OffsiteError("That isn't a SirisOS off-site backup.")
    aes = AESGCM(_key(passphrase, source.read(16)))
    i = 0
    while True:
        head = source.read(4)
        if len(head) < 4:
            raise OffsiteError("The backup is cut short.")
        (word,) = struct.unpack(">I", head)
        size = word & ~LAST
        if size > CHUNK + 16:
            raise OffsiteError("The backup is damaged.")
        try:
            out.write(aes.decrypt(_nonce(i), source.read(size), head))
        except InvalidTag:
            raise OffsiteError("It couldn't be decrypted: the passphrase is different, or the file is damaged.") from None
        if word & LAST:
            return
        i += 1


# -- S3 (signature version 4) ----------------------------------------------------------------------------


class Storage:
    """The four requests this needs, signed; so no AWS library."""

    def __init__(self) -> None:
        raw = _get("SIRISOS_OFFSITE_ENDPOINT")
        url = urlparse(raw if "://" in raw else f"https://{raw}")
        if url.scheme != "https" and url.hostname not in ("127.0.0.1", "localhost"):
            raise OffsiteError("SIRISOS_OFFSITE_ENDPOINT must be an https address.")
        self.base = f"{url.scheme}://{url.netloc}"
        self.host = url.netloc
        self.bucket = _get("SIRISOS_OFFSITE_BUCKET")
        self.key_id, self.secret = _get("SIRISOS_OFFSITE_KEY_ID"), _get("SIRISOS_OFFSITE_SECRET")
        guessed = re.search(r"s3[.-]([a-z0-9-]+)\.(?:backblazeb2|amazonaws|wasabisys)\.com$", self.host)
        self.region = _get("SIRISOS_OFFSITE_REGION") or (guessed.group(1) if guessed else "auto" if self.host.endswith(".r2.cloudflarestorage.com") else "us-east-1")

    def _signed(self, method: str, key: str, query: dict[str, str]) -> tuple[str, dict[str, str]]:
        now = datetime.now(timezone.utc)
        stamp, day = now.strftime("%Y%m%dT%H%M%SZ"), now.strftime("%Y%m%d")
        path = "/" + quote(f"{self.bucket}/{key}" if key else self.bucket, safe="/-_.~")
        qs = "&".join(f"{quote(k, safe='-_.~')}={quote(v, safe='-_.~')}" for k, v in sorted(query.items()))
        headers = {"host": self.host, "x-amz-content-sha256": "UNSIGNED-PAYLOAD", "x-amz-date": stamp}
        names = ";".join(sorted(headers))
        canonical = "\n".join([method, path, qs, "".join(f"{k}:{headers[k]}\n" for k in sorted(headers)), names, "UNSIGNED-PAYLOAD"])
        scope = f"{day}/{self.region}/s3/aws4_request"
        to_sign = "\n".join(["AWS4-HMAC-SHA256", stamp, scope, hashlib.sha256(canonical.encode()).hexdigest()])
        k = f"AWS4{self.secret}".encode()
        for part in (day, self.region, "s3", "aws4_request"):
            k = hmac.new(k, part.encode(), hashlib.sha256).digest()
        signature = hmac.new(k, to_sign.encode(), hashlib.sha256).hexdigest()
        headers["authorization"] = f"AWS4-HMAC-SHA256 Credential={self.key_id}/{scope}, SignedHeaders={names}, Signature={signature}"
        return f"{self.base}{path}" + (f"?{qs}" if qs else ""), headers

    @staticmethod
    def _check(r: httpx.Response) -> None:
        if r.status_code < 300:
            return
        code = re.search(r"<Code>([^<]{1,60})</Code>", r.text or "")
        said = {403: "the storage refused the key (check SIRISOS_OFFSITE_KEY_ID, _SECRET and _REGION)", 404: "there's no such bucket or file"}.get(r.status_code, "the storage answered with an error")
        raise OffsiteError(f"{said[0].upper()}{said[1:]}: HTTP {r.status_code}{f' {code.group(1)}' if code else ''}.")

    def _client(self) -> httpx.Client:
        return httpx.Client(timeout=httpx.Timeout(60, read=300, write=300))

    def put(self, key: str, path: Path) -> None:
        url, headers = self._signed("PUT", key, {})

        def body() -> Iterator[bytes]:
            with path.open("rb") as f:
                while part := f.read(1024 * 1024):
                    yield part

        with self._client() as c:
            self._check(c.put(url, headers={**headers, "content-length": str(path.stat().st_size)}, content=body()))

    def get(self, key: str, path: Path) -> None:
        url, headers = self._signed("GET", key, {})
        with self._client() as c, c.stream("GET", url, headers=headers) as r:
            if r.status_code >= 300:
                r.read()
                self._check(r)
            with path.open("wb") as f:
                for part in r.iter_bytes(1024 * 1024):
                    f.write(part)

    def delete(self, key: str) -> None:
        url, headers = self._signed("DELETE", key, {})
        with self._client() as c:
            self._check(c.delete(url, headers=headers))

    def list(self, prefix: str) -> list[dict[str, Any]]:
        out, token = [], None
        with self._client() as c:
            while True:
                query = {"list-type": "2", "prefix": prefix, **({"continuation-token": token} if token else {})}
                url, headers = self._signed("GET", "", query)
                r = c.get(url, headers=headers)
                self._check(r)
                root = ElementTree.fromstring(r.content)
                ns = root.tag.partition("}")[0] + "}" if root.tag.startswith("{") else ""
                for item in root.iter(f"{ns}Contents"):
                    out.append({"key": item.findtext(f"{ns}Key") or "", "bytes": int(item.findtext(f"{ns}Size") or 0)})
                token = root.findtext(f"{ns}NextContinuationToken")
                if not token:
                    return out


# -- what the rest of SirisOS uses -----------------------------------------------------------------------


def _state_path() -> Path:
    from app.backup import service

    return service.backup_dir() / STATE_FILE


def state() -> dict[str, Any]:
    try:
        return json.loads(_state_path().read_text())
    except (OSError, ValueError):
        return {}


def _note(**changes: Any) -> None:
    try:
        _state_path().write_text(json.dumps({**state(), **changes}))
    except OSError:
        pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def listing() -> list[dict[str, Any]]:
    """What's in the storage, newest first."""
    found = [{"name": i["key"][len(_prefix()):], "bytes": i["bytes"]} for i in Storage().list(_prefix() + "sirisos-")]
    return sorted((f for f in found if NAME.match(f["name"])), key=lambda f: f["name"], reverse=True)


def send(name: str) -> dict[str, Any]:
    """Encrypt backup `name`, send it, and clear old ones. Raises OffsiteError with what went wrong."""
    from app.backup import service

    source = service.path_of(name)
    try:
        phrase, storage = _passphrase(), Storage()
        with tempfile.TemporaryDirectory(dir=service.backup_dir(), prefix=".offsite-") as folder:
            sealed = Path(folder) / "sealed"
            with source.open("rb") as plain, sealed.open("wb") as out:
                encrypt(plain, out, phrase)
            storage.put(f"{_prefix()}{name}{SUFFIX}", sealed)
            size = sealed.stat().st_size
        for old in listing()[_keep():]:
            storage.delete(f"{_prefix()}{old['name']}")
    except (OffsiteError, httpx.HTTPError, OSError, ElementTree.ParseError) as exc:
        said = str(exc) if isinstance(exc, OffsiteError) else f"{type(exc).__name__}: {exc}"
        _note(error=said[:300], error_at=_now())
        raise OffsiteError(said) from exc
    _note(sent=name, sent_at=_now(), bytes=size, error=None, error_at=None)
    return {"sent": name, "bytes": size}


def fetch(name: str) -> dict[str, Any]:
    """Bring one back, decrypted, into the backups folder, where it can be restored like any other."""
    from app.backup import service

    known = next((f["name"] for f in listing() if f["name"] == name), None)
    if known is None:
        raise FileNotFoundError(name)
    plain = known[: -len(SUFFIX)]
    with tempfile.TemporaryDirectory(dir=service.backup_dir(), prefix=".offsite-") as folder:
        sealed, opened = Path(folder) / "sealed", Path(folder) / "opened"
        Storage().get(f"{_prefix()}{known}", sealed)
        with sealed.open("rb") as src, opened.open("wb") as out:
            decrypt(src, out, _passphrase())
        opened.replace(service.backup_dir() / plain)
    return {"name": plain}


def check() -> dict[str, Any]:
    """Bring the newest back and check every file in it, without touching any data."""
    from app.backup import service

    result: dict[str, Any] = {"at": _now(), "name": None, "ok": False, "files": 0, "problems": []}
    try:
        found = listing()
        if not found:
            raise OffsiteError("There's nothing in the storage yet.")
        result["name"] = found[0]["name"]
        with tempfile.TemporaryDirectory(dir=service.backup_dir(), prefix=".offsite-") as folder:
            sealed, opened = Path(folder) / "sealed", Path(folder) / "opened"
            Storage().get(f"{_prefix()}{found[0]['name']}", sealed)
            with sealed.open("rb") as src, opened.open("wb") as out:
                decrypt(src, out, _passphrase())
            result["files"], result["problems"] = service.verify_archive(opened)
    except (OffsiteError, httpx.HTTPError, OSError, ElementTree.ParseError) as exc:
        result["problems"] = [str(exc) if isinstance(exc, OffsiteError) else f"{type(exc).__name__}: {exc}"]
    result["ok"] = not result["problems"]
    _note(check=result)
    return result


def check_due(now: datetime | None = None) -> bool:
    s = state()
    if not s.get("sent"):
        return False
    last = (s.get("check") or {}).get("at")
    return not last or datetime.fromisoformat(last) < (now or datetime.now(timezone.utc)) - timedelta(days=CHECK_EVERY_DAYS)


def status(now: datetime | None = None) -> dict[str, Any]:
    s, lacking = state(), missing()
    sent = s.get("sent_at")
    stale = bool(sent) and datetime.fromisoformat(sent) < (now or datetime.now(timezone.utc)) - timedelta(hours=STALE_HOURS)
    return {"configured": not lacking, "missing": lacking if len(lacking) < len(SETTINGS) else [], "sent": s.get("sent"), "sent_at": sent,
            "bytes": s.get("bytes"), "error": s.get("error"), "stale": stale, "check": s.get("check"), "keep": _keep()}
