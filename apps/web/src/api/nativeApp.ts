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
