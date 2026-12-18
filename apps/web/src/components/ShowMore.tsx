import { useState } from "react";
import { ChevronDown, ChevronUp } from "lucide-react";

/** The button at the foot of a shortened list (12.43: every card's list opens and closes here, at its foot, rather than
 * with an "All" link in the card's corner). `hidden` is how many rows are out of sight while it's closed. */
export function ShowMoreToggle({ open, hidden, onToggle, more, fewer = "Show fewer" }: {
  open: boolean; hidden: number; onToggle: () => void; more?: string; fewer?: string;
}) {
  if (hidden <= 0) return null;
  return (
    <button type="button" className="show-more" aria-expanded={open} onClick={onToggle}>
      {open ? <ChevronUp size={14} aria-hidden="true" /> : <ChevronDown size={14} aria-hidden="true" />}
      {/* 9.8: how many are hidden, not the total ("Show all 4" read as 4 hidden when only 1 was). */}
      {open ? fewer : more ?? `Show ${hidden} more`}
    </button>
  );
}

/** Long lists start with their first few items and a button at the foot to show the rest, and hide them again. */
export function useShowMore<T>(items: readonly T[], limit = 3) {
  const [open, setOpen] = useState(false);
  const hidden = items.length - limit;
  return {
    shown: open || hidden <= 0 ? items : items.slice(0, limit),
    toggle: hidden > 0 && <ShowMoreToggle open={open} hidden={hidden} onToggle={() => setOpen((o) => !o)} />,
  };
}

/** Rows kept to the first `limit` until opened, for cards that can't call a hook where the list is known (an early
 * return above it): keep the `open` state at the top and call this where the list is. */
export function capped<T>(items: readonly T[], open: boolean, limit = 5) {
  return { shown: open ? items : items.slice(0, limit), hidden: Math.max(0, items.length - limit) };
}
