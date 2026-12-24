import { withApproval } from "./approval";
import { api, json } from "./client";
import { withCronKey } from "./cron";

/** The servers' buttons, through SirisAI. Guarded by the same 2FA code as a cron change; SirisAI may also want its PIN, and the
 * server its sudo password (approval.ts). */
export type PowerAction = "reboot" | "shutdown" | "wake" | "updates" | "service" | "cancel";
export interface PowerServer { name: string; host: string | null; up: boolean; last_ok: string | null; actions: PowerAction[] }
export interface PowerOverview { available: boolean; set_up: boolean; two_factor: boolean; servers: PowerServer[] }
export interface Service { unit: string; name: string; description: string; failed: boolean }
export interface Controls { available: boolean; services: Service[]; pending: { action: "reboot" | "shutdown"; at: string } | null }

export const power = {
  get: () => api<PowerOverview>("/api/v1/server-power"),
  controls: (server: string) => api<Controls>(`/api/v1/server-power/${encodeURIComponent(server)}/controls`),
  act: (server: string, action: PowerAction, code: string, more: { delay_minutes?: number; service?: string } = {}) =>
    withCronKey(code, (key) => withApproval((secrets) => api<{ message: string }>("/api/v1/server-power", json({ key, server, action, ...more, ...secrets })))),
};
