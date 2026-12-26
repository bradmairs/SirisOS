import { batching, readTogether, setListSender } from "./batch";
import { CHANGES_TASKS, nativeSession, tellTasksChanged } from "./nativeApp";
import { clearResources } from "./resource";

const TOKEN_KEY = "sirisos.token";
const USER_KEY = "sirisos.user";

export class ApiError extends Error {
  /** `action`: it was a change (a save, a delete), not a read (12.63: one nothing catches is said on screen). */
  constructor(public status: number, message: string, public action = false) {
    super(message);
  }
}

function storage(): Storage | null {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

/** This page, for as long as it's open: so live updates can leave out its own changes (12.65). */
export const clientId = Math.random().toString(36).slice(2, 12);

export const session = {
  token(): string | null {
    return storage()?.getItem(TOKEN_KEY) ?? null;
  },
  user(): string | null {
    return storage()?.getItem(USER_KEY) ?? null;
  },
  save(token: string, user: string) {
    storage()?.setItem(TOKEN_KEY, token);
    storage()?.setItem(USER_KEY, user);
  },
  clear() {
    storage()?.removeItem(TOKEN_KEY);
    storage()?.removeItem(USER_KEY);
    // Never show the previous session's data to the next sign-in.
    clearResources();
  },
};

type Listener = () => void;
const unauthorisedListeners = new Set<Listener>();
export function onUnauthorised(fn: Listener): () => void {
  unauthorisedListeners.add(fn);
  return () => unauthorisedListeners.delete(fn);
}

function said(body: { detail?: unknown } | null): string | null {
  if (typeof body?.detail === "string") return body.detail;
  if (Array.isArray(body?.detail)) return body.detail.map((d: { msg?: string }) => d.msg).join("; ");
  return null;
}

async function detail(response: Response): Promise<string> {
  try {
    const text = said(await response.clone().json());
    if (text !== null) return text;
  } catch {
    /* not JSON */
  }
  return response.statusText || `HTTP ${response.status}`;
}

/**
 * 11.4: everyday edits that can wait for a connection. With no connection, one of these is kept on the phone (the
 * outbox) and sent, in order, when SirisOS can be reached; the caller gets {queued: true}. Anything that controls a
 * device, approves something, runs a command, signs in or uploads a file is never queued: hours later it could be
 * wrong. Each has a label for the "waiting" list.
 */
const QUEUEABLE: [RegExp, string][] = [
  [/^\/api\/v1\/tasks(\/|$|\?)/, "A task change"],
  [/^\/api\/v1\/mind\/habits\//, "A habit"],
  [/^\/api\/v1\/mind\/(journal|mood|log|checkin)/, "Journal or mood"],
  [/^\/api\/v1\/health\/(log|goals)/, "A health log"],
  [/^\/api\/v1\/wrapup(\/|$)/, "The wrap-up"],
  [/^\/api\/v1\/work\/(timesheet|focus|todo-done|wrapup|cpd)/, "Work"],
  [/^\/api\/v1\/meals(\/|$|\?)/, "Meals"],
  [/^\/api\/v1\/budget\/(actuals\/(?!import)|balances|accounts|recurring)/, "Budget"],
  [/^\/api\/v1\/gym\/(routines|settings|exercises|gyms|bodyweight|measurements)/, "SETSTRA"],
  [/^\/api\/v1\/brain\/(edit|done)$/, "A Siris note"],
  [/^\/api\/v1\/career\/cpd/, "CPD"],
  [/^\/api\/v1\/goals(\/|$)/, "Goals"],
  [/^\/api\/v1\/(weekend\/routes|bins|garden\/watered|catchups)/, "Around the week"],
  [/^\/api\/v1\/plants\/(watered|damp)$/, "Watering plants"],
  [/^\/api\/v1\/travel(\/|$)/, "Trips"],
  [/^\/api\/v1\/review(\/|$)/, "Weekly review"],
  [/^\/api\/v1\/(brief\/dismiss|recap\/|resurface\/respond|brain\/debrief\/)/, "A card on Home"],
  [/^\/api\/v1\/home\/layout$/, "Home layout"],
];

type Keeper = (method: string, path: string, body: string | null, label: string) => boolean;
let keeper: Keeper | null = null;
/** The outbox registers itself here (no import cycle). */
export function setOfflineKeeper(fn: Keeper | null): void {
  keeper = fn;
}

function queueable(path: string, init: RequestInit): string | null {
  const method = (init.method ?? "GET").toUpperCase();
  if (method === "GET" || (init.body != null && typeof init.body !== "string")) return null;
  if (new Headers(init.headers).has("X-Sirisos-Replay")) return null;  // the outbox sending it: never queue twice
  const hit = QUEUEABLE.find(([re]) => re.test(path));
  return hit ? hit[1] : null;
}

function offlineAnswer(): Response {
  return new Response(JSON.stringify({ queued: true }), { status: 202, headers: { "Content-Type": "application/json" } });
}

export async function request(path: string, init: RequestInit = {}): Promise<Response> {
  const label = keeper ? queueable(path, init) : null;
  try {
    return await send(path, init);
  } catch (e) {
    const gone = e instanceof ApiError && (e.status === 0 || [502, 503, 504].includes(e.status) || (e.status >= 520 && e.status <= 524));
    if (label && gone && keeper?.((init.method ?? "POST").toUpperCase(), path, (init.body as string | undefined) ?? null, label)) return offlineAnswer();
    throw e;
  }
}

async function send(path: string, init: RequestInit = {}, renewed = false): Promise<Response> {
  const headers = new Headers(init.headers);
  const token = session.token();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const action = (init.method ?? "GET").toUpperCase() !== "GET";
  if (action) headers.set("X-Sirisos-Client", clientId);
  let response: Response;
  try {
    response = await fetch(path, { ...init, headers });
  } catch (e) {
    // Safari says only "Load failed": the connection dropped, or the phone
    // stopped waiting (about a minute), before any answer came back.
    if (e instanceof Error && e.name === "AbortError") throw e;
    throw new ApiError(0, "Lost the connection before SirisOS answered. If that started something long, it may still be running: check back in a minute.", action);
  }
  if (response.status === 401 && token) {
    // 12.23: in the iPhone app, the hour-long device session ran out: ask the app for a fresh one and try once more.
    if (!renewed) {
      const fresh = await nativeSession();
      if (fresh && fresh.token !== token) {
        session.save(fresh.token, fresh.user);
        return send(path, init, true);
      }
    }
    session.clear();
    unauthorisedListeners.forEach((fn) => fn());
  }
  if (!response.ok) throw new ApiError(response.status, await detail(response), action);
  if (action && CHANGES_TASKS.test(path)) tellTasksChanged();  // NEXT_VERSION: on to Apple Reminders
  return response;
}

/** The list of reads asked for together (batch.ts). If it can't get through, that's a read failing, not a change. */
setListSender(async (paths) => {
  try {
    return await send("/api/v1/batch", json({ paths }));
  } catch (e) {
    if (!(e instanceof ApiError)) throw e;
    if (e.status === 0 || e.status === 401) throw new ApiError(e.status, e.message);
    return new Response(null, { status: e.status }); // not this SirisOS, or not now: one by one
  }
});

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  if (!init && batching() && path.startsWith("/api/")) {
    const got = await readTogether(path);
    if (got) {
      if (got.status === 204) return undefined as T;
      // 401 for one read when the list itself got in: that read's own answer (a lock, not the sign-in).
      if (got.status >= 400) throw new ApiError(got.status, said(got.body as { detail?: unknown } | null) ?? `HTTP ${got.status}`);
      return got.body as T;
    }
  }
  const response = await request(path, init);
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export function json(body: unknown): RequestInit {
  return { method: "POST", body: JSON.stringify(body) };
}

export async function login(username: string, password: string): Promise<string> {
  const result = await api<{ access_token: string; username: string }>("/api/v1/auth/login", json({ username, password }));
  session.save(result.access_token, result.username);
  return result.username;
}
