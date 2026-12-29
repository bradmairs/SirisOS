kind: fix

**A readiness score without last night's sleep says so**

- **When you didn't wear the Watch, or the night isn't in yet, readiness is labelled "Without last night's sleep".** A line under it says which of the two it is, and whether HRV or resting heart rate are from the day before. It's on Health, Home and the brief.
- **The gym card, the wrap-up, training notes and the phone widget say it too**, wherever they show the score.
- **Past mornings are marked** under the readiness trend and in Earlier sleep tags.

![A readiness score labelled Without last night's sleep](images/readiness-without-sleep.jpg)

How the score is worked out hasn't changed. Needs SirisAI 4.137.5 or later; with an older one nothing is labelled.

For the record: SirisAI adds `without_sleep` to `readiness` when it's read, so mornings already kept are labelled without being scored again. Scores My SETSTRA sent are labelled when what it sent has no sleep in it.
