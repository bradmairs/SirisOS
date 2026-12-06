import { api } from "./client";

export interface PairedDevice {
  id: string;
  name: string;
  platform: string;
  created_at: string;
  last_seen: string | null;
  /** 12.22: the app's version, and whether it's older than this server needs. */
  app_version?: string | null;
  app_outdated?: boolean;
}

/** The SirisOS iPhone and Watch apps (12.21): a code pairs one, and each has its own key. */
export const devices = {
  list: () => api<{ devices: PairedDevice[] }>("/api/v1/devices"),
  pair: () => api<{ code: string; expires_in: number }>("/api/v1/devices/pair", { method: "POST" }),
  stopPairing: () => api<{ code: null }>("/api/v1/devices/pair", { method: "DELETE" }),
  remove: (id: string) => api<{ removed: boolean }>(`/api/v1/devices/${encodeURIComponent(id)}`, { method: "DELETE" }),
};
