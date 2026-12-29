import { forwardRef, useId } from "react";
import type { LucideProps } from "lucide-react";

/**
 * SirisAI's mark, the Siris star (docs/brand.md): a four-point star split into a light half and a dark half.
 * It takes a lucide icon's props, so it goes anywhere an icon does. Its colours are its own, not the text's.
 */
export const SirisStar = forwardRef<SVGSVGElement, LucideProps>(function SirisStar(
  { size = 24, color: _color, strokeWidth: _w, absoluteStrokeWidth: _a, className = "", ...rest }, ref,
) {
  const id = useId().replace(/:/g, "");
  return (
    <svg ref={ref} className={`siris-star ${className}`.trim()} width={size} height={size} viewBox="0 0 64 64" {...rest}>
      <defs>
        <linearGradient id={`${id}l`} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" className="siris-star__1" />
          <stop offset="0.45" className="siris-star__2" />
          <stop offset="1" className="siris-star__3" />
        </linearGradient>
        <linearGradient id={`${id}d`} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#38a8e8" />
          <stop offset="1" stopColor="#12577f" />
        </linearGradient>
      </defs>
      <path fill={`url(#${id}l)`} d="M31 5 C28 20 20 29 5 32 C20 35 28 44 31 59 C32 50 25 42 31 34 C38 27 34 18 31 5 Z" />
      <path fill={`url(#${id}d)`} d="M33 5 C36 20 44 29 59 32 C44 35 36 44 33 59 C35 50 28 43 34 35 C41 28 37 18 33 5 Z" />
    </svg>
  );
});
