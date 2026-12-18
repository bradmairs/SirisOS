import { Fragment, useEffect, useRef, useState, type ReactNode } from "react";
import { RefreshCw } from "lucide-react";
import { refreshShown } from "../api/resource";

/** How far the page has to be pulled (after damping) before letting go refreshes it. */
export const PULL_THRESHOLD = 64;
const MAX_PULL = 110;
const HOLD = 52;

/** Damped: the page follows the finger at half speed, and less the further it goes. */
export function damp(dy: number): number {
  if (dy <= 0) return 0;
  return Math.min(MAX_PULL, dy * 0.5);
}

/**
 * True when the touch started on something that handles its own touches (a map, a drag handle, a slider) or inside
 * something that scrolls on its own and isn't at its top (a list, a sheet).
 */
export function ownsTheTouch(target: EventTarget | null): boolean {
  let el = target instanceof Element ? target : null;
  if (el?.closest("[data-no-pull], [role='application'], .leaflet-container, input[type='range']")) return true;
  while (el && el !== document.body && el !== document.documentElement) {
    const style = getComputedStyle(el);
    if (style.touchAction === "none" || style.touchAction.startsWith("pan-x")) return true;
    if (el.scrollTop > 0 && (style.overflowY === "auto" || style.overflowY === "scroll")) return true;
    el = el.parentElement;
  }
  return false;
}

/**
 * Pull down at the top of a page to refresh it (12.43.1). Only the page moves: the top bar and the section tabs stay
 * where they are (they're outside this), and the browser's or the app's own pull, which dragged the whole screen and
 * reloaded everything, is held off. Letting go past the line does what a screen's refresh button does: the page is
 * drawn again and everything on it fetched afresh.
 */
export function PullToRefresh({ children, onRefresh = refreshShown }: { children: ReactNode; onRefresh?: () => Promise<void> }) {
  const [pull, setPull] = useState(0);
  const [refreshing, setRefreshing] = useState(false);
  const [round, setRound] = useState(0);
  const [dragging, setDragging] = useState(false);
  const live = useRef({ start: 0, startX: 0, tracking: false, decided: false, pulling: false, distance: 0, busy: false });

  useEffect(() => {
    const s = live.current;
    const reset = () => { s.tracking = false; s.decided = false; s.pulling = false; setDragging(false); };

    const start = (e: TouchEvent) => {
      if (s.busy || e.touches.length !== 1 || window.scrollY > 0) return;
      if (document.body.classList.contains("no-scroll") || ownsTheTouch(e.target)) return;
      s.start = e.touches[0].clientY;
      s.startX = e.touches[0].clientX;
      s.tracking = true;
      s.decided = false;
      s.pulling = false;
      s.distance = 0;
    };

    const move = (e: TouchEvent) => {
      if (!s.tracking) return;
      const dy = e.touches[0].clientY - s.start;
      const dx = e.touches[0].clientX - s.startX;
      if (!s.decided) {
        if (Math.abs(dy) < 4 && Math.abs(dx) < 4) {
          if (dy > 0 && e.cancelable) e.preventDefault();  // keep iOS from starting its own bounce meanwhile
          return;
        }
        s.decided = true;
        s.pulling = dy > 0 && Math.abs(dy) > Math.abs(dx) && window.scrollY <= 0;
        if (!s.pulling) { s.tracking = false; return; }
        setDragging(true);
      }
      if (e.cancelable) e.preventDefault();
      s.distance = damp(dy);
      setPull(s.distance);
    };

    const end = () => {
      if (!s.tracking) return;
      const go = s.pulling && s.distance >= PULL_THRESHOLD;
      reset();
      if (!go) { setPull(0); return; }
      s.busy = true;
      setRefreshing(true);
      setPull(HOLD);
      setRound((n) => n + 1);  // the page drawn again
      const shortest = new Promise((r) => window.setTimeout(r, 500));
      // After the page has drawn again, so its data is fetched afresh, not just shown from memory.
      const done = new Promise<void>((r) => window.setTimeout(r, 0)).then(() => onRefresh()).catch(() => undefined);
      void Promise.all([done, shortest]).then(() => {
        s.busy = false;
        setRefreshing(false);
        setPull(0);
      });
    };

    window.addEventListener("touchstart", start, { passive: true });
    window.addEventListener("touchmove", move, { passive: false });
    window.addEventListener("touchend", end);
    window.addEventListener("touchcancel", end);
    return () => {
      window.removeEventListener("touchstart", start);
      window.removeEventListener("touchmove", move);
      window.removeEventListener("touchend", end);
      window.removeEventListener("touchcancel", end);
    };
  }, [onRefresh]);

  const ready = pull >= PULL_THRESHOLD;
  return (
    <div className={`pull${dragging ? " pull--dragging" : ""}`}>
      <div className="pull__indicator" style={{ height: pull, opacity: Math.min(1, pull / PULL_THRESHOLD) }} aria-hidden={!refreshing && pull === 0}>
        <RefreshCw
          className={refreshing ? "spin" : ""}
          style={refreshing ? undefined : { transform: `rotate(${(pull / PULL_THRESHOLD) * 270}deg)` }}
          aria-hidden="true"
        />
        {refreshing ? <span className="sr-only" role="status">Refreshing</span> : ready ? <span className="sr-only">Let go to refresh</span> : null}
      </div>
      <Fragment key={round}>{children}</Fragment>
    </div>
  );
}
