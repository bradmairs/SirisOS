kind: feature

**What's new after an update, How rested from a notification, and keyboard shortcuts**

- **What's new.** After an update, Home shows a short card with what arrived since you last looked. "Got it" puts it away
  on every device until the next one.
- **How rested, without opening anything.** Once last night's sleep is in (or at 9 am), "How rested do you feel?" arrives as
  a notification with the answers as buttons. It isn't sent if you've already answered on Home. Turn it off under
  Server → Jobs.
- **Keyboard shortcuts on the computer.** N adds a task, W starts, switches or stops the work timer, and G then a letter
  jumps to a section (G B for Budget). Press ? for the list. They do nothing while you're typing.
- **A screen getting slower.** When a screen takes at least 40% longer to open than the week before, you get one
  notification with both times. One stuck load doesn't count, and each screen is mentioned at most once a fortnight.

**For the record**

- `GET /api/v1/updates/new` and `POST /api/v1/updates/new/seen`. The release notes are in the image (`/app/app/releases`);
  what you last saw is in `whats-new.json`.
- The rested notification is `rested:<date>`, with actions `rested-5` to `rested-1` on the usual signed token. SirisAI needs
  no change.
- Numbering on main: a change with the version placeholder in a workflow file couldn't be numbered (GitHub doesn't let the bot
  change those). It's left alone now, and CI refuses it. Two changes waiting together each write only their own number.
