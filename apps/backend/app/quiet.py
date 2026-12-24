"""Failures that used to leave no trace (NEXT_VERSION).

Many parts of SirisOS carry on when one source fails: a card is left out, a list comes back empty. That's right for the
page, but about 100 of those places said nothing anywhere, so a fault could go unnoticed for weeks. Each now calls
`note()` first, which logs what failed and where: one line per place and kind of error an hour, with how many more there
were, so a source that's down doesn't fill the log. Web addresses lose everything after the "?", where keys can be.

`setup()` gives SirisOS's own log lines a time, a level and a module name; before it they had none.
"""

from __future__ import annotations

import logging
import re
import sys
import threading
import time

EVERY_S = 3600.0
_URL = re.compile(r"(https?://)(?:[^\s/@]+@)?([^\s?#'\"]+)[^\s'\"]*")
_lock = threading.Lock()
_seen: dict[tuple[str, int, str], tuple[float, int]] = {}


def setup() -> None:
    root = logging.getLogger("app")
    if root.handlers:
        return
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root.addHandler(handler)
    root.setLevel(logging.INFO)


def clean(text: str) -> str:
    return _URL.sub(r"\1\2", text).replace("\n", " ")[:300]


def note(what: str = "") -> None:
    """Log the exception being handled. Never raises: it runs where something has already gone wrong."""
    try:
        kind, exc, _ = sys.exc_info()
        caller = sys._getframe(1)
        module, line = caller.f_globals.get("__name__", "app"), caller.f_lineno
        name = kind.__name__ if kind else "problem"
        now, key = time.monotonic(), (module, line, name)
        with _lock:
            last, more = _seen.get(key, (None, 0))
            if last is not None and now - last < EVERY_S:
                _seen[key] = (last, more + 1)
                return
            _seen[key] = (now, 0)
        logging.getLogger(module).warning("%s (line %d) carried on without it: %s: %s%s", what or caller.f_code.co_name, line, name,
                                          clean(str(exc)) if exc else "", f" ({more} more since the last line)" if more else "")
    except Exception:  # noqa: BLE001 - quiet: logging must never be the thing that breaks
        pass


def reset() -> None:
    with _lock:
        _seen.clear()
