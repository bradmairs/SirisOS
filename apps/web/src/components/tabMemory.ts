import { useEffect } from "react";
import { useSearchParams } from "react-router-dom";
import { inPrepFrame } from "../api/prepare";

/**
 * NEXT_VERSION: which tab each section and screen was last on, while the app is in use (Brad's choice, 2026-12-26).
 *
 * After the app is fully closed, every section opens on its first tab. Until then it reopens on the tab last used. So
 * it's kept in sessionStorage: iOS and browsers empty it when the app (or the browser tab) closes, while a reload for a
 * new release and a page opened from a notification keep it. Getting ready for offline opens every screen in a hidden
 * frame that shares this storage, so nothing is remembered there.
 */
const KEY = "sirisos.lastTab.";

/** The address last open for a section ("section:fitness") or a screen's own tabs ("/health"). */
export function lastTab(key: string): string | null {
  try { return sessionStorage.getItem(KEY + key); } catch { return null; }
}

export function rememberLastTab(key: string, at: string): void {
  if (inPrepFrame()) return;
  try { sessionStorage.setItem(KEY + key, at); } catch { /* private mode: every section opens on its first tab */ }
}

/** Where a screen reopens: on its own tab last used ("/health?view=sleep"), else its first. */
export function screenHref(to: string): string {
  const last = lastTab(to);
  return last && (last === to || last.startsWith(`${to}?`) || last.startsWith(`${to}/`)) ? last : to;
}

/** A screen's own row of tabs, kept in ?view= (the first tab has none), and remembered for `screenHref`. An address
 *  still decides: a link to "/health?view=sleep" opens Sleep, and one to "/health" opens Today. */
export function useTabView<T extends string>(path: string, ids: readonly T[]): [T, (id: T) => void] {
  const [params, setParams] = useSearchParams();
  const asked = params.get("view");
  const known = ids.find((id) => id === asked);
  const view = known ?? ids[0];
  const settled = !asked || !!known;  // not an old address about to move on
  useEffect(() => {
    if (settled) rememberLastTab(path, view === ids[0] ? path : `${path}?view=${view}`);
  }, [path, view, settled]);  // eslint-disable-line react-hooks/exhaustive-deps
  return [view, (id) => setParams(id === ids[0] ? {} : { view: id }, { replace: true })];
}
