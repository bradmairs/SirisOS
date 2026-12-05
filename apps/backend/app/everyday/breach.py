"""Data breach watch (12.18): a weekly look for your email addresses in new breaches.

- **Which addresses**: the ones you add on the Security page, plus SIRISOS_BREACH_EMAILS (comma-separated). They're
  kept on your server and only sent to the breach service.
- **Which service**: Have I Been Pwned when SIRISOS_HIBP_KEY is set (a paid key from haveibeenpwned.com);
  otherwise XposedOrNot (free, no key).
- **Weekly**, Monday from 9am (or **Check now**): any breach not seen before is a notification saying which site,
  when, what leaked, and what to change: the password there and anywhere it was reused when passwords leaked; watch
  for scam texts when phone numbers did; the card when card details did; and so on.
- Breaches already known when an address is first checked are listed, but don't notify.

Kept in breach-watch.json.
"""

from __future__ import annotations

import os
import re
from datetime import datetime
from typing import Any
from urllib.parse import quote

import httpx

from app.everyday.common import now_iso
from app.services import json_store

HIBP = "https://haveibeenpwned.com/api/v3/breachedaccount/{email}"
XON_CHECK = "https://api.xposedornot.com/v1/check-email/{email}"
XON_BREACHES = "https://api.xposedornot.com/v1/breaches"
EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[a-z]{2,24}$", re.I)
CHECK_DAY, CHECK_HOUR = 0, 9
UA = {"User-Agent": "SirisOS self-hosted breach watch"}
ADVICE = (
    ("password", "Change your password there, and anywhere you used the same one."),
    ("security question", "Change the security questions and answers there."),
    ("credit card", "Watch that card's statement; ask the bank for a new card if anything looks off."),
    ("bank account", "Watch that account, and tell the bank."),
    ("phone", "Expect scam texts and calls that seem to know you."),
    ("address", "Expect scam letters and parcels texts that seem to know where you live."),
    ("date of birth", "Be wary of anyone using your date of birth as proof it's you."),
    ("passport", "Ask about replacing your passport or licence, and set up a credit ban if worried."),
    ("licence", "Ask about replacing your passport or licence, and set up a credit ban if worried."),
    ("email", "Expect phishing emails that name the site."),
)


def _path():
    return json_store.data_path("SIRISOS_BREACH_PATH", "breach-watch.json")


def _load() -> dict[str, Any]:
    doc = json_store.read(_path(), {}) or {}
    doc.setdefault("emails", [])
    doc.setdefault("found", {})     # email -> {breach name -> breach}
    doc.setdefault("checked", None)
    doc.setdefault("errors", {})
    return doc


def emails(doc: dict[str, Any] | None = None) -> list[str]:
    doc = doc or _load()
    env = [e.strip().lower() for e in os.getenv("SIRISOS_BREACH_EMAILS", "").split(",") if e.strip()]
    return list(dict.fromkeys([*env, *doc["emails"]]))


def service() -> str:
    return "Have I Been Pwned" if os.getenv("SIRISOS_HIBP_KEY", "").strip() else "XposedOrNot"


def add_email(email: str) -> dict[str, Any]:
    email = email.strip().lower()
    if not EMAIL.match(email):
        raise ValueError("That doesn't look like an email address.")
    doc = _load()
    if email not in doc["emails"]:
        doc["emails"].append(email)
    json_store.write(_path(), doc)
    return status()


def remove_email(email: str) -> dict[str, Any]:
    doc = _load()
    email = email.strip().lower()
    doc["emails"] = [e for e in doc["emails"] if e != email]
    doc["found"].pop(email, None)
    json_store.write(_path(), doc)
    return status()


def advice(leaked: list[str]) -> list[str]:
    low = " ".join(leaked).lower()
    return list(dict.fromkeys(text for word, text in ADVICE if word in low))


def _hibp_breach(b: dict[str, Any]) -> dict[str, Any]:
    return {"name": b.get("Title") or b.get("Name"), "domain": b.get("Domain") or "", "date": b.get("BreachDate") or "",
            "leaked": list(b.get("DataClasses") or []), "records": b.get("PwnCount")}


