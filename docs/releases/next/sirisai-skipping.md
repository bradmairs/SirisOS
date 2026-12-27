kind: fix

**See when SirisAI is skipping a day.**

- **"What SirisAI will do" on Smart Home** now says "Skipping tomorrow, then as usual" under a schedule you've told SirisAI to skip ("skip the heater tomorrow"). On the day itself it said "Paused", as if it wouldn't come back.
- It needs SirisAI 4.103.0. To take a skipped day back, ask SirisAI not to skip it, or tap the switch once it's off.

![What SirisAI will do: the heater on every weekday, skipping tomorrow, and the porch light, paused](https://raw.githubusercontent.com/bradmairs/SirisOS/main/docs/releases/images/sirisai-skipping.jpg)

**For the record**

- `planned[].when` was always null for `every`; SirisAI 4.103.0 fills it in while a day is being skipped. No other change to the contract.
