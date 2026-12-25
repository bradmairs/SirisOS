"""This process keeps your time zone (SIRISOS_TIMEZONE), not the container's UTC.

A container's clock is UTC unless it's told otherwise, and only SirisOS was told, so date.today() and datetime.now() said
yesterday until 10 or 11 in the morning in Melbourne. app/__init__.py calls this before anything else is imported.
"""

from __future__ import annotations

import os
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from app import quiet

DEFAULT = "Australia/Melbourne"


def zone() -> ZoneInfo:
    try:
        return ZoneInfo(os.getenv("SIRISOS_TIMEZONE") or DEFAULT)
    except Exception:  # noqa: BLE001 - an unknown name falls back rather than stopping SirisOS
        quiet.note()
        return ZoneInfo(DEFAULT)


def _right(tz: ZoneInfo) -> bool:
    """Summer and winter both, so a zone the system doesn't know (it says UTC and nothing else) is noticed."""
    return all(datetime(2026, month, 1, 12).astimezone().utcoffset() == datetime(2026, month, 1, 12, tzinfo=tz).utcoffset() for month in (1, 7))


def set_local() -> None:
    if not hasattr(time, "tzset"):  # Windows
        return
    tz = zone()
    os.environ["TZ"] = tz.key
    time.tzset()
    if not _right(tz):  # no time zones on this system: use the ones Python brought
        import tzdata

        os.environ["TZ"] = f":{Path(tzdata.__file__).parent / 'zoneinfo' / tz.key}"
        time.tzset()
