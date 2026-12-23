kind: fix

**Exercise search finds any word, in any order**

- On the gym page, "row", "back" or "row cable" now finds Cable Back Row. It used to need the words in the same order as the name
- The main muscle, the equipment and other names count too: "cable back row" also finds Seated Cable Row, and "RDL" finds Romanian Deadlift
- The best matches come first. When nothing has every word, you see the closest ones
- If the muscle you've picked is hiding some of the results, a button shows them
- It works the same in the Exercises tab and when you add an exercise to a workout or routine, and it follows the same rules as SETSTRA
