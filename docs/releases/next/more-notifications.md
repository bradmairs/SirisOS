kind: feature

**Notifications for everything SirisOS knows about, a choice for each one, and some you can answer by typing.**

- **New ones, 24 in all:**
  - **Security:** a passkey or device added or removed, password sign-in turned back on, and too many wrong sign-ins.
  - **SirisOS:** an update that's gone in, a new version waiting, and an app that's working again.
  - **Health and habits:** last night's sleep and readiness, sleep owed building up, habits left this evening, and a habit's run or goal.
  - **Training and goals:** new bests, a workout you missed, a lighter week that's due, a year goal reached, and a new hike or your longest walk.
  - **Work:** time for a break, a site visit left open, and CPD behind pace.
  - **Money and home:** a budget line that's gone over, spends to sort, tonight's dinner, today's tasks, a day of heavy power use, and what's left to pack.
  - **Looking back:** this week a year ago, and how a decision turned out.
- **Answer without opening anything** (app 0.27.0): type the odometer reading, reply to SirisAI, or say how a decision turned out, all in the notification. More of them have buttons too: habits, the work timer, out-of-office, catch-ups, returns and the garden.
- **A choice for each** (Inbox → Notifications → Every notification): Automatic, Always, Roundup only or Off, before it first comes.
- **Fixed: some never arrived, or came too late.** "Did you mean to?" and "Usually comes next" never reached your iPhone. Lights out, plants, the odometer, the work timer and finished appliances could wait for the next roundup, hours later.
- **Fixed: buttons went missing** from a notification that had waited while you were asleep, busy or away.

![Every notification, grouped, with a choice for each](images/every-notification.jpg)

**For the record**

- The new ones are in `app/push/events.py`, each with its own switch on the Jobs page. They follow the same rules as the rest: quiet while you sleep or are in a meeting, the daily cap and the roundups. Only security ones are urgent.
- Nothing warns you before a bill: that was offered before and passed over.
- A typed answer needs the app's own sign-in as well as the notification's token, and the iPhone asks to be unlocked first. Older apps aren't sent those buttons.
- "Always" now means straight away. It used to wait for the roundup like the rest.
- One that's no use any more is dropped, not sent late: tonight's dinner after 8 pm, for example.
- `PUT /api/v1/push/app` takes `replies` and answers with `categories`; `POST /api/v1/push/act` takes `text`. New file: `push-events.json`. New setting, optional: `SIRISOS_PUSH_EVENTS_PATH`.
- Tried with sample data. Typed answers need app 0.27.0, which comes separately.
