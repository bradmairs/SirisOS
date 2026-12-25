import { api } from "./client";

/** 12.55: an iPhone with the SirisOS app's notifications on. Web push is archived: this web app no longer turns it on. */
export interface Phone {
  device: string; label: string; topics: string[];
  /** Through Apple, the moment SirisOS sends it; otherwise when the app collects it. */
  instant: boolean;
  /** The app has sent its push token. */
  token: boolean;
  last_collected?: string | null; last_ok?: string | null; last_error?: string | null;
}
export interface Phones { key: { on: boolean; missing: string[] }; phones: Phone[]; /** Browsers still set up from before. */ browsers: number }

export const push = {
  phones: () => api<Phones>("/api/v1/push/phones"),
  test: (device: string) => api<Phones & { sent: boolean; instant: boolean; detail: string }>(`/api/v1/push/phones/${encodeURIComponent(device)}/test`, { method: "POST" }),
  /** Apple's push key, kept on the server and never sent back. */
  saveKey: (p8: string, key_id: string, team_id: string) => api<Phones>("/api/v1/push/phones/key", { method: "PUT", body: JSON.stringify({ p8, key_id, team_id }) }),
  /** 10.2: the morning and evening roundup. */
  digest: () => api<Digest>("/api/v1/push/digest"),
  setDigest: (d: { on?: boolean; times?: string[] }) => api<Digest>("/api/v1/push/digest", { method: "PUT", body: JSON.stringify(d) }),
};

/** 10.6: smarter notifications. */
export type KindMode = "auto" | "normal" | "roundup" | "off";
export interface SmartKind { kind: string; label: string; pushed: number; opened: number; ignored: number; spared: number; mode: KindMode; effective: "normal" | "roundup" | "off"; demoted: boolean; explicit: boolean; group?: string }
export interface Smart { on: boolean; cap: number; kinds: SmartKind[]; groups?: string[]; week: { pushed: number; opened: number; ignored: number; spared: number }; using_now: boolean; devices: number; waiting: number }
export const smart = {
  get: () => api<Smart>("/api/v1/push/smart"),
  set: (c: { on?: boolean; cap?: number }) => api<Smart>("/api/v1/push/smart", { method: "PUT", body: JSON.stringify(c) }),
  setKind: (kind: string, mode: KindMode) => api<Smart>(`/api/v1/push/smart/kinds/${encodeURIComponent(kind)}`, { method: "PUT", body: JSON.stringify({ mode }) }),
};

export interface Digest { on: boolean; times: string[]; waiting: number; titles: string[] }

export function isIOS(): boolean {
  return /iPhone|iPad|iPod/.test(navigator.userAgent);
}

export function isStandalone(): boolean {
  return window.matchMedia?.("(display-mode: standalone)").matches || (navigator as Navigator & { standalone?: boolean }).standalone === true;
}

/** The service worker keeps SirisOS working with no signal. */
export function registerServiceWorker(): void {
  if (typeof navigator === "undefined" || !("serviceWorker" in navigator)) return;
  window.addEventListener("load", () => navigator.serviceWorker.register("/sw.js").catch(() => undefined));
}

/** 7.9: this install of SirisOS, so the server knows which device is in use. */
const DEVICE = "sirisos.push.device";
export function deviceId(): string {
  try {
    let id = window.localStorage.getItem(DEVICE);
    if (!id) { id = `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`; window.localStorage.setItem(DEVICE, id); }
    return id;
  } catch { return ""; }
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
