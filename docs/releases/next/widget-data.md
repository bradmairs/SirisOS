kind: feature

**The server half of six new iPhone widgets: Tasks, Energy, Plants, Bin night, How rested and Quick actions.**

- **What they need from here:** your next tasks, the day's energy, the plants to water and the next bins, sent with what the widgets already read.
- The widgets themselves come with app 0.25.0. Nothing changes on the web, so there's no picture for this one.

**For the record**

- `GET /api/v1/glance/app` adds `task_list` (at most 8: overdue, today, then the week), `energy`, `plants` (`of`, `due`, `next`) and `bins`. Every field it had is unchanged, so older apps carry on. `GET /api/v1/glance` (Scriptable's) is unchanged.
- Readiness and energy come from one ask of SirisAI, so the widgets cost it no more than before.
- `POST /api/v1/plants/watered` and `POST /api/v1/health/rested` are now in the app's contract test.
