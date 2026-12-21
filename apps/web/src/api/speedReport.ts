import { useEffect } from "react";
import { ApiError, session } from "./client";
import { firstLoads } from "./resource";
import { isStaleCode } from "./staleCode";
import { upkeep } from "./upkeep";

/**
 * How long screens take to fill, and errors they hit (12.64), for Server → Speed. A screen is ready when its code has
 * loaded and nothing on it is waiting for its first data; what was already kept on the device counts as ready. Only the
 * screen's address is sent, never what's on it: "/projects/some-name" goes as "/projects/:id".
 */
const SEND_MS = 60_000;
const STEP_MS = 60;
const GIVE_UP_MS = 30_000;
const DEEP = new Set(["gym", "engineering", "tax"]);  // their second part is a page, not a name

let screens: { screen: string; ms: number }[] = [];
let errors: { screen: string; what: string }[] = [];

export function screenName(pathname: string): string {
  const [first = "", second] = pathname.split("/").filter(Boolean);
  if (!/^[a-z-]{0,30}$/.test(first)) return "/other";
  if (!second) return `/${first}`;
  return DEEP.has(first) && /^[a-z-]{1,30}$/.test(second) ? `/${first}/${second}` : `/${first}/:id`;
}

export function noteError(error: unknown): void {
  if (error instanceof ApiError || isStaleCode(error) || (error instanceof Error && error.name === "AbortError")) return;
  const what = (error instanceof Error ? `${error.name}: ${error.message}` : String(error)).slice(0, 220);
  if (!what.trim() || /^(Script error\.?|ResizeObserver loop)/.test(what)) return;
  const screen = screenName(window.location.pathname);
  if (errors.length < 20 && !errors.some((e) => e.what === what && e.screen === screen)) errors.push({ screen, what });
}

export function sendReport(): void {
  if ((!screens.length && !errors.length) || !session.token()) return;
  const body = { screens: screens.slice(0, 60), errors };
  screens = [];
  errors = [];
  upkeep.report(body).catch(() => undefined);  // counts, not worth keeping for later
}

/** Started once, from main.tsx. */
export function startSpeedReport(): void {
  window.addEventListener("error", (e) => noteError(e.error ?? e.message));
  window.addEventListener("unhandledrejection", (e) => noteError(e.reason));
  window.setInterval(sendReport, SEND_MS);
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "hidden") sendReport(); });
}

/** Time each screen as it's opened. */
export function useScreenTimes(pathname: string): void {
  useEffect(() => {
    const started = performance.now();
    let settled: number | null = null;
    const timer = window.setInterval(() => {
      const now = performance.now();
      if (document.visibilityState === "hidden" || now - started > GIVE_UP_MS) return window.clearInterval(timer);
      if (document.querySelector(".screen-fallback") || firstLoads()) {
        settled = null;
        return undefined;
      }
      if (settled === null) {
        settled = now;
        return undefined;
      }
      window.clearInterval(timer);  // still settled a step later: that was it
      screens.push({ screen: screenName(pathname), ms: Math.round(settled - started) });
      return undefined;
    }, STEP_MS);
    return () => window.clearInterval(timer);
  }, [pathname]);
}
