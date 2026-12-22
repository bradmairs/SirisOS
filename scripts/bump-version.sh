#!/usr/bin/env bash
# Start the release note for a change (docs/releases.md). The number itself is given on main once it's merged, so two
# branches can't claim the same one:
#   scripts/bump-version.sh fix home-loads-twice      # a fix or minor change
#   scripts/bump-version.sh feature whats-new-card    # a new feature or bigger upgrade
#   scripts/bump-version.sh section health            # a significant new section (like Health or SirisGym)
# (patch, minor and major still work, as fix, feature and section.) Write NEXT_VERSION wherever the change mentions its
# own version; it becomes the number.
#   scripts/bump-version.sh rebase    # only for a branch from before this that still carries its own number
set -euo pipefail
cd "$(dirname "$0")/.."

kind="${1:-}"
case "$kind" in
  rebase) git fetch -q origin main; exec python3 scripts/rebase_version.py origin/main ;;
  patch) kind=fix ;; minor) kind=feature ;; major) kind=section ;;
  fix|feature|section) ;;
  *) echo "usage: scripts/bump-version.sh fix|feature|section <short-name>" >&2; exit 1 ;;
esac
name="$(printf '%s' "${2:-change-$(date -u +%Y%m%d-%H%M%S)}" | tr '[:upper:] ' '[:lower:]-' | tr -cd 'a-z0-9-')"
note="docs/releases/next/$name.md"
[ -e "$note" ] && { echo "$note is already there" >&2; exit 1; }
mkdir -p docs/releases/next
printf 'kind: %s\n\n****\n\n- \n' "$kind" > "$note"
echo "Fill in $note. It gets its number when it's merged."
