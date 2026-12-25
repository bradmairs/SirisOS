kind: fix

**Mornings are dated today, not yesterday, and the parts SirisOS is built on have their security updates.**

**The right day before 11am**

- SirisOS's container ran on UTC, which is still yesterday in Melbourne until 10 or 11 in the morning. Some things saved before then got the day before's date: Apple Pay spends on Budget, car expenses and trips, gift ideas, and site visit tasks. So did the pages that work out "today" for tax, career, meals and the week.
- The same went for a few buttons on the web: progress photos and body measurements in SETSTRA, "Caught up today" for people, and finishing a step of a career plan. SETSTRA's calendar opened on last month on the first morning of a new one.
- Entries already saved keep the date they have. If a morning's Apple Pay spend is a day early, change it on Budget.

**Yesterday's new features, put right**

- **Hot day plan:** after a hot night it could say to close the windows by 12am. It now goes from the coolest hour on. On the day itself it no longer suggests a run at an hour that's gone, and "too hot to run" gives the coolest temperature rather than the warmer of the two hours.
- **Hot day plan and plants:** one missed weather answer hid the card for half an hour. The last forecast now stands, and it's asked for again in two minutes.
- **Shoes and boots:** a pair you removed and added again starts with its workouts, rather than losing them. Moving "In use since" later lets go of the workouts before it, except ones you put on that pair yourself.

**Security updates**

- FastAPI, Starlette, pypdf, asyncssh, cryptography, h2, PyJWT and python-multipart on the server, and React Router on the web. No known security problems are left in what the server or your browser runs. The tools that only build and test SirisOS still have some.
- FastAPI can now report requests to a monitoring service. That's switched off, and a test keeps it off.

**For the record**

- `app/clock.py` sets the process's time zone from `SIRISOS_TIMEZONE`, so nothing changes in the deploy files.
