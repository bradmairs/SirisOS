import pytest
import os
import tempfile

# Engineering stores default to /app/data; keep any test that forgets to
# point them elsewhere out of the real data directory.
os.environ.setdefault("SIRISOS_PROJECTS_PATH", f"{tempfile.mkdtemp()}/projects.json")
os.environ.setdefault("SIRISOS_DATA_DIR", tempfile.mkdtemp())
# 12.67.5: the files with a place of their own, which SIRISOS_DATA_DIR doesn't move.
for _name, _file in {"CAREER_PATH": "career.json", "LINKS_PATH": "links.json", "BRIEF_STATE_PATH": "brief-state.json", "ATTENTION_STATE_PATH": "attention-state.json",
                     "PROJECT_CONTEXT_PATH": "project-context.json", "ENGINEERING_CALCULATIONS_PATH": "engineering-calculations.json",
                     "SIRISHYDRO_HISTORY_PATH": "sirishydro-history.json", "STANDARDS_PATH": "standards"}.items():
    os.environ.setdefault(f"SIRISOS_{_name}", f"{os.environ['SIRISOS_DATA_DIR']}/{_file}")
os.environ.setdefault("SIRISOS_ALLOW_DEV_SECRETS", "1")  # 9.5: the fixed development secret and password, for tests only
os.environ.setdefault("SIRISOS_PUSH_ENABLED", "0")
os.environ.setdefault("SIRISOS_STATUS_SAMPLER", "0")
os.environ.setdefault("SIRISOS_BACKUPS", "0")
os.environ.setdefault("SIRISOS_MACHINE_WATCH", "0")  # 8.9: not this computer's disk in the tests
os.environ.setdefault("SIRISOS_CHANGES", "0")  # 12.64: kept only in its own tests
os.environ.setdefault("SIRISOS_WATCH", "0")
os.environ.setdefault("SIRISOS_SELFTEST", "0")
os.environ.setdefault("SIRISOS_BUILT_IN_LINKS", "0")
os.environ.setdefault("SIRISOS_BUILT_IN_TIME_OFF", "0")
os.environ.setdefault("SIRISOS_BUILT_IN_GOALS", "0")  # 12.44: Brad's 2027 sleep goals stay out of the tests


os.environ.setdefault("SIRISOS_MIRROR_S", "0")  # 12.65: the JSON copy written with each save, so tests can read it


@pytest.fixture(autouse=True)
def _gets_only_look():
    """12.65: GETs share one copy of your training, so none may change it."""
    yield
    from app.gym import store

    if store._shared is not None:
        state, doc = store._shared
        store._shared = None
        assert doc.model_dump() == store.GymDoc.model_validate(store.to_si(state.view())).model_dump(), "a GET changed the shared training"


def pytest_configure(config):
    config.addinivalue_line("markers", "weekend: runs with the real weekend rule for work tasks (9.51)")


@pytest.fixture(autouse=True)
def _weekdays_only(monkeypatch, request):
    """9.51: work tasks hide at the weekend. Tests written for any day run as on a weekday, so they don't change with
    the calendar; tests of the weekend itself are marked `weekend` and keep the real rule."""
    if request.node.get_closest_marker("weekend"):
        return
    from app.tasks import service as tasks_service

    monkeypatch.setattr(tasks_service, "weekend", lambda on: False)


@pytest.fixture(autouse=True)
def _own_digest(monkeypatch, tmp_path):
    """10.2: each test starts with an empty notification roundup."""
    monkeypatch.setenv("SIRISOS_PUSH_SMART_PATH", str(tmp_path / "push-smart.json"))  # 10.6
    monkeypatch.setenv("SIRISOS_PUSH_EVENTS_PATH", str(tmp_path / "push-events.json"))
    monkeypatch.setenv("SIRISOS_DIGEST_PATH", str(tmp_path / "push-digest.json"))
    monkeypatch.setenv("SIRISOS_REVIEW_WEEK_PATH", str(tmp_path / "review-week.json"))  # 11.6.1
