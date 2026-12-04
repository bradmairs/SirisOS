"""News for the daily brief: stories on what Brad cares about, taken from his
Siris rather than a fixed list.

Interests come from two notes in the vault:

- "Daily Briefing Preferences": its "Topics, in order" list becomes one news
  query per topic, with earlier topics weighted higher. Edit the note and the
  brief follows.
- "Brad Mairs": the [[linked]] interests and recent topics give a vocabulary
  for ranking stories. A story mentioning Home Assistant, Ollama or the
  Goulburn Valley ranks above a generic one in the same topic.

12.12, more yours:

- A topic can search several things, mixed evenly in what's shown: "Gaming, Marvel, DC and celebrities" searches
  games, Marvel, DC and celebrity news separately, so one doesn't crowd out the rest.
- Each topic's search adds a few specifics from the notes its line links to in Siris (the apps in your Home Lab
  note, the games in Video Games), and those words rank stories higher too.
- Stories you open in the brief are remembered (their topic, source and the interests they matched), and similar
  ones rank higher from then on. Kept in news-learn.json (SIRISOS_NEWS_LEARN_PATH).

Stories come from public RSS: Google News search per topic (Australian
edition, last day only), and ABC News Australia for top national stories.
No API keys. Each fetch is bounded (size and time) and parsed defensively,
and results are cached for 30 minutes.
"""

from __future__ import annotations

import asyncio
import email.utils
import html
import logging
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable
from urllib.parse import quote_plus

import httpx

logger = logging.getLogger(__name__)

PREFERENCES_NOTE = "Daily Briefing Preferences"
OWNER_NOTE = "Brad Mairs"
MAX_FEED_BYTES = 2_000_000
CACHE_SECONDS = 30 * 60
STORIES_PER_TOPIC = 3
TOP_STORIES_FEED = "https://www.abc.net.au/news/feed/2942460/rss.xml"

# Used when the vault isn't reachable or has no preferences note yet.
DEFAULT_TOPICS = [
    "AI and emerging technology",
    "Self-hosting and home lab",
    "Civil engineering and infrastructure",
    "Australian and Melbourne news",
    "Science and space",
    "Gaming, Marvel, DC and celebrities",
]

# Turn a topic as Brad wrote it into a search that finds news, not essays.
QUERY_HINTS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bai\b|artificial intelligence|emerging tech", re.I), '"artificial intelligence" OR "AI model" OR OpenAI OR Anthropic OR "new AI"'),
    (re.compile(r"self-?host|home ?lab", re.I), 'self-hosted OR homelab OR "Home Assistant" OR Docker OR "open source" software'),
    (re.compile(r"civil engineering|infrastructure", re.I), 'infrastructure project Australia OR "civil engineering" OR "water infrastructure" Victoria'),
    (re.compile(r"australian|melbourne news", re.I), "Melbourne OR Victoria news"),
    (re.compile(r"science|space", re.I), "space OR NASA OR science discovery"),
    (re.compile(r"melbourne events|events worth", re.I), "Melbourne events this week OR weekend"),
]

# 12.12: topics that search several things separately, mixed evenly (label, query).
MULTI_HINTS: list[tuple[re.Pattern[str], list[tuple[str, str]]]] = [
    (re.compile(r"gaming|video games|marvel|\bdc\b|celebrit", re.I), [
        ("Games", 'PS5 OR PlayStation OR "video game" OR Xbox OR Nintendo OR Steam game'),
        ("Marvel", '"Marvel Studios" OR MCU OR "Marvel\'s" OR Avengers OR "X-Men"'),
        ("DC", '"DC Studios" OR "DC Comics" OR Superman OR Batman OR "Wonder Woman" OR "James Gunn"'),
        ("Celebrities", "celebrity news OR Hollywood stars"),
    ]),
]


@dataclass
class Topic:
    name: str
    query: str
    weight: float
    # 12.12: (label, query) searched separately and mixed evenly; empty: just `query`.
    parts: list[tuple[str, str]] = field(default_factory=list)
    links: list[str] = field(default_factory=list)   # the notes the topic's line links to, for its specifics