def _xon_breach(b: dict[str, Any]) -> dict[str, Any]:
    leaked = b.get("exposedData") or []
    if isinstance(leaked, str):
        leaked = [x.strip() for x in leaked.split(";") if x.strip()]
    return {"name": b.get("breachID") or b.get("name"), "domain": b.get("domain") or "", "date": str(b.get("breachedDate") or "")[:10],
            "leaked": list(leaked), "records": b.get("exposedRecords")}


async def lookup(client: httpx.AsyncClient, email: str, catalogue: dict[str, dict[str, Any]] | None) -> list[dict[str, Any]]:
    """The breaches an address is in. Raises httpx.HTTPError or ValueError when the service can't say."""
    key = os.getenv("SIRISOS_HIBP_KEY", "").strip()
    if key:
        r = await client.get(HIBP.format(email=quote(email)), params={"truncateResponse": "false"}, headers={**UA, "hibp-api-key": key})
        if r.status_code == 404:
            return []
        r.raise_for_status()
        return [_hibp_breach(b) for b in r.json()]
    r = await client.get(XON_CHECK.format(email=quote(email)), headers=UA)
    if r.status_code == 404:
        return []
    r.raise_for_status()
    body = r.json()
    if body.get("Error"):
        return []
    names = body.get("breaches") or []
    names = [n for group in names for n in (group if isinstance(group, list) else [group])]
    return [(catalogue or {}).get(str(n).lower()) or {"name": n, "domain": "", "date": "", "leaked": [], "records": None} for n in names]


async def catalogue(client: httpx.AsyncClient) -> dict[str, dict[str, Any]]:
    if os.getenv("SIRISOS_HIBP_KEY", "").strip():
        return {}
    try:
        r = await client.get(XON_BREACHES, headers=UA)
        items = (r.json() or {}).get("exposedBreaches") or [] if r.status_code == 200 else []
    except (httpx.HTTPError, ValueError):
        return {}
    return {str(b.get("breachID") or "").lower(): _xon_breach(b) for b in items}


async def check(client: httpx.AsyncClient | None = None) -> list[dict[str, Any]]:
    """Check every address; returns the breaches that are new since the last check (not on an address's first)."""
    doc = _load()
    own = client is None
    client = client or httpx.AsyncClient(timeout=20.0)
    new: list[dict[str, Any]] = []
    try:
        cat = await catalogue(client)
        for email in emails(doc):
            try:
                found = await lookup(client, email, cat)
            except (httpx.HTTPError, ValueError) as exc:
                doc["errors"][email] = f"{service()} didn't answer ({type(exc).__name__})."
                continue
            doc["errors"].pop(email, None)
            first = email not in doc["found"]
            known = doc["found"].setdefault(email, {})
            for b in found:
                if not b.get("name"):
                    continue
                if b["name"] not in known:
                    b = {**b, "advice": advice(b["leaked"]), "seen": now_iso()}
                    known[b["name"]] = b
                    if not first:
                        new.append({**b, "email": email})
    finally:
        if own:
            await client.aclose()
    doc["checked"] = now_iso()
    json_store.write(_path(), doc)
    return new


def status() -> dict[str, Any]:
    doc = _load()
    out = []
    env = {e.strip().lower() for e in os.getenv("SIRISOS_BREACH_EMAILS", "").split(",") if e.strip()}
    for email in emails(doc):
        breaches = sorted((doc["found"].get(email) or {}).values(), key=lambda b: b.get("date") or "", reverse=True)
        out.append({"email": email, "from_settings": email in env, "breaches": breaches, "error": doc["errors"].get(email),
                    "checked": email in doc["found"]})
    return {"emails": out, "checked": doc["checked"], "service": service()}


async def push_messages(hub: Any, local: datetime) -> list[dict[str, Any]]:
    doc = _load()
    if not emails(doc) or local.weekday() != CHECK_DAY or local.hour < CHECK_HOUR:
        return []
    if doc.get("checked") and doc["checked"][:10] >= local.date().isoformat():
        return []
    new = await check()
    from app.push.notifier import message

    return [message(f"breach:{b['email']}:{b['name']}", "apps", f"{b['email']} was in the {b['name']} breach",
                    (f"{b['date'][:4]}. " if b.get("date") else "") + (f"Leaked: {', '.join(b['leaked'][:5]).lower()}. " if b["leaked"] else "")
                    + (b["advice"][0] if b.get("advice") else "Change your password there."), "/security?view=breaches", "high") for b in new]
