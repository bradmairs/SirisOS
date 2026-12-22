"""What's new after an update (NEXT_VERSION): a short card on Home for the versions that arrived since you last looked.

The release notes travel inside the app (docs/releases, copied into the image), so it needs no internet. The version you
last pressed "Got it" on is kept in whats-new.json, for every device. The first time, only the running version shows.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from app.main import API_VERSION
from app.services import json_store

MAX_VERSIONS = 40
_NAME = re.compile(r"^\d+\.\d+\.\d+$")


def _path() -> Path:
    return json_store.data_path("SIRISOS_WHATS_NEW_PATH", "whats-new.json")


def notes_dir() -> Path:
    set_ = os.getenv("SIRISOS_RELEASE_NOTES_DIR", "").strip()
    if set_:
        return Path(set_)
    inside = Path(__file__).resolve().parents[1] / "releases"
    if inside.is_dir():
        return inside
    up = Path(__file__).resolve().parents  # a checkout: docs/releases beside apps/
    return up[4] / "docs" / "releases" if len(up) > 4 else inside


def _key(version: str) -> tuple[int, ...]:
    return tuple(int(p) for p in version.split("."))


def read(text: str) -> dict[str, Any]:
    """The headline and what each point is called, from a release note. "For the record" is for the record."""
    text = re.split(r"^\*\*For the record\*\*\s*$", text, maxsplit=1, flags=re.M)[0]
    body = [line for line in text.splitlines() if line.strip() and not line.startswith(("#", "kind:", "_Was "))]
    first = next((line for line in body if not line.lstrip().startswith("- ")), "")
    points = []
    for line in body:
        m = re.match(r"- \*\*(.+?)\*\*", line)
        if m:
            points.append(m.group(1).rstrip(".:,"))
    return {"headline": re.sub(r"\*\*|`|\[\[|\]\]", "", first).strip(), "points": points[:8]}


def _version(value: Any) -> str | None:
    return value if isinstance(value, str) and _NAME.match(value) else None


def whats_new() -> dict[str, Any]:
    seen = _version((json_store.read(_path(), {}) or {}).get("seen"))
    here = notes_dir()
    versions = []
    if here.is_dir() and _NAME.match(API_VERSION):
        found = [p.stem for p in here.glob("*.md") if _NAME.match(p.stem)]
        versions = sorted((v for v in found if _key(v) <= _key(API_VERSION) and (_key(v) > _key(seen) if seen else v == API_VERSION)),
                          key=_key, reverse=True)
    items = []
    for v in versions[:MAX_VERSIONS]:
        note = read((here / f"{v}.md").read_text(encoding="utf-8", errors="replace"))
        if note["headline"]:
            items.append({"version": v, **note})
    return {"version": API_VERSION, "since": seen, "items": items}


def mark_seen() -> dict[str, Any]:
    json_store.write(_path(), {"seen": API_VERSION})
    return whats_new()
