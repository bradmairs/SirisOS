kind: fix

**Two of SirisOS's own tests no longer fail by the clock**

- One failed whenever it ran in the last 15 minutes of the day, because its sample plan had already passed. It now runs at a set time.
- One could fail on a busy machine, because an answer came back before the test had closed its card. The answer now takes a little longer.
- What both tests expect is the same, and nothing you use has changed.
