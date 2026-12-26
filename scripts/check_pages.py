#!/usr/bin/env python3
"""Every page of the web app opens when it's loaded by its own address, on a running SirisOS (NEXT_VERSION).

    python3 scripts/check_pages.py http://127.0.0.1:6464

An iPhone or a browser reloads a page it dropped from memory by its address. If the server keeps that address for itself
(/health was both the Health screen and the server's own check), what shows is a line of JSON on a black screen. The
addresses come from apps/web/src/App.tsx, so a new screen is checked without adding it here.
"""

from __future__ import annotations

import json
import re
import sys
import urllib.request
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "apps/web/src/App.tsx"
# What they send for a page: Safari and the iPhone app (WebKit), and Chrome.
BROWSERS = {
    "the iPhone app": ("Mozilla/5.0 (iPhone; CPU iPhone OS 26_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 SirisOSApp/0.28.0",
                       "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"),
    "Chrome": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/142.0.0.0 Safari/537.36",
               "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8"),
}
# What checks send: Docker's own (Python), curl, SirisAI (httpx), Uptime Kuma and the iPhone app's own calls.
CHECKS = {
    "Python": {"User-Agent": "Python-urllib/3.13"},
    "curl": {"User-Agent": "curl/8.5.0", "Accept": "*/*"},
    "httpx": {"User-Agent": "python-httpx/0.28.1", "Accept": "*/*"},
    "Uptime Kuma": {"User-Agent": "Uptime-Kuma/1.23.16", "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8"},
    "the app's own calls": {"User-Agent": "SirisOS/54 CFNetwork/3826 Darwin/25.1.0", "Accept": "*/*"},
    "a page's fetch()": {"User-Agent": BROWSERS["Chrome"][0], "Accept": "*/*"},
}


def pages() -> list[str]:
    found = re.findall(r'<Route path="(/[^"]*)"', APP.read_text())
    return [re.sub(r":\w+", "Some%20Name", p).replace("/*", "") for p in found]


def get(url: str, headers: dict[str, str]) -> tuple[str, str]:
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=10) as r:  # noqa: S310 - our own server
        return r.headers.get("content-type") or "", r.read().decode("utf-8", "replace")


def main(base: str) -> int:
    bad = []
    addresses = pages()
    assert "/health" in addresses and len(addresses) > 40, "Couldn't read the pages from App.tsx"
    for page in addresses:
        for query in ("", "?view=sleep"):
            for who, (agent, accept) in BROWSERS.items():
                try:
                    kind, body = get(base + page + query, {"User-Agent": agent, "Accept": accept})
                except OSError as exc:
                    kind, body = str(exc), ""
                if not kind.startswith("text/html") or '<div id="root">' not in body:
                    bad.append(f"{page}{query} in {who}: got {kind}: {body[:80]}")
    for who, headers in CHECKS.items():
        kind, body = get(f"{base}/health", headers)
        if not kind.startswith("application/json") or json.loads(body).get("status") != "ok":
            bad.append(f"/health for {who}: got {kind}, not the server's check")
    print("\n".join(bad) or f"All {len(addresses)} pages open by their own address, and /health still answers checks.")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1].rstrip("/")))
