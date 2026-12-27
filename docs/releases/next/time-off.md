kind: feature

**Home stays out of work over the Christmas and New Year break, then goes back by itself on Wednesday 6 January.**

- **The break is already in, to 5 January.** Until then, weekdays on Home run as they do at a weekend: no Work card, and the tab bar doesn't pick Work by the time of day.
- Work tasks stay off Home, its day plan, the widgets and the morning tasks message, and the end-of-work wrap-up doesn't remind you. They're still on the Tasks and Work pages, and a work task you gave a time still alerts you.
- **Time off is yours to change.** On Home, tap Times of day to move the dates, remove them, or add other days off.
- Your working hours, timesheet and flexi balance don't change.

![Time off, in Times of day](images/time-off.jpg)

**For the record**

- `time_off` on `GET` and `PUT /api/v1/home/schedule`: a list of `{start, end}`, both days included. A page from before this version leaves it out, and what's saved is kept.
