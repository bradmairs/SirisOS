kind: feature

**What you log counts in readiness: drinks, how rested you feel and symptoms.**

- **Alcohol takes points off the next morning:** 3 for each of the first two drinks and 4 for each after, up to 20. Your night already shows some of it in HRV and heart rate, so that part isn't taken off twice. The Alcohol tag on its own counts as two drinks.
- **How rested you feel counts**, from 10 points off to 5 on. Tired after drinks is one bad night, not two.
- **A fever holds it to 40 at most** that day and the next, a cold to 60. A sore knee does nothing.
- **Three more things count:** your HRV over the week, how broken the night was, and how hard you trained over the last three days, not only yesterday.
- **A late log changes the score at once**, and the reason is listed with the rest.
- **Take it back:** Health → Log has "Take a drink back", and Remove beside each note.

![Readiness with drinks and how rested you felt among its reasons](images/readiness-by-what-you-log.jpg)

**For the record**

- Every past morning is worked out again by the new rule. Nothing you logged is changed.
- Needs the SirisAI released with it (`make update`). The score there is `app/health/logged.py` and `scores.py`.
- My SETSTRA shows the same number once it's updated. Until then SirisAI works mornings out itself, so the two can differ.
- The morning brief follows a score that changes later in the day too. It used to stop once the morning was kept.
- Guidance for training, not a diagnosis.
