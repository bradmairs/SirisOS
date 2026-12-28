kind: feature

**SirisAI can delete a task or reminder when you ask it to**

- **Just ask, once SirisAI is updated too:** "delete the bank task", "cancel the call Mum reminder", and it goes from Apple Reminders as well.
- **One at a time, and only when you ask.** It still can't change a task's words or notes.
- **You can get it back.** Each one is on the Changes page as SirisAI's, with Undo.

**For the record**

- `app/service_key.py` opens `DELETE /api/v1/tasks/sirisos:<id>` to the service key (ADR 110, amended). `GET /api/v1/facts?topic=tasks` says whether each task is `plain`: nothing would be lost by adding it again.
