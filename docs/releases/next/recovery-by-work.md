kind: feature

**Muscle recovery that starts from how much you did, ready for My SETSTRA 0.98.**

- After a few easy sets, a muscle no longer drops to 0% on the SETSTRA page. It starts where My SETSTRA says that workout left it, so the two show the same number.
- It needs My SETSTRA 0.98. Until your iPhone has it, nothing changes.

**For the record**

- `PUT /api/v1/gym/setstra/recovery` takes an optional `start` (0 to 100) for each muscle. An older app doesn't send it, and it counts as 0, as before.
- A workout logged in SirisGym after the app's last report still goes by SirisGym's own rule, which starts at 0.
- Tested: `tests/test_setstra_recovery.py`. No picture, as it looks the same.
- Nothing saved needs working out again: recovery is always worked out as it's shown. CLAUDE.md now says a changed rule applies to the past too.
