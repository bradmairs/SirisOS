kind: feature

**Restart a server from Status, add cron servers here, and Fix it checks that it worked.**

- **Server power,** on Status: restart, shut down or wake each server SirisAI looks after. Every one asks first and needs a code from your authenticator app. SirisAI tells you when a server is back.
- **Add or stop showing a server on the Cron tab.** It used to mean going to SirisAI. You need your code, and SirisAI's PIN if you've set one. Jobs on a server you stop showing keep running.
- **"Did that work?"** After Fix it on an app that's down, SirisOS asks the app itself, for up to 20 seconds. The card only goes when the app answers. If it doesn't, the card stays and says so.
- **Fewer tabs in Reviews.** Ask your life is now at the bottom of Timeline, and Weekly Review opens from a link on Wrap Up. Both are still in search.
- **Quicker cards.** The weekend plan and training ask for the weather, calendar and health side by side, not one after another. The bigger gain is in SirisAI, which now remembers your calendar.
- **Problems leave a trace.** 104 places that carried on after an error without a word now write a line in SirisOS's log, at most once an hour each. Keys in web addresses are left out.

![Server power](images/server-power.jpg)

![Adding a cron server](images/cron-add-server.jpg)

**For the record**

- `app/serverpower/` goes through SirisAI's `ssh_power` and `ssh_wake`, one named server at a time, with the key from `POST /api/v1/cron/unlock`. SirisAI needs the servers in `SIRISAI_SSH_HOSTS`, and an account allowed to restart without a password.
- `POST /api/v1/cron/hosts` and `/hosts/remove`. The PIN is passed to SirisAI and never kept.
- `app/quiet.py`, and a test that no `except Exception` is silent. SirisOS's log lines now have a time and a level.
- `app/attention/fixes.py` `works()`.
