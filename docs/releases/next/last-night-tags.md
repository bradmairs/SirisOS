kind: feature

**Last night's tags, beside How rested: awake for over an hour, too many wake-ups and more.**

- **Six new tags about the night itself,** ticked for you from Apple Health: awake over an hour, woke 3+ times, slow to fall asleep, late to bed, awake early and little deep sleep. Tap any to change it.
- **It says why:** how many times you woke, the longest, and how long you were awake in all.
- **How many wake-ups are too many is learned from you.** It starts at 3. Once enough mornings are rated, it's the number from which you've felt clearly less rested.
- **What's costing your sleep** now has "In the night", with how much less rested those nights left you.
- A tag that never applies goes by itself, as the others do.
- Needs the SirisAI update that came out with this one. App 0.24.0 sends your last 120 days again by itself, so older nights get their wake-ups.

![Last night's tags](images/last-night-tags.jpg)

**For the record**

- A wake-up is 5 minutes or more awake. Late and early are an hour off your usual times; slow is over 30 minutes to fall asleep, known only when time in bed was recorded; little deep sleep is under 10% of the night.
- `GET /api/v1/health/tags` passes on `night` for each tag, and a `night` line for the date.
