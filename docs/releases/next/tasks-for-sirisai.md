kind: feature

**Ask SirisAI what you need to do today, and your tasks are in the answer.**

- "What do I need to do today?" and "what's my plan for tomorrow?" now include your SirisOS tasks: due that day, and what's overdue. Work tasks are left out at the weekend, as on Home.
- It needs SirisAI 4.106.0. Nothing changes on screen here.

**For the record**

- `GET /api/v1/facts?topic=tasks` (read only, already open to SirisAI's service key): `overdue`, `today` and `week`, each with title, due, time, area and list. Notes on a task aren't sent.
