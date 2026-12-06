import { Flame, Heart } from "lucide-react";
import { useVitals } from "../api/gymSync";

/** 12.26: live heart rate and calories from the Watch's SirisGym workout, on every workout page. */
export function LiveVitals({ className = "" }: { className?: string }) {
  const v = useVitals();
  if (!v) return null;
  return (
    <span className={`live-vitals ${className}`} role="status" aria-label={`Heart rate ${v.hr != null ? Math.round(v.hr) : "unknown"}, ${v.kcal != null ? Math.round(v.kcal) : 0} calories`}>
      {v.hr != null && <span className="live-vitals__hr"><Heart size={13} aria-hidden="true" fill="currentColor" /> {Math.round(v.hr)}</span>}
      {v.kcal != null && <span className="live-vitals__kcal"><Flame size={13} aria-hidden="true" /> {Math.round(v.kcal)}<small> kcal</small></span>}
    </span>
  );
}
