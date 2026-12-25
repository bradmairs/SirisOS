import { withApproval } from "./approval";
import { api, json } from "./client";
import { withCronKey } from "./cron";

/** The UPS: mains or battery, how long it would last, and the last power cuts. */
export interface UpsNow { state: "mains" | "battery" | "off" | "unknown"; low: boolean; charging: boolean; replace_battery: boolean; overloaded: boolean; model: string; charge: number | null; minutes_left: number | null; load: number | null; watts: number | null; volts: number | null }
export interface PowerCut { start: string; minutes: number; charge: number | null }
export interface Ups {
  set_up: boolean; cuts: PowerCut[]; host?: string; answering?: boolean; error?: string | null; at?: string | null;
  now?: UpsNow | null; cut?: { start: string; minutes: number } | null; listening?: string[] | null;
}

/** A server turning itself off before the battery runs out, set up over SSH by SirisAI (`practice` is "worked", or why it didn't). */
export interface ShutdownServer { name: string; has_ups: boolean; set_up: boolean; listening: boolean | null; practised_at: string | null; practice: string | null }
export interface ShutdownOverview { available: boolean; two_factor: boolean; servers: ShutdownServer[] }
export type ShutdownAction = "setup" | "practice" | "remove";

const U = "/api/v1/ups";
export const ups = {
  get: () => api<Ups>(U),
  connect: (host: string) => api<Ups>(U, { ...json({ host }), method: "PUT" }),
  disconnect: () => api<Ups>(U, { method: "DELETE" }),
  shutdown: () => api<ShutdownOverview>(`${U}/shutdown`),
  /** The UPS's password goes with this one request and is never stored. */
  act: (server: string, action: ShutdownAction, code: string, login: { user?: string; password?: string } = {}) =>
    withCronKey(code, (key) => withApproval((secrets) => api<ShutdownOverview & { message: string }>(`${U}/shutdown`, json({ key, server, action, ...login, ...secrets })))),
};
