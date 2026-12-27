kind: feature

**See and cancel what SirisAI is going to do.**

- **One list on Smart Home:** "What SirisAI will do" shows what you've asked for: once at a time ("turn the heater off at 10:30"), once when something happens
  ("when Sam gets home, turn on the kitchen light"), and every time ("every night at 11").
- **Cancel any of them** with a tap, with a moment to undo. What happens every time can be paused instead.
- **It says when one has stopped working,** because something in it was renamed or removed in Home Assistant.
- It needs the next SirisAI update. Until then the card isn't there.

![The list of what SirisAI will do: one thing at 10:30 pm, two waiting for something to happen, and two that happen every day, one of them paused](images/sirisai-planned.jpg)

**For the record**

- `GET /api/v1/assistant/planned`, `PUT` (`{on}`) and `DELETE /api/v1/assistant/planned/{id}` pass SirisAI's `hub/v1/planned` through.
- "Every time" lists only the Home Assistant automations SirisAI made; your own aren't touched.
