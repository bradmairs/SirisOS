"""What to watch, play or read (12.14): the weekend's picks.

- **Watch**: from SirisAI's watch list (Plex on deck and new, Sonarr episodes, Radarr films for the week), the ones
  that match your interests first (Marvel, DC and games, as in the brief's seventh topic).
- **Play**: this week's game releases, from Google News. Releases only, no sales: Siris's Decision Log has "Stop
  impulse buying PC games" (24 Oct 2026), so SirisOS doesn't go looking for deals.
- **Read**: new Marvel and DC comics, from Google News.

A Home card from Friday 4pm to the end of Sunday, and a notification on Friday at 5pm.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any
from urllib.parse import quote_plus

from app import quiet
from app.hub import sirisai_api
from app.services import json_store

INTERESTS = re.compile(r"marvel|avengers|x-men|spider|wolverine|deadpool|thor|loki|daredevil|batman|superman|wonder woman|\bdc\b|justice league|"
                       r"joker|green lantern|peacemaker|flash|aquaman|game|zelda|mario|halo|god of war|the last of us|fallout", re.I)
QUERIES = {
    "play": 'new video game releases this week OR "out now" PS5 OR Xbox OR Switch OR PC',
    "read": '"Marvel Comics" OR "DC Comics" new comics this week',
}


def _rss(query: str, days: int = 7) -> str:
    return f"https://news.google.com/rss/search?q={quote_plus(query + f' when:{days}d')}&hl=en-AU&gl=AU&ceid=AU:en"


def _matches(text: str) -> bool:
    return bool(INTERESTS.search(text or ""))


def watch_picks(body: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for e in body.get("episodes") or []:
        title = e.get("series") or ""
        out.append({"kind": "episode", "title": f"{title}: {e.get('episode') or ''}".strip(": "), "when": (e.get("air_date") or "")[:10],
                    "why": "a new episode", "match": _matches(title)})
    for m in body.get("movies") or []:
        out.append({"kind": "film", "title": m.get("title") or "", "when": m.get("release"), "why": f"out {m.get('kind') or ''}".strip(),
                    "match": _matches(m.get("title") or "")})
    for m in body.get("new_unwatched") or []:
        title = m.get("show") or m.get("title") or ""
        out.append({"kind": "plex", "title": title, "when": None, "why": "new on Plex", "match": _matches(f"{title} {' '.join(m.get('genres') or [])}")})
    for m in (body.get("on_deck") or [])[:3]:
        out.append({"kind": "plex", "title": m.get("show") or m.get("title") or "", "when": None, "why": "carry on watching", "match": False})
    seen: set[str] = set()
    ranked = sorted(out, key=lambda x: (not x["match"], x["kind"] != "plex" and not x["when"], x["when"] or "9999"))
    return [x for x in ranked if x["title"] and not (x["title"] in seen or seen.add(x["title"]))][:8]


async def _news(kind: str) -> list[dict[str, Any]]:
    from app.brief import news
    from app.hub.service import shared_client

    try:
        r = await shared_client().get(_rss(QUERIES[kind]), timeout=10.0)
        stories = news.parse_feed(r.text, kind) if r.status_code == 200 else []
    except Exception:  # noqa: BLE001 - picks without news are still picks
        quiet.note()
        return []
    picked = sorted(stories, key=lambda s: not _matches(s.title))
    return [{"title": s.title, "url": s.url, "source": s.source} for s in picked[:5]]


async def picks(hub: Any) -> dict[str, Any]:
    try:
        body = await sirisai_api.get(hub, "/siris/hub/v1/watch", params={"days": 7}, timeout=15.0) or {}
    except sirisai_api.SirisAIError:
        body = {}
    if body.get("guest_mode"):
        return {"watch": [], "play": [], "read": [], "guest_mode": True}
    play = await _news("play")
    read = await _news("read")
    return {"watch": watch_picks(body), "play": play, "read": read}


def show(local: datetime) -> bool:
    """Friday from 4pm to the end of Sunday."""
    return (local.weekday() == 4 and local.hour >= 16) or local.weekday() in (5, 6)


def _push_path():
    return json_store.data_path("SIRISOS_PICKS_PATH", "picks.json")


async def push_messages(hub: Any, local: datetime) -> list[dict[str, Any]]:
    if local.weekday() != 4 or local.hour < 17:
        return []
    key = local.date().isoformat()
    if (json_store.read(_push_path(), {}) or {}).get("last") == key:
        return []
    p = await picks(hub)
    json_store.write(_push_path(), {"last": key})
    first = next((w for w in p["watch"] if w["match"]), (p["watch"] or [None])[0])
    if not first and not p["play"]:
        return []
    from app.push.notifier import message

    bits = [f"Watch: {first['title']}" if first else "", f"Play: {p['play'][0]['title'][:60]}" if p["play"] else ""]
    return [message(f"picks:{key}", "brief", "This weekend", ". ".join(b for b in bits if b), "/?view=picks")]

