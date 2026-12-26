kind: fix

**One number for both arms now shows as left and right.**

- **Body measurements:** one figure for both arms, forearms, thighs or calves, as an imported file has, shows as Left and Right on SETSTRA's
  Progress page, not as another measurement. A side you measured yourself keeps its own number.
- **What's already here is covered:** it shows this way as soon as you update. The health week and SirisAI go by it too (SirisAI after your next
  workout or measurement).

![Body measurements with one figure shown for left and right](images/one-figure-both-sides.jpg)

**For the record**

- Brad's report (2026-12-26). The same rule is in My SETSTRA 0.101.2.
- What's kept and synced doesn't change (`Measurement.by_side`), so the app and SirisOS still agree. A day with both sides and one figure
  keeps and shows all three.
- `GymBody.test.tsx` expected one forearm figure as "Forearm" and now expects it as left and right.
