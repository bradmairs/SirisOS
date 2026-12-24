"""Give each merged change its version number, on main.

A pull request no longer picks its own number: two sessions kept claiming the same one. It adds a note instead,
docs/releases/next/<name>.md, whose first line says how big the change is:

    kind: feature

    **What changed, in a line**

    - ...

Once it's merged, the Release workflow runs this on main. The oldest waiting note becomes the next version: its file
moves to docs/releases/<version>.md, VERSION, the API, the web app and the README follow, and NEXT_VERSION, wherever
the change wrote it (docs, comments), becomes the number.

    python3 scripts/number_release.py          number the oldest waiting note; prints the version, or nothing
    python3 scripts/number_release.py check    (CI) every waiting note has a kind and says something
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KINDS = ("fix", "feature", "section")
TOKEN = "NEXT_VERSION"
WORKFLOWS = ".github/workflows/"  # GitHub never lets the workflow's own token change these, so the number can't go there
# These explain the token, so it stays in them.
PICTURES = "https://raw.githubusercontent.com/bradmairs/SirisOS/main/docs/releases/images/"
KEEP = {"scripts/number_release.py", "scripts/bump-version.sh", "docs/releases.md", "CLAUDE.md",
        "apps/backend/tests/test_number_release.py"}


def bump(version: str, kind: str) -> str:
    s, f, x = (int(p) for p in version.strip().split("."))
    return {"section": f"{s + 1}.0.0", "feature": f"{s}.{f + 1}.0", "fix": f"{s}.{f}.{x + 1}"}[kind]


def read(note: Path) -> tuple[str, str]:
    """A note's kind and its text. Raises ValueError saying what's wrong with it."""
    first, _, body = note.read_text().lstrip().partition("\n")
    m = re.fullmatch(r"kind:\s*(\w+)\s*", first)
    if not m or m.group(1) not in KINDS:
        raise ValueError(f"{note.name}: the first line should be 'kind: fix', 'kind: feature' or 'kind: section'")
    if len(re.sub(r"[\W_]", "", body)) < 10:
        raise ValueError(f"{note.name}: say what changed")
    return m.group(1), body.strip()


def _added(root: Path, note: Path) -> int:
    out = subprocess.run(["git", "log", "-1", "--format=%ct", "--diff-filter=A", "--", str(note.relative_to(root))],
                         cwd=root, capture_output=True, text=True).stdout.strip()
    return int(out) if out else sys.maxsize


def waiting(root: Path) -> list[Path]:
    """Oldest first, by when each reached main."""
    notes = [p for p in (root / "docs/releases/next").glob("*.md") if p.name != "README.md"]
    return sorted(notes, key=lambda p: (_added(root, p), p.name))


def _sub(path: Path, pattern: str, repl: str) -> None:
    text, n = re.subn(pattern, repl, path.read_text(), count=1, flags=re.M)
    if not n:
        raise SystemExit(f"No version line in {path}")
    path.write_text(text)


def _commit(root: Path, rel: str) -> str:
    return subprocess.run(["git", "log", "-1", "--format=%H", "--diff-filter=A", "--", rel], cwd=root, capture_output=True, text=True).stdout.strip()


def _fill(root: Path, rel: str, version: str, not_ours: set[str]) -> None:
    """Write the number over the token, except on lines that came with a change still waiting for its own number."""
    path = root / rel
    blame = subprocess.run(["git", "blame", "--line-porcelain", "HEAD", "--", rel], cwd=root, capture_output=True, text=True).stdout
    commits = re.findall(r"^([0-9a-f]{40}) \d+ \d+", blame, re.M) if not_ours else []
    lines = path.read_text().splitlines(keepends=True)
    known = len(commits) == len(lines)
    path.write_text("".join(line if known and commits[i] in not_ours else line.replace(TOKEN, version) for i, line in enumerate(lines)))


def number(root: Path = ROOT) -> str | None:
    notes = waiting(root)
    if not notes:
        return None
    note = notes[0]
    others = {str(p.relative_to(root)) for p in notes[1:]}
    kind, body = read(note)
    version = bump((root / "VERSION").read_text(), kind)
    while (root / f"docs/releases/{version}.md").exists():  # never write over another release's notes
        version = bump(version, "fix")
    found = subprocess.run(["git", "grep", "-lIz", TOKEN], cwd=root, capture_output=True, text=True).stdout
    # Another change still waiting for its number keeps the token in its own note.
    not_ours = {_commit(root, r) for r in others} - {_commit(root, str(note.relative_to(root))), ""}
    for rel in (f for f in found.split("\0") if f and f not in KEEP | others and not f.startswith(WORKFLOWS)):
        _fill(root, rel, version, not_ours)
    _, body = read(note)
    # The GitHub release is made from this text, and a picture there needs its whole address.
    body = body.replace("](images/", f"]({PICTURES}")
    (root / f"docs/releases/{version}.md").write_text(f"# SirisOS {version}\n\n{body}\n")
    note.unlink()
    (root / "VERSION").write_text(version + "\n")
    _sub(root / "apps/backend/app/main.py", r'^API_VERSION = ".*"', f'API_VERSION = "{version}"')
    _sub(root / "apps/web/src/version.ts", r'^export const APP_VERSION = ".*";', f'export const APP_VERSION = "{version}";')
    _sub(root / "README.md", r"^\*\*Version [0-9.]+\*\* \(\[release notes\]\(docs/releases/[0-9.]+\.md\)",
         f"**Version {version}** ([release notes](docs/releases/{version}.md)")
    return version


def in_workflows(root: Path) -> list[str]:
    out = subprocess.run(["git", "grep", "-lI", TOKEN, "--", WORKFLOWS], cwd=root, capture_output=True, text=True).stdout
    return out.split()


def main(args: list[str]) -> int:
    if args == ["check"]:
        bad = []
        for note in waiting(ROOT):
            try:
                read(note)
            except ValueError as exc:
                bad.append(str(exc))
        bad += [f"{f}: GitHub won't let the number be written in a workflow file, so leave {TOKEN} out of it" for f in in_workflows(ROOT)]
        print("\n".join(f"::error::{b}" for b in bad) or "Release notes are fine.")
        return 1 if bad else 0
    version = number()
    if version:
        print(version)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
