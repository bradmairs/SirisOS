kind: feature

**A 2027 goal for your electric toothbrush, counted from Apple Health.**

- **Use my electric toothbrush at least 80% of nights** is added to your 2027 goals, under Health. It counts itself from toothbrushing in Apple Health, starting on 1 January.
- **Only the night brush counts:** one from 5pm, or before 4am for a late night, which is still the night before. A brush in the morning doesn't, and twice in a night is one night.
- **It shows the share of nights so far,** such as "9 of 11 nights". Tonight only counts once you've brushed, so it never drags the figure down during the day.
- **Tonight** ticks a night yourself, for when the toothbrush didn't sync.
- Behind, it says how many of the next 7 nights bring it back to 80%.
- Any goal can be tracked this way now: "stretch on 60% of days" becomes a share of days.
- It needs the SirisOS iPhone app 0.22.0 (allow Toothbrushing when it asks) and the SirisAI version that keeps toothbrushing.

**For the record**

- A new `per: "share"` and `source: "brushing"` for goal measures (`app/goals/measures.py`), from SirisAI's `brushed_night` by day. The goal is seeded once with its own mark (`seed:2027:toothbrush`), so deleting it keeps it away.
- `tests/test_sleep_goals.py` now expects this goal after the two 2027 sleep goals.
- Tests: `tests/test_toothbrush_goal.py` and `GoalsShare.test.tsx`.
