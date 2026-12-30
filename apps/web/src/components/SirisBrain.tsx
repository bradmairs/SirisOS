import { forwardRef, useId } from "react";
import type { LucideProps } from "lucide-react";

/**
 * Siris's icon (docs/brand.md): a solid brain from the side, facing left, like the one in the iPhone app's bottom bar.
 * That one is Apple's symbol, so this is our own drawing. It takes a lucide icon's props, and the text's colour.
 * Only for Siris, the second brain: a brain that means the mind or memory in general stays lucide's Brain.
 */
export const SirisBrain = forwardRef<SVGSVGElement, LucideProps>(function SirisBrain(
  { size = 24, color = "currentColor", strokeWidth: _w, absoluteStrokeWidth: _a, className = "", ...rest }, ref,
) {
  const id = useId().replace(/:/g, "");
  return (
    <svg ref={ref} className={`siris-brain ${className}`.trim()} width={size} height={size} viewBox="0 0 24 24" {...rest}>
      <mask id={id} maskUnits="userSpaceOnUse" x="0" y="0" width="24" height="24">
        <rect width="24" height="24" fill="#fff" />
        <g fill="none" stroke="#000" strokeWidth="1.05" strokeLinecap="round" strokeLinejoin="round">
          {/* the fold between the temple and the rest, then the folds above it, then the one over the little brain */}
          <path d="M5 16.4 C6.6 15.6 7 13.9 8.8 13.3 C11.3 12.5 14.2 13.3 16.6 11.2" />
          <path d="M8.8 13.3 C8.4 12.2 7.4 11.5 6.1 11.5" />
          <path d="M5.2 4.9 C5.2 6.8 6.4 8 8.4 7.9" />
          <path d="M13.8 2.8 C12.2 4.2 11.9 5.9 13 7.3 C13.7 8.2 13.6 9.3 12.7 10.1" />
          <path d="M21.7 7.9 C20.2 7.2 18.5 7.6 17.4 8.7" />
          <path d="M22.8 12.7 C20.9 12.5 18.8 13.4 17.7 15 C16.9 16.1 15.7 16.8 13.8 18.1" />
        </g>
      </mask>
      <path mask={`url(#${id})`} fill={color} d="M9.2 3.4 C10.5 2.2 12.6 2.1 13.8 3 C15.6 2.4 17.5 3 18.4 4.5 C20.2 4.8 21.5 6.2 21.6 7.9 C22.8 9 23.2 10.9 22.6 12.4 C22.9 14.6 21.7 16.6 19.6 17.1 C19 17.3 18.5 17.3 18 17.2 C18.1 18.6 18.4 19.9 18.9 21 C19.1 21.5 18.8 22 18.3 22 L16.6 22 C16.2 22 15.9 21.8 15.7 21.4 C15.2 20.2 14.8 18.9 14 18 C12.8 18.6 11.4 18.6 10.3 18 C8.3 18.6 6.2 17.8 5.4 16 C3.6 15.9 2.1 14.7 1.8 13 C0.8 11.6 1 9.7 2.2 8.6 C2.3 6.8 3.7 5.3 5.5 5.1 C6.3 3.9 7.8 3.2 9.2 3.4 Z" />
    </svg>
  );
});
