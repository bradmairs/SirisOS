kind: feature

**What's new shows pictures, not just words**

- **Screenshots of what changed.** Home's What's new card can show a picture of a new feature, with a line saying what it is.
- **The newest one with a picture is already open.** The others open with a tap, and only load their pictures then.
- **Pictures for recent updates too:** the toothbrush goal, Your week together, body measurements and the keyboard shortcuts.
- **In the iPhone app as well,** as it shows the same card. There's nothing to update in the app.
- The pictures use made-up sample data, never your own.

![What's new, with a picture](images/whats-new-pictures.jpg)

**For the record**

- A release note gets a picture with a line of its own, `![What it shows](images/<name>.jpg)`, from `docs/releases/images`. `npm run shots` takes them from the real screens (`apps/web/scripts/release-shots.mjs`).
- `GET /api/v1/updates/new` has `pictures` for each version, served by `GET /api/v1/updates/new/pictures/{name}`. The visual check's sample data moved to `scripts/fixtures.mjs`, which both scripts use.
- The test of `GET /api/v1/updates/new` in `tests/test_notices.py` now expects `pictures` too (empty there).
