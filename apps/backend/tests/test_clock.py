"""The server's "today" is yours, not the container's UTC."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
# 8am on New Year's Day in Melbourne: still New Year's Eve in UTC.
SAY = ("import app, datetime as d; t = d.datetime.fromtimestamp(1798750800); "
       "print(t.isoformat(), d.datetime(2026, 7, 1).astimezone().utcoffset())")


def said(code: str = SAY, **env: str) -> str:
    keep = {k: v for k, v in os.environ.items() if k not in ("TZ", "SIRISOS_TIMEZONE")}
    r = subprocess.run([sys.executable, "-c", code], cwd=BACKEND, env={**keep, **env}, capture_output=True, text=True, check=True)
    return r.stdout.strip()


@pytest.mark.parametrize("env", [{}, {"SIRISOS_TIMEZONE": "Australia/Melbourne"}, {"SIRISOS_TIMEZONE": "Not/AZone"}, {"TZ": "UTC"}])
def test_the_container_keeps_your_time(env):
    assert said(**env) == "2027-01-01T08:00:00 10:00:00"


def test_another_time_zone():
    assert said(SIRISOS_TIMEZONE="Australia/Perth") == "2027-01-01T05:00:00 8:00:00"


def test_a_system_with_no_time_zones_uses_pythons():
    # TZDIR is where the C library looks: an empty folder is a system without them.
    assert said(TZDIR="/nonexistent") == "2027-01-01T08:00:00 10:00:00"


def test_nothing_is_reported_to_a_monitoring_service():
    """FastAPI has OpenTelemetry built in. Even with the settings that would turn it on, SirisOS reports nothing."""
    code = "from app.entrypoint import app; print(app._native_telemetry.enabled(), {k: v for k, v in app._telemetry.items() if v})"
    assert said(code, OTEL_EXPORTER_OTLP_ENDPOINT="http://example.invalid", SIRISOS_ALLOW_DEV_SECRETS="1") == "False {}"
