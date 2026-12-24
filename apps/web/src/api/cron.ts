import { withApproval } from "./approval";
import { api, ApiError, json } from "./client";

/** 12.58: cron jobs on the servers, through SirisAI (4.59). */
export interface CronJob {
  host: string; schedule: string; command: string; line: string; enabled: boolean;
  /** The comment line above it. */
  name?: string;
  /** The schedule in words. */
  description: string;
  /** The command without SirisAI's watching around it. */
  inner: string;
  next_run: string | null; last_run: string | null;
  watched: boolean; last_exit: number | null; last_exit_at: string | null;
  source: string; run_as: string; editable: boolean;
  /** What would likely stop it working. */
  advice?: string[];
  /** 12.62: "crontab" (the account's own) or "system" (/etc/crontab, /etc/cron.d: changeable as root or with sudo). */
  kind?: "crontab" | "system";
  /** A system job's file. */
  file?: string;
}
/** 12.62: a job Hermes Agent runs itself, from its own jobs.json (not a crontab). */
export interface HermesJob {
  host: string; kind: "hermes"; id: string; name: string; prompt: string;
  /** A cron expression, or Hermes's own words ("every 60m"). */
  schedule: string; description: string; enabled: boolean; state: string;
  next_run: string | null; last_run: string | null; last_status: string | null; last_error: string | null;
  profile: string; home: string; source: string; editable: boolean;
}
export interface CronHost {
  host: string; hostname?: string | null; uptime?: string | null; utc_offset?: string | null; reachable: boolean; error?: string; log_available?: boolean; jobs: CronJob[];
  /** 12.62: "root", "sudo" or "none": whether the system files can be changed. */
  system_access?: string;
  hermes?: HermesJob[];
}
export interface CronOverview { available: boolean; hosts: CronHost[]; at: string | null; cached: boolean; two_factor: boolean }
export interface CronPreview { valid: boolean; description: string | null; next_runs: string[]; advice: string[]; error: string | null }
export type CronAction = "add" | "change" | "delete" | "enable" | "disable" | "watch" | "unwatch" | "run";
export interface CronEdit {
  action: CronAction; host: string; line?: string; schedule?: string; command?: string; name?: string; watch?: boolean;
  /** 12.62: a system job's file, or a Hermes job's id, home and prompt. */
  file?: string; hermes_id?: string; hermes_home?: string; prompt?: string;
}

const C = "/api/v1/cron";

/** The key from the last 2FA code. Only in this page's memory: a reload asks again. */
let unlocked: { key: string; until: number } | null = null;
export const isUnlocked = () => !!unlocked && unlocked.until > Date.now();
export const lockCron = () => { unlocked = null; };

/** Runs a guarded change with the key from the last 2FA code, unlocking with `code` first when it has run out. */
export async function withCronKey<T>(code: string, run: (key: string) => Promise<T>): Promise<T> {
  if (!isUnlocked()) {
    const r = await api<{ key: string; expires_in: number }>(`${C}/unlock`, json({ code }));
    unlocked = { key: r.key, until: Date.now() + (r.expires_in - 10) * 1000 };
  }
  try {
    return await run(unlocked!.key);
  } catch (e) {
    if (e instanceof ApiError && e.status === 403 && e.message.startsWith("locked")) lockCron();
    throw e;
  }
}

export const cron = {
  overview: (cached = false) => api<CronOverview>(`${C}${cached ? "?cached=true" : ""}`),
  preview: (schedule: string, command: string, host: string) => api<CronPreview>(`${C}/preview`, json({ schedule, command, host })),
  /** Makes one change, unlocking with `code` first when the last code has run out. */
  edit: (change: CronEdit, code: string) => withCronKey(code, (key) => withApproval((secrets) => api<{ line?: string }>(`${C}/edit`, json({ ...change, key, ...secrets })))),
  /** A server to read, as user@address, or one to stop reading. SirisAI may want its own PIN: the error starts "pin:". */
  addHost: (target: string, code: string, pin?: string) => withCronKey(code, (key) => api<{ hostname?: string }>(`${C}/hosts`, json({ key, target, pin: pin || null }))),
  removeHost: (target: string, code: string, pin?: string) => withCronKey(code, (key) => api<unknown>(`${C}/hosts/remove`, json({ key, target, pin: pin || null }))),
};

/** "When it runs", as the pickers show it. */
export interface When { kind: "minutes" | "hourly" | "daily" | "weekly" | "monthly" | "startup" | "custom"; every: number; minute: number; time: string; days: number[]; date: number; custom: string }
export const EVERY = [5, 10, 15, 20, 30];
export const START: When = { kind: "daily", every: 15, minute: 0, time: "03:00", days: [0], date: 1, custom: "0 3 * * *" };

export function toSchedule(w: When): string {
  const [h, m] = w.time.split(":").map(Number);
  const at = `${m || 0} ${h || 0}`;
  switch (w.kind) {
    case "minutes": return `*/${w.every} * * * *`;
    case "hourly": return `${w.minute} * * * *`;
    case "daily": return `${at} * * *`;
    case "weekly": return `${at} * * ${[...w.days].sort().join(",")}`;
    case "monthly": return `${at} ${w.date} * *`;
    case "startup": return "@reboot";
    case "custom": return w.custom.trim();
  }
}

/** The pickers for a schedule that's there already; anything they can't show opens as custom. */
export function fromSchedule(schedule: string): When {
  const text = schedule.trim().replace(/\s+/g, " ");
  const plain = ({ "@hourly": "0 * * * *", "@daily": "0 0 * * *", "@midnight": "0 0 * * *", "@weekly": "0 0 * * 0", "@monthly": "0 0 1 * *" } as Record<string, string>)[text] ?? text;
  const w: When = { ...START, custom: text };
  if (plain === "@reboot") return { ...w, kind: "startup" };
  const [min, hour, dom, month, dow] = plain.split(" ");
  const n = /^\d+$/;
  const step = /^\*\/(\d+)$/.exec(min ?? "");
  if (month !== "*" || !dow) return { ...w, kind: "custom" };
  if (hour === "*" && dom === "*" && dow === "*") {
    if (step && EVERY.includes(+step[1])) return { ...w, kind: "minutes", every: +step[1] };
    if (n.test(min)) return { ...w, kind: "hourly", minute: +min };
  }
  if (n.test(min) && n.test(hour)) {
    const time = `${hour.padStart(2, "0")}:${min.padStart(2, "0")}`;
    if (dom === "*" && dow === "*") return { ...w, kind: "daily", time };
    if (dom === "*" && /^[0-7](,[0-7])*$/.test(dow)) return { ...w, kind: "weekly", time, days: [...new Set(dow.split(",").map((d) => +d % 7))] };
    if (dom === "*" && dow === "1-5") return { ...w, kind: "weekly", time, days: [1, 2, 3, 4, 5] };
    if (dow === "*" && n.test(dom)) return { ...w, kind: "monthly", time, date: +dom };
  }
  return { ...w, kind: "custom" };
}
