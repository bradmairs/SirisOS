# Releases and versions

SirisOS has one version, in [`/VERSION`](../VERSION): **Section.Feature.Fix**, e.g. `11.2.1`.
The API (`app/main.py`), the web app (`apps/web/src/version.ts`, shown in the
side menu) and a test (`tests/test_version.py`) all follow it.

## Every change brings a note; main gives it a number

A pull request doesn't touch `VERSION`. It adds a note, `docs/releases/next/<name>.md`, saying how big the change is
and what changed. Start one with:

- **Fix** (`scripts/bump-version.sh fix <name>`): a fix or a minor change, e.g. 11.2.1 → 11.2.2.
- **Feature** (`scripts/bump-version.sh feature <name>`): a new feature or a bigger upgrade, e.g. 11.2.1 → 11.3.0.
- **Section** (`scripts/bump-version.sh section <name>`): a significant new section, like Health or SirisGym, e.g. 11.2.1 → 12.0.0.

Where the change mentions its own version (`docs/apple-app.md`, the roadmap, a comment), write `NEXT_VERSION`.

### Pictures in What's new

Home's What's new card (on the web and in the iPhone app) is made from these notes. When a release significantly
changes how SirisOS looks (a redesigned screen, a new section, a new look), show it. Every little change you can see
doesn't need one (Brad's rule, 2026-12-31, replacing his 2026-12-24 one). Add a shot to `apps/web/scripts/release-shots.mjs`, run
`npm run build && npm run shots -- <name>` in `apps/web`, look at the picture, and put it in the note on a line of its
own, above "For the record":

    ![What it shows](images/<name>.jpg)

The pictures live in `docs/releases/images`. This repo is public, so they only ever show sample data, never a
screenshot of a real account. Leave it out for anything smaller.

### The picture history, in Siris

Brad keeps a picture history of how SirisOS has looked, so he can see how far it's come (his ask, 2026-12-30): the note
**"SirisOS Through The Years"** in Siris, newest first. Add to it, without being asked, whenever a release makes a
significant change to how any part of SirisOS looks: a redesigned screen, a new section, a new look across the app. Small
fixes, colour tweaks and wording don't need an entry.

1. **Before you start,** or later from the previous release's tag (`git worktree add <folder> v<version>`, then
   `npm ci && npm run build` in its `apps/web`), picture the screens you're changing:
   `DIST=<that build's dist> npm run ui-history -- <folder>/before / /health …`
2. **When it's done,** the same screens again: `npm run build && npm run ui-history -- <folder>/after / /health …`.
   Sample data only, at the same made-up time, so only the look differs.
3. **Once it's released,** in Siris: put the pictures in `03-Resources/Attachments/SirisOS History/`, named
   `<version> <screen> before.jpg` and `… after.jpg` (about 100 KB each, as they stay in that repo's history), and add an
   entry at the top of the note, under its introduction: the date, the version, a line on what changed, and the pictures.
   Then commit, push and merge as Siris's own CLAUDE.md says.

Once it's merged, the Release workflow gives the note the next number (`scripts/number_release.py`), updates `VERSION`,
the API, the web app and the README, fills in `NEXT_VERSION`, commits that to main and publishes the release. It runs
one at a time, so two sessions can't claim the same number, which they kept doing when each branch picked its own.

Each part counts on its own and never rolls over into the next (11.9.0 plus a feature is 11.10.0), so a change in
the whole number always means a new section.

### The renumbering (2026-11-22)

Until 2026-11-22 versions were decimals (+0.01 and +0.1, which rolled over: 1.9 + 0.1 became 2.0). Brad asked for
whole numbers to mean a new section only, so the whole history was renumbered: each release was judged a section,
a feature or a fix, and counted again from 1.0.0. 10.61 became 11.2.1. Each release's notes say its old number, the
GitHub releases and tags were recreated under the new numbers on the same commits, and
[`renumbering.md`](renumbering.md) lists every old number against its new one.

## Shipping

Changes go to main by pull request and are merged as soon as CI is green, with
no separate sign-off. The
[Release workflow](../.github/workflows/release.yml) then numbers it, tags it `v<version>` and
publishes a GitHub release from its notes.

Older notes from before the hub (0.4.x) are kept in `docs/releases/`.
