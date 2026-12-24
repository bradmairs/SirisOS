import { ApiError, clientId, request, session } from "./client";
import { refreshLists } from "./resource";
import { readEvents } from "./sse";

/**
 * Live updates (12.65): SirisOS says which lists changed on another device, and what's on screen from them is fetched
 * again. One stream, open only while the app is on screen; coming back, it's told what changed meanwhile. This device's
 * own changes are left out: its screens already show them.
 */
interface LiveEvent { lists: string[]; by: string[]; at: string }

/** Which screens' data each list is in (the start of its key). A list not here is only in its own. */
const SHOWS: Record<string, string[]> = {
  tasks: ["tasks", "home:context", "home:today", "wrapup", "smart:home"],
  budget: ["budget", "spending", "home:context", "costs"],
  "budget-actuals": ["budget", "spending", "tax", "tax-car", "car", "costs", "home:context"],
  gym: ["gym", "goals", "home:context", "home:today", "training"],
  goals: ["goals", "home:context"],
  mind: ["mind", "health:tags", "home:context"],
  meals: ["meals", "home:context"],
  renewals: ["renewals", "life", "car", "home:context"],
  maintenance: ["maintenance", "car", "home:context"],
  appliances: ["things", "maintenance"],
  trips: ["travel", "home:context"],
  garden: ["routines", "home:context"],
  bins: ["routines", "home:context"],
  weekend: ["routines"],
  plants: ["plants"],
  timesheet: ["work", "home:context"],
  "tax-car": ["tax-car", "car", "tax"],
  "running-costs": ["costs"],
  "site-visits": ["site-visits", "site-visit"],
  decisions: ["life"],
  house: ["house"],
};

export const keysFor = (lists: string[]): string[] | "all" => (lists.includes("*") ? "all" : [...new Set(lists.flatMap((l) => SHOWS[l] ?? [l]))]);

const visible = () => document.visibilityState === "visible";
const wait = (ms: number, signal: AbortSignal) => new Promise<void>((done) => {
  const t = window.setTimeout(done, ms);
  signal.addEventListener("abort", () => { window.clearTimeout(t); done(); }, { once: true });
});

export function startLive(): () => void {
  let at = "";
  let stream: AbortController | null = null;
  let stopped = false;

  async function listen(own: AbortController) {
    let pause = 2000;
    while (!own.signal.aborted && session.token()) {
      try {
        const response = await request(`/api/v1/live${at ? `?since=${encodeURIComponent(at)}` : ""}`, { signal: own.signal });
        if (!response.body || !(response.headers.get("content-type") ?? "").startsWith("text/event-stream")) return;
        for await (const e of readEvents<LiveEvent>(response.body)) {
          pause = 2000;
          at = e.at;
          const mine = e.by.length > 0 && e.by.every((b) => b === clientId);
          if (e.lists.length && !mine) refreshLists(keysFor(e.lists));
        }
      } catch (err) {
        // An older SirisOS has no stream, and signed out is handled elsewhere.
        if (own.signal.aborted || (err instanceof ApiError && [401, 403, 404].includes(err.status))) return;
      }
      await wait(pause, own.signal);
      pause = Math.min(pause * 2, 60_000);
    }
  }

  const follow = () => {
    if (visible() && !stopped) {
      if (!stream) {
        stream = new AbortController();
        const own = stream;
        void listen(own).finally(() => { if (stream === own && own.signal.aborted) stream = null; });
      }
    } else {
      stream?.abort();
      stream = null;
    }
  };
  document.addEventListener("visibilitychange", follow);
  follow();
  return () => { stopped = true; document.removeEventListener("visibilitychange", follow); stream?.abort(); };
}
