import { useState } from "react";

const NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** Twelve months of a year, each beside the same month last year when there's one (12.66). Tap or point at a month to read it. */
export function MonthBars({ label, values, before, start, show }: {
  label: string; values: (number | null)[]; before?: (number | null)[]; start: number; show: (v: number) => string;
}) {
  const [picked, setPicked] = useState<number | null>(null);
  const at = picked ?? start;
  const peak = Math.max(...values.map((v) => v ?? 0), ...(before ?? []).map((v) => v ?? 0)) || 1;
  const words = (i: number) => {
    const last = before?.[i];
    return `${values[i] == null ? "nothing yet" : show(values[i]!)}${last ? `, ${show(last)} last year` : ""}`;
  };
  const height = (v: number | null | undefined) => (v ? `${Math.max(3, (v / peak) * 100)}%` : "2px");
  return (
    <div className="month-bars">
      <div className="trend__bars" role="group" aria-label={label} onMouseLeave={() => setPicked(null)}>
        {NAMES.map((m, i) => (
          <button key={m} type="button" className={`trend__slot month-bars__slot ${i === at ? "trend__slot--on" : ""}`} aria-label={`${m}: ${words(i)}`}
            onMouseEnter={() => setPicked(i)} onFocus={() => setPicked(i)} onClick={() => setPicked(i)}>
            {before && <span className="month-bars__last" style={{ height: height(before[i]) }} />}
            <span className={`trend__bar ${values[i] ? "" : "trend__bar--none"}`} style={{ height: height(values[i]) }} />
          </button>
        ))}
      </div>
      <div className="month-bars__axis muted" aria-hidden="true">{NAMES.map((m) => <span key={m}>{m[0]}</span>)}</div>
      <p className="trend__readout" aria-live="polite"><b>{NAMES[at]}:</b> {words(at)}</p>
      {before?.some(Boolean) && <p className="month-bars__key muted"><span className="month-bars__dot" /> This year <span className="month-bars__dot month-bars__dot--last" /> Last year</p>}
    </div>
  );
}
