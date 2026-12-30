"""scripts/ci_tested.sh: main skips a check only when the same files passed it in their pull request."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
GH = """#!/usr/bin/env bash
case "$2" in
  */commits/main1/pulls) echo "$PR_HEAD" ;;
  */commits/main1) echo "$MAIN_TREE" ;;
  */commits/head1) echo tree1 ;;
  */commits/head1/check-runs*) printf 'backend\\nweb\\n' ;;
  *) echo "gh: not found" >&2; exit 1 ;;
esac
"""


@pytest.mark.parametrize(("commit", "head", "tree", "checks", "answer"), [
    ("main1", "head1", "tree1", ["backend", "web"], "true"),
    ("main1", "head1", "tree2", ["backend", "web"], "false"),  # main had moved on
    ("main1", "head1", "tree1", ["backend", "production-container"], "false"),  # one hadn't passed
    ("main1", "", "tree1", ["backend"], "false"),  # pushed without a pull request
    ("other", "head1", "tree1", ["backend"], "false"),  # GitHub gave no answer
])
def test_only_the_same_files_that_passed_are_skipped(tmp_path, commit, head, tree, checks, answer):
    gh = tmp_path / "gh"
    gh.write_text(GH)
    gh.chmod(0o755)
    env = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "GITHUB_REPOSITORY": "o/r", "PR_HEAD": head, "MAIN_TREE": tree}
    out = subprocess.run([ROOT / "scripts/ci_tested.sh", commit, *checks], env=env, capture_output=True, text=True, check=True)
    assert out.stdout.strip() == answer
