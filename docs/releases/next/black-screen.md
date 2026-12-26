kind: fix

**Fixed: a black screen when you came back to SirisOS.**

- **Health opens when it's reloaded.** When iOS drops a page in the background, it's loaded again by its address. Health's address, `/health`, was also the server's own status check, so you got a line of text on black instead. Opening Health from a notification or a bookmark did the same.
- **The copy kept for no signal is always SirisOS.** One reload of Health in a browser could replace it with that line of text. A bad copy already kept is thrown away.
- **App 0.28.1** has the other half: it checks its page is there each time you come back, and opens it again if it isn't.

**For the record**

- A browser opening `/health` gets the app. Docker, SirisAI, monitors and `curl` get the check as before, and it still fails when SirisOS is down (`deploy/nginx.conf`).
- So it can't happen to another page: every page in `App.tsx` is opened by its address on the built container in CI (`scripts/check_pages.py`), and a test refuses a page whose address the server keeps.
- Nothing to picture: Health looks the same.
