kind: feature

**What woke you, a check-up for your plants, shoes that count their distance, a plan for hot days, safe shutdown in a power cut, and a shorter menu.**

- **What woke you** (Health, Sleep): each time you woke is checked against your bedroom's temperature, noise and movement in Home Assistant, and it says which is likeliest once there's enough to go on. Tap Sensors to choose them. SirisAI also weighs tags that don't come up often over a whole year now, so older nights count.
- **Plant check-up:** open a plant, tap "Is it unwell? Check it" and take a photo. It says what's likely wrong and what to do, and offers to change how often you water it. You're asked to look again a week or two later, and every photo is kept so you can see it grow.
- **Shoes and boots** (Fitness): each pair adds up your runs, walks and hikes, and you're told when it's worn out.
- **Hot day plan:** the evening before it reaches 35° (or the number you choose), one card says when to close the blinds, which plants need extra water and the coolest time to run.
- **Safe shutdown in a power cut** (Server, UPS card): set each server up to turn itself off before the battery runs out, then practise. The practice does everything except the last step, so nothing is turned off.
- **A shorter menu:** the six sections you use most stay in view. The rest fold into their groups; tap a heading to open it.

![What woke you, with the likeliest reason and last night's wake-ups](images/what-woke-you.jpg)
![A check-up from a photo of a plant that looks unwell](images/plant-check-up.jpg)
![How far each pair of shoes has gone](images/shoes.jpg)
![The plan for a very hot day, the evening before](images/hot-day-plan.jpg)
![Which servers shut themselves down in a power cut](images/power-cut-shutdown.jpg)
![The menu with the most used sections and the rest folded away](images/shorter-menu.jpg)

**For the record**

- What woke you, the plant check-up and safe shutdown need SirisAI 4.84.0. Until it's updated the first and last don't show, and the check-up says SirisAI needs an update.
- New routes: `/api/v1/health/woke` (and `/sensors`), `/api/v1/shoes`, `/api/v1/hot-day`, `/api/v1/ups/shutdown`, `POST /api/v1/plants/{id}/check-up`. New files: `shoes.json`, `shoes-log.json`, `hot-day.json`. New settings, all optional: `SIRISOS_SHOES_PATH`, `SIRISOS_HOT_DAY_PATH`.
- Safe shutdown is done by SirisAI over SSH with NUT's `upsmon`, on Debian and Ubuntu. It needs a 2FA code, and SirisAI's PIN or the server's sudo password if they're asked for. The UPS's password is saved only on that server. A NAS with the UPS plugged into it is left alone: turn on its own setting.
- The menu shows everything until a week of use has been counted.
- Tried with sample data and a stand-in UPS. Not yet tried on real servers, sensors or plants.
