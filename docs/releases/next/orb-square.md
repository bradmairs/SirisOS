kind: fix

**The SirisAI orb is round from the first moment**

- On a busy phone the orb could be stretched for an instant before its first frame was drawn. It now starts square.

For the record: a canvas is 300 by 150 until it's drawn on, and the visual check failed on main now and then when it looked before the first frame (`/assistant`, "drawn out of shape: orb-core"). The canvas now has its own size from the start; a test covers it.
