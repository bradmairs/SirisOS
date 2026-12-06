# The iPhone and Apple Watch apps

The native SirisOS apps live in **`bradmairs/SirisOS---Apple`** (private). They're the SirisOS iPhone app and SirisGym on
the Apple Watch. They talk only to this server. They ship separately, through Xcode Cloud and TestFlight, so a phone can
run an older or newer app than the server. This page is how the two stay in step, whichever session changes them.

## Versions

- **The handshake:** the app sends its version when it pairs and each time it signs in (`app_version`). The server
  answers with `server_version` and `app_min_version`.
- **The app's warning:** if this server is older than the app needs, the app says "Update SirisOS on the server". If
  the app is older than `app_min_version`, it says "Update the app from TestFlight".
- **The server's warning:** Security → iPhone and Watch apps shows each device's app version, and flags an old one.
- **Raise `APP_MIN_VERSION`** (`apps/backend/app/devices/service.py`) only when a server change really needs a newer app.

## The contract

`apps/backend/tests/test_apple_contract.py` walks through what the app does. It sends exactly what the app sends and
checks every field the app reads.

**If it fails, the change would break phones that haven't updated.** Don't just edit the test:
- keep the old route or field;
- or add the new one beside it, and drop the old one only once `APP_MIN_VERSION` has moved past every app that used it.

Adding a route or field is always safe.

## For the app

A SirisOS change that should also show up in the app goes on this list, in any session (Local, Cloud or the Apple one).
That means a new feature, a changed screen, or a new route the app could use.

The SirisOS-Apple session reads this list, builds what it can, and ticks items off with the app version they shipped in.
A change that's server-only (jobs, integrations, the engineering tools) doesn't need a line here.

- [x] (12.21.0) Pairing: app 0.1.0
- [x] (12.22.0) Version handshake: app 0.1.0
- [x] (12.21.0) SirisGym today's plan, Watch workout, saving a session: app 0.1.0
