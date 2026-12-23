kind: feature

**Your week, together: a card in Health with recovery, training, sleep and body measurements side by side.**

- **Your week, together** is on Health's Today tab. Each of the four shows your last 7 days against the 4 weeks before, with a small line of the last 8 weeks.
- **It points out what you'd miss by looking at one at a time:** your waist coming down while your lifts go up, training climbing while recovery drops, or less sleep pulling recovery down. It says so when nothing stands out.
- **Lifts** go by each exercise's best estimated one-rep max in the last 4 weeks against the 4 before, for exercises you did in both.
- **Body** takes your latest weight, body fat and measurements against about a month earlier. A change too small to trust is called steady. Weight, waist and body fat always show; the others only when they've moved.
- It needs a couple of weeks of data for each part, and leaves out any it doesn't have. It's hidden in guest mode.
- **Ask SirisAI about it** shows on the card once SirisAI can read it, which comes with a SirisAI update.

**For the record**

- `GET /api/v1/health/week` (`app/health/week.py`), read only. SirisAI's service key can read it too. The rules decide what's pointed out; no model is involved.
- New measurements are picked up by themselves (any number on `Measurement`).
- Tests: `tests/test_health_week.py` and `HealthWeek.test.tsx`.
