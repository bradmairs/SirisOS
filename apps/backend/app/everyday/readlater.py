"""Read later (12.18): a bookmark on the brief's stories.

- **Save a story** from the brief (the bookmark on each one). SirisOS reads the story's page and SirisAI's model writes
  a three-line summary of it. When the page can't be read (a paywall, or Google News's link that only a browser can
  follow) it says so rather than guess from the headline.
- **Saturday morning**, from 8am, a digest: what's saved and unread, each with its summary, with **Read aloud** in the
  app.
- **Unread ones clear after a fortnight**; read ones are kept 30 days. Kept in read-later.json.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from typing import Any

import httpx

from app.everyday.common import llm, now_iso, page_text, short_id
from app.services import json_store

UNREAD_DAYS = 14
READ_DAYS = 30
DIGEST_HOUR = 8
MAX_ITEMS = 100
SUMMARY_TRIES = 3


def _path():
    return json_store.data_path("SIRISOS_READ_LATER_PATH", "read-later.json")


def _load() -> dict[str, Any]:
    doc = json_store.read(_path(), {}) or {}
    doc.setdefault("items", [])
    doc.setdefault("digests", [])
    return doc


def _age_days(item: dict[str, Any], key: str, today: date) -> int:
    try:
        return (today - datetime.fromisoformat(item[key]).date()).days
    except (KeyError, TypeError, ValueError):
        return 0


def _today() -> date:
    """The day by the same clock the stamps use (12.47: a test on a fixed day cleared its own stories once the real
    date was a fortnight on)."""
    return datetime.fromisoformat(now_iso()).date()


def tidy(doc: dict[str, Any], today: date) -> dict[str, Any]:
    keep = []
    for i in doc["items"]:
        if i.get("read_at"):
            if _age_days(i, "read_at", today) <= READ_DAYS:
                keep.append(i)
        elif _age_days(i, "added", today) < UNREAD_DAYS:
            keep.append(i)
    doc["items"] = keep[-MAX_ITEMS:]
    return doc


def items(today: date | None = None) -> dict[str, Any]:
    today = today or date.today()
    doc = tidy(_load(), today)
    out = []
    for i in doc["items"]:
        left = UNREAD_DAYS - _age_days(i, "added", today)
        out.append({**i, "clears_in_days": None if i.get("read_at") else max(0, left)})
    unread = [i for i in out if not i.get("read_at")]
    # Unread first (newest first), then read.
    unread.sort(key=lambda x: x.get("added") or "", reverse=True)
    read = sorted((i for i in out if i.get("read_at")), key=lambda x: x.get("read_at") or "", reverse=True)
    return {"items": unread + read, "unread": len(unread)}


def _attr(html_text: str, name: str) -> str | None:
    at = html_text.find(f'{name}="')
    if at < 0:
        return None
    start = at + len(name) + 2
    end = html_text.find('"', start)
    return html_text[start:end] if end > start else None


async def publisher_url(client: httpx.AsyncClient, url: str) -> str:
    """A Google News link (news.google.com/rss/articles/<id>) only leads to the story in a browser, by script. Its page
    carries a signature that Google's own decode call takes, and that gives the publisher's link. Anything else, or
    any failure, gives the link back unchanged."""
    parsed = httpx.URL(url)
    if parsed.host != "news.google.com" or "/articles/" not in parsed.path:
        return url
    art = parsed.path.rsplit("/", 1)[-1]
    try:
        page = await client.get(f"https://news.google.com/articles/{art}")
        sg, ts = _attr(page.text, "data-n-a-sg"), _attr(page.text, "data-n-a-ts")
        if not (sg and ts and ts.isdigit()):
            return url
        inner = json.dumps(["garturlreq", [["X", "X", ["X", "X"], None, None, 1, 1, "US:en", None, 1, None, None, None, None, None, 0, 1],
                                           "X", "X", 1, [1, 1, 1], 1, 1, None, 0, 0, None, 0], art, int(ts), sg])
        r = await client.post("https://news.google.com/_/DotsSplashUi/data/batchexecute",
                              data={"f.req": json.dumps([[["Fbv4je", inner, None, "generic"]]])},
                              headers={"Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"})
        body = r.text.split("\n\n", 1)[1] if "\n\n" in r.text else r.text
        found = json.loads(json.loads(body)[0][2])[1]
        return found if isinstance(found, str) and found.startswith(("http://", "https://")) else url
    except (httpx.HTTPError, ValueError, IndexError, TypeError, KeyError):
        return url


async def fetch_text(url: str) -> str:
    try:
        async with httpx.AsyncClient(timeout=12.0, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0 (SirisOS read later)"}) as client:
            url = await publisher_url(client, url)
            r = await client.get(url)
        if r.status_code >= 400 or "html" not in r.headers.get("content-type", "html"):
            return ""
        return page_text(r.text)
    except (httpx.HTTPError, ValueError):
        return ""


def _three_lines(text: str) -> str:
    lines = [ln.strip(" -•*\t") for ln in text.splitlines() if ln.strip(" -•*\t")]
    return "\n".join(lines[:3])


async def summarise(hub: Any, item: dict[str, Any]) -> dict[str, Any]:
    text = await fetch_text(item["url"])
    item["tries"] = int(item.get("tries") or 0) + 1
    if len(text) < 200:
        item["summary"] = None
        item["no_summary"] = "The story's page couldn't be read here (a paywall, or a link only a browser can follow)."
        return item
    answer = await llm(hub, "Summarise this news story in exactly three short lines, one fact each, plain text, no bullets "
                            "or preamble. Use only what the story says.\n\n"
                            f"Headline: {item['title']}\n\nStory:\n{text}", "read-later-summary")
    if answer:
        item["summary"] = _three_lines(answer)
        item.pop("no_summary", None)
    else:
        item["no_summary"] = "SirisAI's model didn't answer; it tries again later."
    return item


async def add(hub: Any, story: dict[str, Any]) -> dict[str, Any]:
    url = str(story.get("url") or "")
    if not url.startswith(("http://", "https://")):
        raise ValueError("That story has no link.")
    doc = tidy(_load(), _today())
    sid = short_id(url)
    found = next((i for i in doc["items"] if i["id"] == sid), None)
    if found:
        found.pop("read_at", None)
        json_store.write(_path(), doc)
        return found
    item = {"id": sid, "url": url, "title": str(story.get("title") or url)[:300], "source": str(story.get("source") or "")[:80],
            "topic": str(story.get("topic") or "")[:40], "added": now_iso(), "summary": None}
    item = await summarise(hub, item)
    doc = _load()
    doc["items"].append(item)
    json_store.write(_path(), tidy(doc, _today()))
    return item


def mark(item_id: str, read: bool = True) -> dict[str, Any]:
    doc = _load()
    found = next((i for i in doc["items"] if i["id"] == item_id), None)
    if found is None:
        raise KeyError("That story's gone already.")
    if read:
        found["read_at"] = now_iso()
    else:
        found.pop("read_at", None)
    json_store.write(_path(), doc)
    return found


def remove(item_id: str) -> None:
    doc = _load()
    doc["items"] = [i for i in doc["items"] if i["id"] != item_id]
    json_store.write(_path(), doc)


def saved_urls() -> list[str]:
    return [i["url"] for i in _load()["items"] if not i.get("read_at")]


async def retry_summaries(hub: Any, limit: int = 2) -> int:
    doc = _load()
    todo = [i for i in doc["items"] if not i.get("summary") and not i.get("read_at") and int(i.get("tries") or 0) < SUMMARY_TRIES]
    for i in todo[:limit]:
        await summarise(hub, i)
    if todo:
        json_store.write(_path(), doc)
    return len(todo[:limit])


async def push_messages(hub: Any, local: datetime) -> list[dict[str, Any]]:
    await retry_summaries(hub)
    if local.weekday() != 5 or local.hour < DIGEST_HOUR:
        return []
    day = local.date().isoformat()
    doc = _load()
    if day in doc["digests"]:
        return []
    unread = items(local.date())["items"]
    unread = [i for i in unread if not i.get("read_at")]
    doc = _load()
    doc["digests"] = [*doc["digests"], day][-20:]
    json_store.write(_path(), doc)
    if not unread:
        return []
    from app.push.notifier import message

    n = len(unread)
    return [message(f"read-later:{day}", "brief", f"Read later: {n} stor{'y' if n == 1 else 'ies'} saved",
                    f"{unread[0]['title']}" + (f" and {n - 1} more" if n > 1 else "") + ". Summaries ready to read or hear.",
                    "/brief?view=read-later")]