@dataclass
class Story:
    title: str
    url: str
    source: str
    published: str | None
    topic: str
    score: float = 0.0
    matches: list[str] = field(default_factory=list)
    part: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {"title": self.title, "url": self.url, "source": self.source, "published": self.published,
                "topic": self.topic, "matches": self.matches[:3], **({"part": self.part} if self.part else {})}


def _plain(text: str) -> str:
    """[[Note|label]] -> label, [[Note]] -> Note, markdown emphasis gone."""
    text = re.sub(r"\[\[([^\]|]+)\|([^\]]+)\]\]", r"\2", text)
    text = re.sub(r"\[\[([^\]]+)\]\]", r"\1", text)
    return re.sub(r"[*_`]", "", text).strip()


def topics_from_note(body: str | None) -> list[Topic]:
    """The ordered list under a "Topics" heading in the preferences note."""
    names: list[tuple[str, list[str]]] = []
    if body:
        section = re.search(r"^##+\s*Topics[^\n]*\n(.*?)(?=^##\s|\Z)", body, flags=re.M | re.S | re.I)
        if section:
            for line in section.group(1).splitlines():
                m = re.match(r"\s*(?:\d+[.)]|[-*])\s+(.+)", line)
                if m:
                    links = [x.strip() for x in re.findall(r"\[\[([^\]|#]+)", m.group(1))]
                    name = m.group(1)
                    if links:  # "Gaming ([[Video Games]], [[TV and Movies]])": the links are context, not the name
                        name = re.sub(r"\s*\([^()]*\[\[[^()]*\)\s*$", "", name)
                    names.append((re.sub(r"\s*\(\s*\)\s*$", "", _plain(name)), links))
    names = names or [(n, []) for n in DEFAULT_TOPICS]
    topics = []
    for i, (name, links) in enumerate(names[:8]):
        query = next((q for pattern, q in QUERY_HINTS if pattern.search(name)), name)
        parts = next((p for pattern, p in MULTI_HINTS if pattern.search(name)), [])
        topics.append(Topic(name=name, query=query, weight=1.0 - i * 0.08, parts=list(parts), links=links))
    return topics


# Words in a note's links that say nothing about news (structure, people's own notes, dates).
_NOT_TERMS = {"home", "creativity", "career", "health", "finances", "learning", "relationships", "brad mairs", "dom mairs",
              "melbourne", "siris", "siris memory inbox", "siris memory inbox archive"}


def specifics(bodies: list[str | None], limit: int = 3) -> list[str]:
    """The things a topic's linked notes link to most (Plex, Home Assistant, Wolverine...), for its search."""
    counts: dict[str, int] = {}
    for body in bodies:
        for m in re.finditer(r"\[\[([^\]|#]+)", body or ""):
            phrase = m.group(1).strip()
            low = phrase.lower()
            if 3 <= len(phrase) <= 40 and low not in _NOT_TERMS and not re.match(r"\d{4}-\d{2}", phrase):
                counts[phrase] = counts.get(phrase, 0) + 1
    return [p for p, _ in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:limit]]


def with_specifics(query: str, terms: list[str]) -> str:
    if not terms:
        return query
    return f"({query}) OR " + " OR ".join(f'"{t}"' for t in terms)


# -- learning from what you open (12.12) ---------------------------------------------------------------------------------

def _learn_path():
    from app.services import json_store

    return json_store.data_path("SIRISOS_NEWS_LEARN_PATH", "news-learn.json")


def learned() -> dict[str, Any]:
    from app.services import json_store

    doc = json_store.read(_learn_path(), {}) or {}
    for k in ("terms", "sources", "topics", "parts"):
        doc.setdefault(k, {})
    return doc


