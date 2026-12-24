import { api, json } from "./client";

/** The UPS: mains or battery, how long it would last, and the last power cuts. */
export interface UpsNow { state: "mains" | "battery" | "off" | "unknown"; low: boolean; charging: boolean; replace_battery: boolean; overloaded: boolean; model: string; charge: number | null; minutes_left: number | null; load: number | null; watts: number | null; volts: number | null }
export interface PowerCut { start: string; minutes: number; charge: number | null }
export interface Ups {
  set_up: boolean; cuts: PowerCut[]; host?: string; answering?: boolean; error?: string | null; at?: string | null;
  now?: UpsNow | null; cut?: { start: string; minutes: number } | null; listening?: string[] | null;
}

const U = "/api/v1/ups";
export const ups = {
  get: () => api<Ups>(U),
  connect: (host: string) => api<Ups>(U, { ...json({ host }), method: "PUT" }),
  disconnect: () => api<Ups>(U, { method: "DELETE" }),
};
