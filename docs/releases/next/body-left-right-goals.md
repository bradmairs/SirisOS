kind: feature

**The Body tab in My SETSTRA is the same in SirisOS**

- Left and right arms, thighs and calves come across from My SETSTRA, and show in Body on the SETSTRA page. Measure asks for each side too
- Body goals set in My SETSTRA show there as well
- "Body measurements in" (centimetres or inches) is with the other My SETSTRA settings, and changes in both. SirisOS itself stays in centimetres
- Body shows the latest of each measurement, so a day with only a weight no longer hides the rest

It needs My SETSTRA 0.89.2. An older one keeps working and loses nothing.

## Behind the scenes

- `setstra_sync` in `GET /api/v1/gym/export.json` is 4, so the test that checks it says 4. The export has `body_goals`; the sync takes `body_goals`, and `length` in `app`