def opened(story: dict[str, Any]) -> dict[str, Any]:
    """A story opened from the brief: its matches, source, topic and part count for the ranking."""
    from app.services import json_store

    doc = learned()
    for t in (story.get("matches") or [])[:5]:
        t = str(t).lower()[:60]
        doc["terms"][t] = doc["terms"].get(t, 0) + 1
    for key, field_ in (("sources", "source"), ("topics", "topic"), ("parts", "part")):
        v = str(story.get(field_) or "")[:80]
        if v:
            doc[key][v] = doc[key].get(v, 0) + 1
    # 12.15: the names and subjects in the title ("Marvel Rivals", "Proxmox"), by topic, so the brief learns
    # interests from what you open, not only from the Siris interests a story happens to mention.
    topic = str(story.get("topic") or "")[:80]
    interests = doc.setdefault("interests", {})
    by_topic = doc.setdefault("by_topic", {})
    for term in title_terms(str(story.get("title") or "")):
        interests[term] = interests.get(term, 0) + 1
        if topic:
            by_topic.setdefault(topic, {})[term] = by_topic.setdefault(topic, {}).get(term, 0) + 1
    if len(interests) > MAX_INTERESTS:  # keep the strongest
        doc["interests"] = dict(sorted(interests.items(), key=lambda kv: -kv[1])[:MAX_INTERESTS])
    doc["opened"] = doc.get("opened", 0) + 1
    json_store.write(_learn_path(), doc)
    return doc


MAX_INTERESTS = 300
LEARNED_AT = 2          # opened this many times before it counts as an interest
_TITLE_STOP = {"the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "with", "at", "by", "from", "as", "is", "are", "was", "be", "how",
               "why", "what", "who", "new", "after", "over", "into", "its", "it", "this", "that", "his", "her", "their", "you", "your", "says",
               "could", "will", "can", "may", "has", "have", "just", "now", "more", "first", "out", "up", "about", "news", "report", "update",
               "video", "watch", "live", "photos", "exclusive", "breaking", "review", "trailer", "season", "episode", "best", "top", "year",
               "week", "day", "today", "australia", "australian", "melbourne", "victoria", "says", "set", "gets", "get", "make", "makes"}


