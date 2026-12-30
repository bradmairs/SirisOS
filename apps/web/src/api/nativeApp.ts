/**
 * 12.23: SirisOS inside the iPhone app (bradmairs/SirisOS---Apple).
 *
 * The app shows this web app in a web view and signs it in with its own paired-device session: before the page loads
 * it puts that session where `session` looks (localStorage `sirisos.token` / `sirisos.user`). A device session lasts an
 * hour, so when one runs out the web app asks the app for a fresh one here instead of showing the sign-in screen. In
 * Safari or on a computer there is no app, and nothing changes.
 */

type Bridge = { postMessage(message: unknown): Promise<unknown> | void };

function bridge(): Bridge | null {
  const w = window as unknown as { webkit?: { messageHandlers?: { sirisos?: Bridge } } };
  return w.webkit?.messageHandlers?.sirisos ?? null;
}

/** True inside the SirisOS iPhone app. */
export function inNativeApp(): boolean {
  return bridge() !== null;
}

/** A fresh session from the iPhone app, or null (not in the app, unpaired, or offline). */
export async function nativeSession(): Promise<{ token: string; user: string } | null> {
  const b = bridge();
  if (!b) return null;
  try {
    const reply = (await b.postMessage({ type: "session" })) as { token?: unknown; user?: unknown } | null | undefined;
    if (reply && typeof reply.token === "string" && reply.token && typeof reply.user === "string" && reply.user) {
      return { token: reply.token, user: reply.user };
    }
  } catch {
    /* the app couldn't get one */
  }
  return null;
}

/** 12.29: Face ID through the iPhone app, for Clarity and the journal. A web view can't use the passkey (that needs the
 *  server's domain tied to the app), so the app checks Face ID itself and gets the unlock token from SirisOS.
 *  Null when not in the app or the app is older than 0.7.0 (then the passkey is tried as before); throws when
 *  Face ID was cancelled or failed. */
export async function nativeFaceId(): Promise<{ token: string; seconds: number } | null> {
  const b = bridge();
  if (!b) return null;
  const reply = (await b.postMessage({ type: "faceid" })) as { token?: unknown; seconds?: unknown; error?: unknown } | null | undefined;
  if (reply && typeof reply.error === "string") throw new Error(reply.error);
  if (reply && typeof reply.token === "string" && reply.token) return { token: reply.token, seconds: typeof reply.seconds === "number" ? reply.seconds : 300 };
  return null;
}

/** 12.47: the iPhone app draws the tab bar itself, in real Liquid Glass (app 0.17.0, on iOS 26). The app says so with
 *  `window.sirisosApp = { tabs: true }` before the page runs, so the page never shows its own bar first. In Safari, on a
 *  computer and in an older app, the web tab bar stays. */
export function nativeTabBar(): boolean {
  const w = window as unknown as { sirisosApp?: { tabs?: unknown } };
  return inNativeApp() && w.sirisosApp?.tabs === true;
}

/** One tab for the app's bar: where it goes, its label, an SF Symbol and, when something's waiting, why. */
export type NativeTab = { to: string; label: string; symbol: string; badge?: string };

/** The tabs, which one you're on (-1 for none) and whether the bar should be out of the way (a workout, a sheet).
 *  12.76.0: and the page you're on (`path`), so the app can show its own screen in its place (Tasks, app 0.21). */
export function sendTabs(tabs: NativeTab[], active: number, hidden: boolean, path?: string): void {
  const b = bridge();
  if (!b) return;
  try {
    const sent = b.postMessage({ type: "tabs", tabs, active, hidden, ...(path ? { path } : {}) });
    if (sent && typeof (sent as Promise<unknown>).catch === "function") (sent as Promise<unknown>).catch(() => undefined);
  } catch {
    /* the app went away */
  }
}

/** The app calls `window.sirisosTab("/brain")` when a tab is tapped. Returns a function that stops listening. */
export function onNativeTab(handler: (to: string) => void): () => void {
  const w = window as unknown as { sirisosTab?: (to: unknown) => void };
  const listener = (to: unknown) => { if (typeof to === "string" && to.startsWith("/")) handler(to); };
  w.sirisosTab = listener;
  return () => { if (w.sirisosTab === listener) delete w.sirisosTab; };
}

/** NEXT_VERSION: the iPhone app draws the top bar's buttons itself, in Apple's Liquid Glass (app 0.30.0, on iOS 26). It says so
 *  with `window.sirisosApp.top = true` before the page runs. Anywhere else the page keeps its own. */
export function nativeTopBar(): boolean {
  const w = window as unknown as { sirisosApp?: { top?: unknown } };
  return inNativeApp() && w.sirisosApp?.top === true;
}

/** One of the top bar's buttons: what it's called, an SF Symbol, and whether it's on the left. */
export type NativeButton = { id: string; label: string; symbol: string; leading?: boolean };

/** The buttons, how far down the screen their middle is, how far in from the sides, and whether they're out of the way. */
export function sendTop(buttons: NativeButton[], middle: number, side: number, hidden: boolean): void {
  try {
    const sent = bridge()?.postMessage({ type: "top", buttons, middle, side, hidden });
    if (sent && typeof (sent as Promise<unknown>).catch === "function") (sent as Promise<unknown>).catch(() => undefined);
  } catch {
    /* the app went away */
  }
}

/** The app calls `window.sirisosTop("search")` when one is tapped. */
export function onNativeTop(handler: (id: string) => void): () => void {
  const w = window as unknown as { sirisosTop?: (id: unknown) => void };
  const listener = (id: unknown) => { if (typeof id === "string") handler(id); };
  w.sirisosTop = listener;
  return () => { if (w.sirisosTop === listener) delete w.sirisosTop; };
}

/** 12.91.0: tasks changed here, so the app takes it to Apple Reminders now (app 0.28; an older one ignores it). A few
 *  changes together go as one. */
let telling: number | undefined;
export function tellTasksChanged(wait = 1200): void {
  if (!inNativeApp()) return;
  window.clearTimeout(telling);
  telling = window.setTimeout(() => {
    try {
      const sent = bridge()?.postMessage({ type: "tasks" });
      if (sent && typeof (sent as Promise<unknown>).catch === "function") (sent as Promise<unknown>).catch(() => undefined);
    } catch {
      /* the app went away */
    }
  }, wait);
}

/** Saves that can change a task. */
export const CHANGES_TASKS = /^\/api\/v1\/(tasks|wrapup|work|capture|assist|command|share|siris-projects|site-visits?|changes|history)(\/|$|\?)/;

/** 12.55: open the app's own Settings (notifications, Apple Health, Face ID). False when the app is older than 0.20. */
export async function openAppSettings(): Promise<boolean> {
  try {
    return (await bridge()?.postMessage({ type: "settings" })) === true;
  } catch {
    return false;
  }
}
