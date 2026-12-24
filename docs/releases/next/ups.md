kind: feature

**Know about a power cut: the UPS, on Status.**

- **On mains or on battery,** with how charged the UPS is, how long it would last and how much it's carrying.
- **A notification when the power goes out,** day or night, another if the battery is nearly out, and one when the power's back, with how long it was out. During a power cut it's at the top of the Inbox too.
- **Past power cuts:** the last 50, with how long each was and how low the battery got.
- **Which machines are listening.** A server on the UPS only shuts down cleanly if it's been set up to listen. The card names the ones that are, and says so when none are.
- **It tells you when it can't tell you.** If the UPS stops answering for 10 minutes, or says its battery is worn out, you get a notification.
- To set it up, type the address of the NAS or computer the UPS is plugged into.

![The UPS](images/ups.jpg)

**For the record**

- `app/ups/` reads NUT (Network UPS Tools) on port 3493 every 30 seconds, and only ever sends `LIST`: no user name or password, and nothing that can switch the UPS off. The address is kept in `ups.json`.
- `GET`, `PUT` and `DELETE /api/v1/ups`. A new job, `ups`, and a new reminder, `reminder-ups`, each with a switch on the Jobs page.