_NOT_NAMES = {"january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december",
              "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "i", "we", "he", "she", "they"}


def title_terms(title: str) -> list[str]:
    """The names in a headline, lowercased: runs of capitalised words ("Marvel Rivals", "Daredevil: Born Again" ->
    "daredevil born again"), without everyday words, months or days. The source after " - " is left off."""
    head = title.rsplit(" - ", 1)[0]
    out: list[str] = []
    run: list[str] = []
    for w in [x.strip("'\"‘’“”.,:;!?()[]") for x in head.split()] + [""]:
        low = w.lower()
        if w and (w[0].isupper() or w[0].isdigit() and run) and low not in _TITLE_STOP and low not in _NOT_NAMES:
            run.append(w)
            continue
        if run:
            out.append(" ".join(run[:3]).lower())
            run = []
    seen: set[str] = set()
    return [t for t in out if len(t) >= 3 and not (t in seen or seen.add(t))][:5]


def interests(doc: dict[str, Any] | None = None, topic: str | None = None, n: int = 20) -> list[str]:
    """What you've opened enough to count as an interest, strongest first (for one topic, or all)."""
    doc = doc or learned()
    pool = (doc.get("by_topic") or {}).get(topic, {}) if topic else (doc.get("interests") or {})
    return [t for t, c in sorted(pool.items(), key=lambda kv: -kv[1]) if c >= LEARNED_AT and t not in (doc.get("forgotten") or [])][:n]


def forget(term: str) -> dict[str, Any]:
    """Stop counting a learned interest (Brief → What the brief has learned → ×)."""
    from app.services import json_store

    doc = learned()
    t = term.strip().lower()
    doc.setdefault("forgotten", [])
    if t not in doc["forgotten"]:
        doc["forgotten"].append(t)
    json_store.write(_learn_path(), doc)
    return doc


def vocabulary(*bodies: str | None, extra: list[str] | None = None) -> set[str]:
    """Phrases that mark a story as Brad's kind of story: every [[linked]] note in his notes
    (Home Assistant, Ollama, Goulburn Valley Water, Melbourne...) plus recent hot topics."""
    words: set[str] = set()
    for body in bodies:
        for m in re.finditer(r"\[\[([^\]|#]+)", body or ""):
            phrase = m.group(1).strip()
            if len(phrase) >= 3 and not re.fullmatch(r"\d{4}-\d{2}-\d{2}.*", phrase):
                words.add(phrase.lower())
    for tag in extra or []:
        tag = tag.replace("-", " ").strip().lower()
        if len(tag) >= 3:
            words.add(tag)
    # Too generic to say anything about a story.
    return words - {"home", "career", "health", "finances", "learning", "relationships", "creativity", "brad mairs"}


def parse_feed(xml_text: str, topic: str) -> list[Story]:
    """RSS 2.0 items (Google News and ABC both use it). Anything malformed is skipped."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []
    stories = []
    for item in root.iter("item"):
        title = html.unescape((item.findtext("title") or "").strip())
        url = (item.findtext("link") or "").strip()
        if not title or not url.startswith(("http://", "https://")):
            continue
        source_el = item.find("source")
        source = (source_el.text or "").strip() if source_el is not None and source_el.text else ""
        # Google News titles end with " - Source"; keep the headline clean.
        if source and title.endswith(f" - {source}"):
            title = title[: -len(source) - 3].strip()
        elif not source:
            m = re.match(r"(.+) - ([^-]{2,40})$", title)
            if m:
                title, source = m.group(1).strip(), m.group(2).strip()
        published = None
        if item.findtext("pubDate"):
            try:
                published = email.utils.parsedate_to_datetime(item.findtext("pubDate")).astimezone(timezone.utc).isoformat()
            except (TypeError, ValueError):
                published = None
        stories.append(Story(title=title, url=url, source=source, published=published, topic=topic))
    return stories


def rank(stories: list[Story], topics: list[Topic], vocab: set[str], now: datetime | None = None,
         learn: dict[str, Any] | None = None) -> list[Story]:
    """Score each story: topic priority, mentions of Brad's own interests, freshness, and (12.12) what he opens."""
    now = now or datetime.now(timezone.utc)
    weight = {t.name: t.weight for t in topics}
    learn = learn or {}
    terms, sources, parts = learn.get("terms") or {}, learn.get("sources") or {}, learn.get("parts") or {}
    liked = interests(learn, n=40) if learn else []
    for s in stories:
        text = s.title.lower()
        s.matches = sorted({v for v in vocab if re.search(r"(?<!\w)" + re.escape(v) + r"(?!\w)", text)},
                           key=lambda v: (-len(v), v))
        age_hours = 24.0
        if s.published:
            try:
                age_hours = max(0.0, (now - datetime.fromisoformat(s.published)).total_seconds() / 3600)
            except ValueError:
                pass
        s.score = weight.get(s.topic, 0.5) + 0.35 * min(len(s.matches), 3) + max(0.0, 0.3 - age_hours / 80)
        s.score += 0.15 * sum(min(terms.get(m, 0), 3) for m in s.matches[:3])
        if sources.get(s.source, 0) >= 2:
            s.score += 0.1
        if s.part and parts.get(s.part):
            s.score += 0.05 * min(parts[s.part], 4)
        mine = [t for t in liked if re.search(r"(?<!\w)" + re.escape(t) + r"(?!\w)", text)]
        if mine:  # 12.15: interests learned from what you've opened
            s.score += 0.2 * min(len(mine), 2)
            s.matches = sorted({*s.matches, *mine[:2]}, key=lambda v: (-len(v), v))
    return sorted(stories, key=lambda s: -s.score)


def _key(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()[:80]


def pick(stories: list[Story], topics: list[Topic], per_topic: int = STORIES_PER_TOPIC) -> list[dict[str, Any]]:
    """Group into topics in Brad's order, best stories first, no repeats across topics."""
    seen: set[str] = set()
    groups = []
    for t in topics:
        chosen = []
        mine = [s for s in stories if s.topic == t.name and _key(s.title) not in seen]
        if t.parts:
            # 12.12: one from each part in turn (games, Marvel, DC, celebrities), best first, so each gets a look in.
            want = max(per_topic, len(t.parts))
            queues = [[s for s in mine if s.part == label] for label, _ in t.parts]
            while len(chosen) < want and any(queues):
                for q in queues:
                    while q and _key(q[0].title) in seen:
                        q.pop(0)
                    if q and len(chosen) < want:
                        s = q.pop(0)
                        seen.add(_key(s.title))
                        chosen.append(s.to_dict())
        for s in mine:
            if t.parts or len(chosen) >= per_topic:
                break
            if _key(s.title) in seen:
                continue
            seen.add(_key(s.title))
            chosen.append(s.to_dict())
        if chosen:
            groups.append({"topic": t.name, "stories": chosen})
    top = [s.to_dict() for s in stories if s.topic == "Top stories" and _key(s.title) not in seen][:3]
    if top:
        groups.append({"topic": "Top stories", "stories": top})
    return groups


def google_news_url(query: str) -> str:
    return f"https://news.google.com/rss/search?q={quote_plus(query + ' when:1d')}&hl=en-AU&gl=AU&ceid=AU:en"


async def _fetch(client: httpx.AsyncClient, url: str) -> str | None:
    try:
        async with client.stream("GET", url, timeout=8.0, follow_redirects=True,
                                 headers={"User-Agent": "SirisOS/1.0 (daily brief)"}) as r:
            if r.status_code != 200:
                return None
            chunks, size = [], 0
            async for chunk in r.aiter_bytes():
                size += len(chunk)
                if size > MAX_FEED_BYTES:
                    return None
                chunks.append(chunk)
            return b"".join(chunks).decode(r.encoding or "utf-8", errors="replace")
    except httpx.HTTPError:
        return None


class NewsService:
    def __init__(self) -> None:
        self._cache: tuple[float, str, dict[str, Any]] | None = None
        self._lock = asyncio.Lock()

    async def stories(
        self,
        client: httpx.AsyncClient,
        load_note: Callable[[str], Awaitable[str | None]],
        hot_tags: list[str],
        fresh: bool = False,
    ) -> dict[str, Any]:
        async with self._lock:
            prefs, owner = await asyncio.gather(load_note(PREFERENCES_NOTE), load_note(OWNER_NOTE))
            topics = topics_from_note(prefs)
            signature = "|".join(t.name for t in topics)
            if not fresh and self._cache and self._cache[1] == signature and time.monotonic() - self._cache[0] < CACHE_SECONDS:
                return self._cache[2]

            # 12.12: each topic's specifics, from the notes its line links to.
            linked = sorted({n for t in topics for n in t.links[:2]})
            bodies = dict(zip(linked, await asyncio.gather(*(load_note(n) for n in linked)))) if linked else {}
            extra_terms: list[str] = []
            feeds: list[tuple[str, str | None, str]] = []
            learnt = learned()
            for t in topics:
                terms = specifics([bodies.get(n) for n in t.links[:2]])
                terms += [x for x in interests(learnt, t.name, 2) if x not in terms]  # 12.15: learned from what you open
                extra_terms += terms
                if t.parts:
                    feeds += [(t.name, label, google_news_url(q)) for label, q in t.parts]
                else:
                    feeds.append((t.name, None, google_news_url(with_specifics(t.query, terms))))
            feeds.append(("Top stories", None, TOP_STORIES_FEED))
            texts = await asyncio.gather(*(_fetch(client, url) for *_, url in feeds))
            stories: list[Story] = []
            failed = 0
            for (name, part, _), text in zip(feeds, texts):
                if text is None:
                    failed += 1
                    continue
                for st in parse_feed(text, name):
                    st.part = part
                    stories.append(st)
            vocab = vocabulary(prefs, owner, *bodies.values(), extra=[*hot_tags, *extra_terms])
            result = {
                "topics": pick(rank(stories, topics, vocab, learn=learned()), topics),
                "interests_from": PREFERENCES_NOTE if prefs else "default topics (add a 'Daily Briefing Preferences' note)",
                "feeds_failed": failed,
                "feeds_total": len(feeds),
            }
            if stories:  # don't cache an outage
                self._cache = (time.monotonic(), signature, result)
            return result


news_service = NewsService()
