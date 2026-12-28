kind: fix

**Notifications no longer tick your habits**

![Habits, each waiting for its own tick](images/habits-unticked.jpg)

- **Fixed: the evening notification ticked every habit at once.** "4 habits left today" had one **Done** button, and pressing it marked all four as done, without saying so. The button's gone: it's only a reminder now, and tapping it opens Habits, where you tick each one you did. Pressing Done on an older notification ticks nothing.
- **Fixed: yesterday's ticks could show in the morning.** With SirisOS left open overnight, or opened without a connection, habits looked done until the list was fetched again. They now clear at midnight.
- **Fixed: a habit ticked offline counts for the day you ticked it,** not the day your phone reconnects.
- A meditation habit still ticks itself from Apple Health's mindful minutes.
- Ticks already saved are left as they are, as SirisOS can't tell which you meant. Undo any you didn't do in **Health → Habits**.
