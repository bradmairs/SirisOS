kind: feature

**Quick buttons for your servers, and SirisOS asks for the server's password when it needs one.**

- **Server buttons,** on Home and on Status: Restart, Shut down, Wake, Update and Service for each server. Restart and Shut down can wait 5 minutes to an hour, and Status says when one is waiting and can cancel it. Service lists what's running there, failed ones first, and restarts the one you pick.
- **It asks for the server's password** where it used to say it needed passwordless sudo: these buttons, SirisAI's cards, Allow in the chat, and jobs in a system cron file. Type it and it carries on. It's used once and never kept, and a server that allows it without a password never asks.
- **SirisAI's PIN is asked for too.** With a PIN set in SirisAI, Restart on Status and Allow in the chat were refused, with nowhere to type it.

![Server buttons](images/server-buttons.jpg)

![Asking for a server's password](images/server-password.jpg)

**For the record**

- Needs SirisAI with `sudo_password` (its 4.81.0). An older one still says it needs passwordless sudo, and Service says to update it.
- `apps/web/src/api/approval.ts` and `components/SecretPrompt.tsx`: a 403 starting `pin_required` or `sudo_required` asks, then sends the same request again. What's typed stays in memory for that request: it's never stored, queued offline, logged or put in the activity list. `sirisai_api.with_secrets` passes it on.
- `POST /api/v1/server-power` also takes `cancel`, `updates` and `service`, and `delay_minutes`. `GET /api/v1/server-power/{server}/controls` is new. All still need the 2FA key.
- A notification's own page doesn't take a password, as it works signed out: it says to open the card in SirisOS.
