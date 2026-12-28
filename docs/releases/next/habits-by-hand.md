kind: fix

**One press can't tick all your habits**

![Habits, each waiting for its own tick](images/habits-unticked.jpg)

- **Fixed: the evening notification could tick every habit at once.** "4 habits left today" had one **Done** button, and pressing it marked all four as done, without saying so. It has no button now: tap it to open Habits and tick each one you did. With only one habit left, the button says **Tick it**. Pressing Done on an older notification ticks nothing.
- **Fixed: yesterday's ticks could show in the morning.** With SirisOS left open overnight, or opened without a connection, habits looked done until the list was fetched again. They now clear at midnight.
- **Fixed: a habit ticked offline counts for the day you ticked it,** not the day your phone reconnects.
- A meditation habit still ticks itself from Apple Health's mindful minutes.
- Ticks already saved are left as they are, as SirisOS can't tell which you meant. Undo any you didn't do in **Health → Habits**.
