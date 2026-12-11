/**
 * 12.34.1: a screen's code from an older SirisOS.
 *
 * Each release gives every screen's code a new file name and drops the old ones. A page left open across an update
 * (the iPhone app keeps SirisOS open for days) still asks for the old names, the server says 404, and the screen
 * fails to load. With nothing to catch it, the whole app went blank (Tax → Car logbook in the iPhone app, the first
 * screen opened after 12.33). Now the page reloads once, which brings the new release.
 */

const KEY = "sirisos.staleReloadAt";
const AGAIN_AFTER_MS = 60_000;

/** The browsers' words for "that module's file couldn't be loaded" (Chrome, Safari, Firefox, Vite). */
export function isStaleCode(error: unknown): boolean {
  const text = error instanceof Error ? `${error.name} ${error.message}` : String(error ?? "");
  return /dynamically imported module|Importing a module script failed|error loading dynamically imported|Unable to preload|ChunkLoadError/i.test(text);
}

/** Reload, once a minute at most (so a server that's really down can't loop it). False if it just did. */
export function reloadForNewRelease(now = Date.now(), storage: Pick<Storage, "getItem" | "setItem"> = sessionStorage,
  reload: () => void = () => window.location.reload()): boolean {
  try {
    const last = Number(storage.getItem(KEY) ?? 0);
    if (now - last < AGAIN_AFTER_MS) return false;
    storage.setItem(KEY, String(now));
  } catch {
    // No storage: reload anyway.
  }
  reload();
  return true;
}

/** Vite says so itself when a screen's code or what it needs fails to load. */
export function watchForStaleCode(): void {
  window.addEventListener("vite:preloadError", (event) => {
    if (reloadForNewRelease()) event.preventDefault();
  });
}
