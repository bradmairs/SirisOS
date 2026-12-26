"""A page's address belongs to the page (NEXT_VERSION). An iPhone reloads a page it dropped by its address, so one the server
keeps for itself shows as a line of JSON on a black screen, as /health did. CI also asks a running SirisOS
(scripts/check_pages.py)."""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts"))
from check_pages import BROWSERS, CHECKS, pages  # noqa: E402

NGINX = (ROOT / "deploy/nginx.conf").read_text()
EXACT = dict(re.findall(r"location = (\S+) \{(.*?)\n    \}", NGINX, re.S))


def test_no_page_has_an_address_the_server_keeps():
    # nginx decides what reaches the server at all: the addresses it names, and whatever is under its folders.
    folders = re.findall(r"location \^~ (\S+) \{", NGINX)
    assert "/api/" in folders and "/docs" in EXACT
    shared = {p for p in pages() if (p in EXACT and p != "/index.html") or any(f"{p}/".startswith(f) for f in folders)}
    assert shared <= {"/health"}, f"{sorted(shared - {'/health'})}: a reload there shows the server's answer, not the screen"
    assert "rewrite ^ $sirisos_health last" in EXACT["/health"]  # shared, and told apart below
    files = {f"/{p.name}" for p in (ROOT / "apps/web/public").iterdir()} | {"/assets"}
    assert not files & set(pages())


@pytest.mark.parametrize("who", [*BROWSERS, *CHECKS])
def test_health_is_the_screen_in_a_browser_and_the_check_for_everything_else(who):
    pattern = re.search(r'"~(\^Mozilla.*?)"\s+/index\.html;', NGINX)
    assert pattern
    agent, accept = BROWSERS[who] if who in BROWSERS else (CHECKS[who]["User-Agent"], CHECKS[who].get("Accept", ""))
    assert bool(re.search(pattern[1], f"{agent}|{accept}")) is (who in BROWSERS)
