import { api, json } from "./client";

export type Topic = "apps" | "inbox" | "brief" | "career" | "home" | "nudges" | "gym";

export const TOPIC_LABELS: Record<Topic, string> = {
  apps: "An app goes down",
  inbox: "Alerts and approvals from SirisAI",
  brief: "Your daily brief is ready",
  career: "Career goals due and CPD reminders",
  home: "Home jobs due, warranties, the network and power",
  nudges: "Nudges: a free stretch when something's due, winding down for bed",
  gym: "SETSTRA: when your rest between sets is over (so you can lock the phone)",
};

export interface DeviceSubscription {
  endpoint: string;
  label: string;
  topics: Topic[];
  created_at: string;
  /** 6.0: when the last notification got through, and the last failure. */
  last_ok?: string | null;
  last_error?: string | null;
  last_error_at?: string | null;
  failing?: boolean;
  /** 7.9: the install it came from ("" before 7.9). */
  device?: string;
}

export const push = {
  key: () => api<{ public_key: string; topics: Topic[] }>("/api/v1/push/key"),
  list: () => api<{ subscriptions: DeviceSubscription[] }>("/api/v1/push/subscriptions"),
  subscribe: (sub: PushSubscriptionJSON, label: string, topics: Topic[]) => {
    const replaces = lastEndpoint();
    return api<DeviceSubscription>("/api/v1/push/subscribe", json({ endpoint: sub.endpoint, keys: sub.keys, label, topics, device: deviceId(),
      ...(replaces && replaces !== sub.endpoint ? { replaces } : {}) })).then((d) => { rememberEndpoint(d.endpoint); return d; });
  },
  unsubscribe: (endpoint: string) => api<{ removed: boolean }>("/api/v1/push/unsubscribe", json({ endpoint })),
  test: (endpoint: string) => api<{ sent: boolean }>("/api/v1/push/test", json({ endpoint })),
  /** 10.2: the morning and evening roundup. */
  digest: () => api<Digest>("/api/v1/push/digest"),
  setDigest: (d: { on?: boolean; times?: string[] }) => api<Digest>("/api/v1/push/digest", { method: "PUT", body: JSON.stringify(d) }),
};

/** 10.6: smarter notifications. */
export type KindMode = "auto" | "normal" | "roundup" | "off";
export interface SmartKind { kind: string; label: string; pushed: number; opened: number; ignored: number; spared: number; mode: KindMode; effective: "normal" | "roundup" | "off"; demoted: boolean; explicit: boolean }
/** 12.45: where notifications go, each on or off by itself: web push (browsers, the home-screen web app) and the iPhone app. */
export interface Channels { web: boolean; app: boolean }
export interface Smart { on: boolean; cap: number; channels?: Channels; kinds: SmartKind[]; week: { pushed: number; opened: number; ignored: number; spared: number }; using_now: boolean; devices: number; waiting: number }
export const smart = {
  get: () => api<Smart>("/api/v1/push/smart"),
  set: (c: { on?: boolean; cap?: number }) => api<Smart>("/api/v1/push/smart", { method: "PUT", body: JSON.stringify(c) }),
  setChannels: (c: Partial<Channels>) => api<Smart>("/api/v1/push/smart/channels", { method: "PUT", body: JSON.stringify(c) }),
  setKind: (kind: string, mode: KindMode) => api<Smart>(`/api/v1/push/smart/kinds/${encodeURIComponent(kind)}`, { method: "PUT", body: JSON.stringify({ mode }) }),
};

export interface Digest { on: boolean; times: string[]; waiting: number; titles: string[] }

/** Push works in this browser (on iPhone: only once SirisOS is on the Home Screen). */
export function pushSupported(): boolean {
  return typeof window !== "undefined" && "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
}

export function isIOS(): boolean {
  return /iPhone|iPad|iPod/.test(navigator.userAgent);
}

export function isStandalone(): boolean {
  return window.matchMedia?.("(display-mode: standalone)").matches || (navigator as Navigator & { standalone?: boolean }).standalone === true;
}

export function registerServiceWorker(): void {
  if (typeof navigator === "undefined" || !("serviceWorker" in navigator)) return;
  window.addEventListener("load", () => navigator.serviceWorker.register("/sw.js").catch(() => undefined));
}

function keyBytes(base64url: string): Uint8Array<ArrayBuffer> {
  const padded = (base64url + "=".repeat((4 - (base64url.length % 4)) % 4)).replace(/-/g, "+").replace(/_/g, "/");
  const raw = atob(padded);
  const out = new Uint8Array(new ArrayBuffer(raw.length));
  for (let i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
  return out;
}

export async function currentSubscription(): Promise<PushSubscription | null> {
  if (!pushSupported()) return null;
  const reg = await navigator.serviceWorker.getRegistration();
  return (await reg?.pushManager.getSubscription()) ?? null;
}

/** Ask permission, subscribe this browser and register it with SirisOS. */
export async function enablePush(topics: Topic[]): Promise<DeviceSubscription> {
  const permission = await Notification.requestPermission();
  if (permission !== "granted") throw new Error("Notifications are blocked for SirisOS in this browser's settings.");
  const reg = (await navigator.serviceWorker.getRegistration()) ?? (await navigator.serviceWorker.register("/sw.js"));
  await navigator.serviceWorker.ready;
  const { public_key } = await push.key();
  const sub = (await reg.pushManager.getSubscription()) ?? (await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(public_key) }));
  return push.subscribe(sub.toJSON(), deviceLabel(), topics);
}

/** 7.9: this install of SirisOS, so the server keeps one subscription per install and a phone never gets things twice. */
const DEVICE = "sirisos.push.device";
const ENDPOINT = "sirisos.push.endpoint";
export function deviceId(): string {
  try {
    let id = window.localStorage.getItem(DEVICE);
    if (!id) { id = `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`; window.localStorage.setItem(DEVICE, id); }
    return id;
  } catch { return ""; }
}
function lastEndpoint(): string | null { try { return window.localStorage.getItem(ENDPOINT); } catch { return null; } }
function rememberEndpoint(endpoint: string) { try { window.localStorage.setItem(ENDPOINT, endpoint); } catch { /* fine */ } }

/** On opening the app (7.9): if this install's subscription changed (iOS can renew it) or the server doesn't know it's
 * this install yet, register it again with the same topics, so the old one is dropped rather than kept as a second device. */
export async function syncPush(): Promise<void> {
  if (!pushSupported() || Notification.permission !== "granted") return;
  const sub = await currentSubscription();
  if (!sub) return;
  const listed = (await push.list()).subscriptions;
  const mine = listed.find((s) => s.endpoint === sub.endpoint);
  const prev = lastEndpoint();
  const was = mine ?? (prev ? listed.find((s) => s.endpoint === prev) : undefined);
  if (!was) return;  // turned off on purpose (or never on here): leave it
  if (mine && mine.device === deviceId() && prev === sub.endpoint) return;
  await push.subscribe(sub.toJSON(), deviceLabel(), was.topics);
}

export async function disablePush(): Promise<void> {
  const sub = await currentSubscription();
  if (!sub) return;
  await push.unsubscribe(sub.endpoint).catch(() => undefined);
  await sub.unsubscribe();
}

export function deviceLabel(): string {
  const ua = navigator.userAgent;
  if (/iPhone/.test(ua)) return "iPhone";
  if (/iPad/.test(ua)) return "iPad";
  if (/Android/.test(ua)) return "Android";
  if (/Mac/.test(ua)) return "Mac";
  if (/Windows/.test(ua)) return "Windows PC";
  return "This browser";
}
