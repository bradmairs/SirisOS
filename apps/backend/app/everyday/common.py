"""Shared helpers for 12.18's everyday features."""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from html.parser import HTMLParser
from typing import Any

from app import quiet
from app.hub import sirisai_api


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def short_id(text: str) -> str:
    return hashlib.sha1(text.encode()).hexdigest()[:12]


async def llm(hub: Any, prompt: str, task: str, timeout: float = 45.0) -> str | None:
    """SirisAI's local model; None when it isn't there."""
    try:
        out = await sirisai_api.post(hub, "/siris/hub/v1/llm/complete", json={"prompt": prompt, "task": task, "role": "fast"}, timeout=timeout)
    except sirisai_api.SirisAIError:
        return None
    text = str((out or {}).get("text") or "").strip()
    return text or None


class _Text(HTMLParser):
    """The paragraphs of a page, without scripts, styles or navigation."""

    SKIP = {"script", "style", "nav", "header", "footer", "aside", "form", "noscript"}

    def __init__(self) -> None:
        super().__init__()
        self.depth = 0
        self.in_p = False
        self.parts: list[str] = []
        self.title = ""
        self._title = False

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if tag in self.SKIP:
            self.depth += 1
        elif tag == "p":
            self.in_p = True
            self.parts.append("")
        elif tag == "title":
            self._title = True

    def handle_endtag(self, tag: str) -> None:
        if tag in self.SKIP and self.depth:
            self.depth -= 1
        elif tag == "p":
            self.in_p = False
        elif tag == "title":
            self._title = False

    def handle_data(self, data: str) -> None:
        if self._title:
            self.title += data
        if self.in_p and not self.depth and self.parts:
            self.parts[-1] += data


def page_text(html_text: str, limit: int = 6000) -> str:
    p = _Text()
    try:
        p.feed(html_text)
    except Exception:  # noqa: BLE001 - a broken page reads as nothing
        quiet.note()
        return ""
    paras = [" ".join(x.split()) for x in p.parts]
    return "\n".join(x for x in paras if len(x) > 40)[:limit]
