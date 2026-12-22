# Release notes waiting for a number

One file per change, started with `scripts/bump-version.sh`. Merging a change to main gives its note the next version
number and moves it up a folder ([how it works](../../releases.md)). This file stays, so the folder is never empty: git takes
an emptied folder for a renamed one, and the next branch's note would conflict.
