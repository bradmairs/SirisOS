# Brand: the SirisOS mark

The mark is an ice-blue S inside a HUD ring: two glowing arcs with a dot at
each end on a faint full ring, on black. The wordmark beside it is
**SIRIS**<b>OS</b>: light, widely spaced capitals, with OS in bold ice blue.

## The two S's

| Style | Look | Files |
| --- | --- | --- |
| `bolt` (current, October 2026) | A faceted lightning-bolt S: sharp corners and tapered tips, white at the top through ice to deep blue, darker lower faces and bright top edges | `apps/web/public/siris-mark-bolt.svg`, `siris-icon-bolt.png` |
| `classic` | The original curved S, a round-capped ice-blue stroke | `apps/web/public/siris-mark-classic.svg`, `siris-icon-classic.png` |

Both are drawn in `apps/web/src/components/Logo.tsx` (`LogoMark`, with its
`variant` prop), and `LOGO_STYLE` there picks the one shown everywhere: the
sidebar, the top bar and the sign-in screen. `siris-mark.svg` (the browser
tab icon) and `siris-icon.png` (512 px, the home-screen and PWA icon) are
copies of the chosen style's files.

## Switching

```bash
scripts/use-logo.sh classic   # back to the original S
scripts/use-logo.sh bolt      # the lightning S
make up                       # rebuild
```

iOS keeps a home-screen icon from when the app was added. To see a new one,
remove SirisOS from the home screen and add it again from Safari.

## Exploration

The concepts that led here (eight directions, eight S treatments, and six
lightning takes, of which "Faceted bolt" was chosen) are on the canvas
*SirisOS logo concepts* in Claude.

## The Siris star: SirisAI's mark

SirisAI has its own mark since 12.104.0: a four-point star in two halves, light (white to ice blue) and dark (mid to
deep blue). It's `apps/web/src/components/SirisStar.tsx`, and takes a lucide icon's props. Use it wherever an icon means
SirisAI itself: the menu, the bottom bar, the Ask bar, its app icon. Sparkles that mean something else (a scene, a
suggestion) stay sparkles. Its colours are the `--star-1` to `--star-3` tokens in `glass/liquid.css`, deeper in light mode.

## The Siris brain

Siris, the second brain, has a solid brain seen from the side, since NEXT_VERSION: `apps/web/src/components/SirisBrain.tsx`.
It's drawn to look like the brain in the iPhone app's bottom bar, which is Apple's own symbol, so don't copy Apple's artwork
in here. Use it wherever a brain stands for Siris, always purple (`#a78bfa`) on its app tile. The web's bottom bar keeps the
outlined one (Brad wants that bar left alone), and a brain that means the mind, as in Health, stays lucide's.
