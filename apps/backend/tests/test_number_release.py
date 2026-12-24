"""The number is given on main, from the notes waiting in docs/releases/next (scripts/number_release.py)."""

import importlib.util
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location("number_release", ROOT / "scripts/number_release.py")
nr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nr)


def _repo(tmp_path: Path, notes: dict[str, str], extra: dict[str, str] | None = None) -> Path:
    files = {"VERSION": "12.9.3\n", "apps/backend/app/main.py": 'API_VERSION = "12.9.3"\n',
             "apps/web/src/version.ts": 'export const APP_VERSION = "12.9.3";\n',
             "README.md": "**Version 12.9.3** ([release notes](docs/releases/12.9.3.md)).\n", **(extra or {})}
    for rel, text in files.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text)
    (tmp_path / "docs/releases/next").mkdir(parents=True)

    def git(*a: str, at: int = 0) -> None:
        when = f"{1_700_000_000 + at} +0000"
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=tmp_path, check=True,
                       env={"GIT_COMMITTER_DATE": when, "GIT_AUTHOR_DATE": when, "PATH": "/usr/bin:/bin:/usr/local/bin"})

    git("init", "-q")
    git("add", "-A")
    git("commit", "-qm", "start")
    for i, (name, text) in enumerate(notes.items(), 1):
        (tmp_path / "docs/releases/next" / name).write_text(text)
        git("add", "-A")
        git("commit", "-qm", name, at=i)
    return tmp_path


def test_each_note_gets_its_own_number_oldest_first(tmp_path: Path) -> None:
    repo = _repo(tmp_path, {"zebra.md": "kind: feature\n\n**A new card on Home**\n", "apple.md": "kind: fix\n\n- Fixes the NEXT_VERSION card\n"},
                 {"docs/apple-app.md": "- NEXT_VERSION: a new card\n"})
    assert nr.number(repo) == "12.10.0"
    assert (repo / "docs/releases/12.10.0.md").read_text() == "# SirisOS 12.10.0\n\n**A new card on Home**\n"
    assert (repo / "docs/apple-app.md").read_text() == "- 12.10.0: a new card\n"
    assert 'API_VERSION = "12.10.0"' in (repo / "apps/backend/app/main.py").read_text()
    assert 'APP_VERSION = "12.10.0"' in (repo / "apps/web/src/version.ts").read_text()
    assert "[release notes](docs/releases/12.10.0.md)" in (repo / "README.md").read_text()
    assert "NEXT_VERSION" in (repo / "docs/releases/next/apple.md").read_text()  # still waiting for its own
    assert nr.number(repo) == "12.10.1"
    assert "Fixes the 12.10.1 card" in (repo / "docs/releases/12.10.1.md").read_text()
    assert nr.number(repo) is None
    assert (repo / "VERSION").read_text() == "12.10.1\n"


def test_a_picture_gets_its_whole_address_for_the_github_release(tmp_path: Path) -> None:
    repo = _repo(tmp_path, {"a.md": "kind: fix\n\n**A new look**\n\n![The card](images/card.jpg)\n"})
    nr.number(repo)
    assert "![The card](https://raw.githubusercontent.com/bradmairs/SirisOS/main/docs/releases/images/card.jpg)" in (repo / "docs/releases/12.9.4.md").read_text()


def test_never_writes_over_another_releases_notes(tmp_path: Path) -> None:
    repo = _repo(tmp_path, {"a.md": "kind: fix\n\n- Something was fixed\n"}, {"docs/releases/12.9.4.md": "theirs\n"})
    assert nr.number(repo) == "12.9.5"
    assert (repo / "docs/releases/12.9.4.md").read_text() == "theirs\n"


@pytest.mark.parametrize("text", ["- no kind given here\n", "kind: huge\n\n- Something changed here\n", "kind: fix\n\n****\n\n- \n"])
def test_a_note_without_a_kind_or_words_is_refused(tmp_path: Path, text: str) -> None:
    note = tmp_path / "n.md"
    note.write_text(text)
    with pytest.raises(ValueError):
        nr.read(note)


def test_every_waiting_note_in_the_repo_is_readable() -> None:
    for note in nr.waiting(ROOT):
        nr.read(note)


def test_two_changes_waiting_each_write_their_own_number(tmp_path: Path) -> None:
    """The first number used to be written over the second change's lines too, when both merged before either was numbered."""
    repo = _repo(tmp_path, {"one.md": "kind: feature\n\n**The first change**\n"}, {"docs/apple-app.md": "- (NEXT_VERSION) first\n"})
    (repo / "docs/apple-app.md").write_text("- (NEXT_VERSION) first\n- (NEXT_VERSION) second\n")
    (repo / "docs/releases/next/two.md").write_text("kind: fix\n\n**The second change**\n")
    env = {"GIT_COMMITTER_DATE": "1700000009 +0000", "GIT_AUTHOR_DATE": "1700000009 +0000", "PATH": "/usr/bin:/bin:/usr/local/bin"}
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@t"]
    subprocess.run([*git, "add", "-A"], cwd=repo, check=True)
    subprocess.run([*git, "commit", "-qm", "two"], cwd=repo, check=True, env=env)
    assert nr.number(repo) == "12.10.0"
    assert (repo / "docs/apple-app.md").read_text() == "- (12.10.0) first\n- (NEXT_VERSION) second\n"
    subprocess.run([*git, "add", "-A"], cwd=repo, check=True)
    subprocess.run([*git, "commit", "-qm", "SirisOS 12.10.0"], cwd=repo, check=True, env=env)
    assert nr.number(repo) == "12.10.1"
    assert (repo / "docs/apple-app.md").read_text() == "- (12.10.0) first\n- (12.10.1) second\n"


def test_a_workflow_file_is_left_alone_and_refused_before_merging(tmp_path: Path) -> None:
    """GitHub refused the push that numbered 12.74.0: the bot may not change a workflow file, and ci.yml had the token."""
    ci = ".github/workflows/ci.yml"
    repo = _repo(tmp_path, {"one.md": "kind: fix\n\n**Something changed**\n"}, {ci: "# NEXT_VERSION: a check\n"})
    assert nr.in_workflows(repo) == [ci]
    assert nr.number(repo) == "12.9.4"
    assert (repo / ci).read_text() == "# NEXT_VERSION: a check\n"
    assert nr.in_workflows(ROOT) == []
