"""NEXT_VERSION: a part that fails and is left out still says so in the log, once an hour."""

import ast
import logging
from pathlib import Path

from app import quiet


def _fail(url="https://user:secret@example.invalid/a?key=abc123"):
    try:
        raise ValueError(f"no answer from {url}")
    except Exception:  # noqa: BLE001
        quiet.note()


def test_it_says_what_failed_once_without_keys(caplog):
    quiet.reset()
    with caplog.at_level(logging.WARNING):
        for _ in range(3):
            _fail()
    assert len(caplog.records) == 1
    text = caplog.records[0].getMessage()
    assert "_fail" in text and "ValueError" in text and "example.invalid/a" in text
    assert "abc123" not in text and "secret" not in text


def test_no_new_place_fails_without_a_trace():
    """Every `except Exception` logs, raises, reports the error, or calls quiet.note()."""
    root, found = Path(quiet.__file__).parent, []
    for path in root.rglob("*.py"):
        if path.name == "quiet.py":
            continue
        for h in ast.walk(ast.parse(path.read_text())):
            if not (isinstance(h, ast.ExceptHandler) and isinstance(h.type, ast.Name) and h.type.id in ("Exception", "BaseException")):
                continue
            inside = [x for b in h.body for x in ast.walk(b)]
            logs = any(k in ast.unparse(ast.Module(h.body, [])) for k in ("logger.", "logging.", "log.", "quiet.note"))
            if not (logs or any(isinstance(x, ast.Raise) for x in inside) or (h.name and any(isinstance(x, ast.Name) and x.id == h.name for x in inside))):
                found.append(f"{path.relative_to(root)}:{h.lineno}")
    assert not found, "call quiet.note() first in: " + ", ".join(found)
