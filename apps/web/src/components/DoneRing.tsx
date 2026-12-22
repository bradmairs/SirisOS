import { useId } from "react";

/** NEXT_VERSION: SETSTRA's done green for a ring: emerald where it starts, lightening to mint (the glow is in the CSS).
 *  Put `gradient` in the ring's svg and `stroke` on the arc; both are empty for any other colour. */
export function useDoneRing(on: boolean): { gradient: React.ReactNode; stroke: React.CSSProperties | undefined } {
  const id = `done${useId().replace(/[^a-zA-Z0-9]/g, "")}`;
  if (!on) return { gradient: null, stroke: undefined };
  return {
    gradient: (
      <defs>
        <linearGradient id={id} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" style={{ stopColor: "var(--good-deep)" }} />
          <stop offset="0.55" style={{ stopColor: "var(--good)" }} />
          <stop offset="1" style={{ stopColor: "var(--good-light)" }} />
        </linearGradient>
      </defs>
    ),
    stroke: { stroke: `url(#${id})` },
  };
}
