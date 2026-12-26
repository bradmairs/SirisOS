kind: feature

**Apple Reminders is your one task list, and SirisOS's Tasks page is a view of it.**

- **Done in one place is done in both.** Tick, add, change or delete a task on Tasks or in Reminders. If both changed, Reminders wins.
- **Your open SirisOS tasks are copied across once**, into your default Reminders list. A card on Tasks shows that each one got there, and can undo the move.
- **All your Reminders lists show on Tasks**, by day, by list or by project.
- **New tasks go to your default list:** "remind me to…", tomorrow's top 3 from the wrap-up, and the ones SirisOS makes itself.
- **Reminders gives the alerts**, so nothing buzzes twice. If a task with a time hasn't reached Reminders yet, SirisOS alerts for it.
- **Reminders are sorted into your projects**, inside SirisOS only. Nothing is moved, renamed or tagged in Reminders. SirisAI's guesses are paler: change one on its row and it stays as you set it.
- **Nothing is lost.** SirisOS keeps a copy of every task it moved. If many reminders vanish at once, it keeps them and asks first.
- **Needs app 0.28.0**, which asks to use Reminders the first time you open it. Until you allow it, Tasks works as before.

![Tasks from every Reminders list, with projects](images/reminders-tasks.jpg)

![How the move went, task by task](images/reminders-move.jpg)

**For the record**

- Only the iPhone can reach Reminders, so the app carries changes across: when you open it, straight away while it's open, and in the background when iOS allows. With Apple's push key set, SirisOS also wakes the app silently when something's waiting. A change made in a browser can still take a while.
- The app sends everything in Reminders and SirisOS compares it with what both had last time (`app/tasks/reminders.py`, `POST /api/v1/tasks/reminders/sync`). A link in each reminder it makes, matching by name and date, and a record of what was deleted stop doubles when a sync is cut off.
- Repeats SirisOS has no name for, like every 3 months, are Reminders' own and show in words.
- Reminders you ask SirisAI itself for, in its chat, are still SirisAI's.
- Tasks added from a project's page keep the project in its own field, not in the notes, so Reminders doesn't show it.
- New files: `reminders.json` and `tasks-before-reminders.json` (the last 5 copies). New settings, optional: `SIRISOS_REMINDERS_PATH`, `SIRISOS_REMINDERS_COPY_PATH`.
- Tested with a simulated iPhone, including syncs cut off part-way, not with a real one.
