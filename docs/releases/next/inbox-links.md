kind: fix

**Links in inbox cards can be tapped.**

- **Links open:** a web address in a card, such as the pages SirisAI read when it looked into something for you, opens in a new tab. Before, it was
  only text.
- **"Read it to me" skips addresses** instead of spelling them out.

![An inbox card from SirisAI with two links to the pages it read](images/inbox-links.jpg)

**For the record**

- `components/Linked.tsx` links `http` and `https` addresses and nothing else, with the full stop or bracket after one left out of it.
- `docs/apple-app.md` lists what the iPhone app has to send for SirisAI's new "Noisy evening" sleep tag, and the ten new tags.
