import { api, json } from "./client";
import { withCronKey } from "./cron";

/** Restart, shut down or wake a server, through SirisAI. Guarded by the same 2FA code as a cron change. */
export type PowerAction = "reboot" | "shutdown" | "wake";
export interface PowerServer { name: string; host: string | null; up: boolean; last_ok: string | null; actions: PowerAction[] }
export interface PowerOverview { available: boolean; set_up: boolean; two_factor: boolean; servers: PowerServer[] }

export const power = {
  get: () => api<PowerOverview>("/api/v1/server-power"),
  act: (server: string, action: PowerAction, code: string) => withCronKey(code, (key) => api<{ message: string }>("/api/v1/server-power", json({ key, server, action }))),
};
