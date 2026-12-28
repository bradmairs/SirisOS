kind: feature

**Look back at your sleep tags and change them**

- **Health, Sleep, Earlier sleep tags** lists each night with its tags, the hours you slept, readiness and how rested you felt. Tap a night to change its tags. Show more for eight weeks, or use Go to for any night in the last year.
- **A later change counts.** That morning's readiness, what affects your sleep, your sleep insights and My SETSTRA all follow it.
- **Clear my answers for this night** takes back what you said, so the night goes by Apple Health again. Turning a tag off is a real no.
- The report for your GP now goes by your Alcohol tag for drinks a day: off means none, and on with no number counts as two, as readiness does.

![Earlier sleep tags, with one night open](https://raw.githubusercontent.com/bradmairs/SirisOS/main/docs/releases/images/earlier-sleep-tags.jpg)

For the record: needs SirisAI 4.135.0. `GET /api/v1/health/tags/history` is new, and `PUT /api/v1/health/tags` takes null to take an answer back.
