kind: fix

**Your week's power says something useful, or isn't there**

![Your week's power, with what each device used and cost](images/week-power.jpg)

- **No more "0 kWh, 367% more than last week".** Home's card and Sunday's notification stay away when next to nothing was measured, and a rise counts only when it's at least 2 kWh as well as 15%.
- **It says what it covers.** Without a whole-house meter, the card says it's only the devices that measure their power. Smart Home, Home costs and Your year say so too.
- **Each device shows its cost and what it used last week.** The cost needs an electricity price: SirisAI's (Settings, Home) is used unless SirisOS has its own.
- **Fixed: one idle meter hid every power sensor.** A device without a meter, or with a meter that isn't moving, now counts by its power.
- **Fixed: a plug with three meters (today, this month, total) counted three times.** SmartThings' "energy saved" and "energy difference" and solar aren't counted as power used.
- **Weeks that measured different things aren't compared,** such as the week you add a plug.
- **Your saved days are worked out again** the new way the first time SirisOS starts. Days from a whole-house meter don't change.
- **For the whole house:** name its meter in SirisAI under Settings, Home, Whole-house kWh meter (with the SirisAI update that came out alongside this).
