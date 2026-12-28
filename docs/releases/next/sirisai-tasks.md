kind: feature

**SirisAI can add, tick off and move your tasks, and Apple Reminders follows.**

- **Just ask, once SirisAI is updated too:** "add a task to call the bank on Friday", "tick off call the bank", "move book the car in to Monday".
- **Those three things only.** It can't delete a task or change its words, and everything else in SirisOS stays read-only to it.
- **You can see and undo it.** Each change is on the Changes page as SirisAI's.

**For the record**

- `app/service_key.py` opens `POST /api/v1/tasks`, and `/done` and `/snooze` for SirisOS's own tasks, to the service key (ADR 110, amended). `/snooze` takes an optional `time`. `GET /api/v1/facts?topic=tasks` gives ids, later and undated tasks and `done_today`; with `q` it finds work tasks at the weekend too.
