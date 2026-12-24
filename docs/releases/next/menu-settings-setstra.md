kind: feature

**Settings in the menu, SirisGym is SETSTRA everywhere, and two Setup features you don't want are gone.**

- **Settings is in the menu** (top left, under More). In the iPhone app it opens the app's own settings, so there's no need to hold the icon on your Home Screen. In a browser it goes to SirisOS's notification settings.
- **SETSTRA, not SirisGym,** wherever the old name still showed: workouts in Health (the ones already saved too), goals, Changes, the check list and the messages. The iPhone and Watch apps change with their own update. Your Siri Shortcut keeps working: its key and header are the same.
- **Off-site backup and Outside watchdog are removed,** from Setup, the backups card and Background jobs. You hadn't set either up, so nothing stops: the nightly backups in the house, their copy to the NAS and the weekly restore check carry on as they were.

![Settings in the menu](images/menu-settings.jpg)

**For the record**

- Removed: `app/backup/offsite.py`, `app/watchdog.py`, `/api/v1/backups/offsite*`, `scripts/offsite-restore.py`, and the `SIRISOS_OFFSITE_*` and `SIRISOS_WATCHDOG_URL` settings (ignored if they're still in `.env`). Their tests went with them.
- Internal names stay: the `X-SirisGym-Key` header, the `sirisgym` source, and `gym.json`.
