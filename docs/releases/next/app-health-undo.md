kind: fix

**The iPhone app has its own Health screen, shake to undo and every old night of sleep, in app 0.26.0.**

- Nothing changes in SirisOS itself. The two routes the app now relies on (`GET /api/v1/health` and `GET /api/v1/changes`) are in its contract test, so a change here can't break them.
