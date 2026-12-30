#!/usr/bin/env bash
# Were these exact files already tested in their pull request? Then main needn't run the same checks again.
#   scripts/ci_tested.sh <commit> <check>...   prints true or false
# True only when the pull request's last commit holds the same files as the commit on main, and each check named passed
# there. Anything else, including an answer GitHub doesn't give, is false, so the checks run.
set -uo pipefail
commit="$1"; shift
repo="repos/$GITHUB_REPOSITORY"
no() { echo "$1: running the checks." >&2; echo false; exit 0; }

head="$(gh api "$repo/commits/$commit/pulls" --jq '[.[]|select(.merged_at)][0].head.sha // empty')" || no "Couldn't look up the pull request"
[ -n "$head" ] || no "No merged pull request"
here="$(gh api "$repo/commits/$commit" --jq .commit.tree.sha)" && there="$(gh api "$repo/commits/$head" --jq .commit.tree.sha)" || no "Couldn't compare the files"
[ -n "$here" ] && [ "$here" = "$there" ] || no "main had moved on since the pull request"
passed="$(gh api "$repo/commits/$head/check-runs?per_page=100" --jq '.check_runs[]|select(.conclusion=="success")|.name')" || no "Couldn't read the pull request's checks"
for check in "$@"; do
  grep -qxF "$check" <<<"$passed" || no "$check didn't pass in the pull request"
done
echo "The same files passed in the pull request." >&2
echo true
