# Working on SirisOS

Read [README.md](README.md) (the handover) and [docs/roadmap.md](docs/roadmap.md) first.

## Versions and shipping (Brad's standing instructions)

- **Bring a release note in every pull request; don't pick a version number.** Versions are **Section.Feature.Fix**
  (e.g. 11.2.1), Brad's rule since 2026-11-22: `scripts/bump-version.sh fix <name>` for a fix or minor change;
  `scripts/bump-version.sh feature <name>` for a new feature or a bigger upgrade; `scripts/bump-version.sh section <name>`
  only for a significant new section, like Health or SirisGym. Fill in the `docs/releases/next/<name>.md` it starts, and
  write `NEXT_VERSION` where the change mentions its own version. The number is given on main after the merge (Brad's
  choice, 2026-12-23), so sessions can't clash. See [docs/releases.md](docs/releases.md).
- **Pictures only for significant look changes** (Brad's rule, 2026-12-31, replacing his 2026-12-24 one): a release note has a
  screenshot when the release significantly changes how SirisOS looks (a redesigned screen, a new section, a new look), not for
  every little change you can see. How, and with sample data only: "Pictures in What's new" in [docs/releases.md](docs/releases.md).
- **Keep the picture history** (Brad's rule, 2026-12-30): when a release significantly changes how any part of SirisOS looks,
  add before and after pictures to "SirisOS Through The Years" in Siris. How: "The picture history, in Siris" in
  [docs/releases.md](docs/releases.md).
- **Merge to main automatically**: open the pull request, wait for CI to go green, then mark it ready and merge it (squash) without asking. Fix red CI first; never merge red.
- **Only light Linux checks on GitHub** (Brad's rule, 2026-12-31: don't use its free limit up too fast). `ubuntu` machines only,
  never macOS, Windows or a larger runner; Apple builds stay on Xcode Cloud. Don't repeat a check: main skips the ones the same
  files passed in their pull request (`scripts/ci_tested.sh`), and the visual check runs only when `apps/web` changes.
  Run everything here first (`VISUAL=1 scripts/check.sh`), so one push is enough.
- After the merge, `.github/workflows/release.yml` numbers the change, tags `v<version>` and publishes the GitHub release by
  itself. Pull main before starting the next branch.

## A changed rule applies to the past too (his rule since 2026-12-25)

When how something is worked out changes (recovery, effort, readiness, energy, records), work out again everything already
saved from the old way, on the first start after the update, and test it. Never change what Brad logged himself. Say in the
release note what was updated.

## Suggestions: don't offer one again once Brad has passed it over (his rule since 2026-12-04)

When Brad picks from a list of suggestions, the ones he didn't pick are declined: don't suggest them again, or anything
close to them, unless he brings it up himself. Add each round's declined ones here. Declined so far:

- SirisGym: interval timers, tempo, mobility, suggestions for an empty workout, workout pace, an iPhone companion app.
- Work: a timesheet export, CPD from the timesheet.
- 2026-12-04, first round: meeting prep just before an event; "tomorrow, ready tonight" (a checklist for tomorrow at
  wrap-up); a tax time pack (receipts matched to bank lines); the iPhone's Focus driving SirisOS.
- 2026-12-04, second round: learning how long things take; big bills saved for in advance; protecting next week's focus
  time; "can I afford this?".
- 2026-12-04, third round: an evening plan for tomorrow (a repeat of "tomorrow, ready tonight", which is what prompted
  this rule); bills before they hit (warnings before a bill and price changes); medication and supplement reminders.
- 2026-12-05, SirisGym: a picture to share after a workout.
- 2026-12-05: snap a letter (photograph post for SirisAI to file and act on); a view for Dom (a shared household view);
  long weekends and leave (planning leave around public holidays).
- 2026-12-16, Work: notes while you work filed by SirisAI onto the project's notes in Siris; the wrap-up pre-filled
  from the day's tracking.
- 2026-12-22: trying one change for two weeks to see its effect on sleep or recovery; dinners that suit training days;
  keeping blood test results; dinners that use up food; a super tracker; an emergency page.
- 2026-12-23: loading Home's lower cards only as he scrolls ("load them at once"); a text size setting ("keep it how it is").
- 2026-12-24, removed because he doesn't want them: off-site (cloud) backup; an outside watchdog (healthchecks.io).
- 2026-12-25, taken back out after he tried them: a shorter menu that folds away what he uses less; Health and Tasks as the
  iPhone app's own screens (SirisOS's pages stay).

## The iPhone and Watch apps (Brad's rule since 2026-12-06)

SirisOS has native apps in `bradmairs/SirisOS---Apple`, and Brad wants every improvement on both the server and the app,
whichever session makes it. See [docs/apple-app.md](docs/apple-app.md).

- **Never break the app's routes.** `tests/test_apple_contract.py` is the contract. A failure means phones on the
  current app would break.
- **Add user-facing changes to the list.** When you add or change something people use (a feature, a screen, a field the
  app could show), add a line under "For the app" in `docs/apple-app.md`, with the version. The Apple session builds it
  in the app.
- **In the Apple session,** start by reading that list. Make any server change the app needs here, as its own PR and
  version, before the app PR.

## Checks before pushing

- Backend: `cd apps/backend && pytest -q`
- Web: `cd apps/web && npx tsc -b --noEmit && npm test`
- Both at once: `scripts/check.sh` (`VISUAL=1` adds the visual check). Turn on the pre-push hook once per clone so it runs before every push: `git config core.hooksPath .githooks`.

## Siris: record what you build (Brad's standing instruction)

Siris is Brad's second brain, the private repo `bradmairs/Siris-Second-Brain`, and his manual for rebuilding everything. When a session in this repo builds, changes, deploys or retires a feature, record it in Siris before finishing, without being asked:

- Follow `plugins/siris-brain/skills/learn/SKILL.md` in that repo. In a cloud session, attach it first (owner `bradmairs`, repo `Siris-Second-Brain`, push access). Always write through its engine (`tools/brain.py learn`), never by editing notes directly, then commit and push.
- Add to this app's note, **"SirisOS"**, so it gets a dated update instead of a duplicate.
- Capture what changed and why, the version, how to deploy or update it, the settings that matter (names only), and lessons learned. Never write secrets.
- End your reply with one line, e.g. `🧠 Siris learned: [[SirisOS]] (updated)`.
