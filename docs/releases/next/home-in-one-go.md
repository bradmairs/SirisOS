kind: feature

**Home opens in a few requests instead of about 50**

- **Home asks for everything together.** Opening it sent about 50 requests, and a browser only sends a handful at a time, so
  away from home most of the wait was the queue. Now what a screen needs goes as one list, and each card fills in the
  moment its answer is ready, so a slow one never holds up the rest. Measured with a typical mobile delay: everything in
  after 1.7 seconds instead of 2.6. Every screen gets this, not only Home, and every card still loads straight away.
- **Smaller downloads.** The app's files are squeezed once, when it's built, about 15 to 18% smaller than before over HTTPS.
  The server no longer compresses them each time.
- **Tasks and habits are in the database,** as workouts and spending already were. Ticking one saves only that one. They
  move over by themselves the first time they're read. The old files stay as an up-to-date copy, so backups, Changes and
  undo work as before, and habits keep your order. The timesheet stays as it was.
