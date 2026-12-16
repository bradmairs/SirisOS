import { api } from "./client";
import type { TaskItem } from "./tasks";

/** The working day (7.2): GET /api/v1/work. */
export interface WorkDay {
  date: string;
  local_time: string;
  hours: { start: string; end: string; on: boolean; workday: boolean; minutes_left: number | null; minutes_in: number | null };
  tasks: { groups: Partial<Record<"overdue" | "today" | "week", TaskItem[]>>; counts: Partial<Record<"overdue" | "today" | "week", number>> };
  todos: { task: string; note: string; due: string | null }[] | null;
  engineering: { current: { id: string; name: string; kind: string; tags: string[] } | null; active: { id: string; name: string; kind: string; tags: string[] }[] };
  cpd: { total: number; required: number; short: number; window?: { from: string; to: string };
    minimums?: { category: string; label: string; hours: number; minimum: number; short: number }[] } | null;
  week?: { days: { date: string; weekday: string; done: number; focus_min: number }[]; done_today: number; focus_today: number };
  apps?: { id: string; name: string; url: string; icon: string | null; note: string }[];
  /** 8.21: the focus timer's lengths and the Apps and tools tiles (`apps` null: automatic). */
  settings?: WorkSettings;
  notes?: { title: string; path: string; type: string; as_of: string; tags: string[]; excerpt: string }[] | null;
  /** The end-of-work wrap-up (7.5): due from 15 minutes before home time, unless done. */
  wrapup?: { due: boolean; saved: WorkWrapUpSaved | null; next_workday: string };
  /** How close the chartered application is, and how it's moved (7.5). */
  chartership?: Chartership | null;
}

export interface WorkWrapUpSaved { done: string; carried: number; first: string | null; note: string; cpd: unknown; saved_as: string | null; next_workday: string; at: string }

export interface ChartershipPoint { percent: number; solid: number; elements: number; evidence: number }
export interface Chartership {
  now: ChartershipPoint;
  trend: (ChartershipPoint & { week: string })[];
  change: { percent: number; solid: number; since: string };
  next: string | null;
  weakest: { id: string; title: string; strength: "none" | "thin" | "solid" }[];
}

export type CpdCategory = "area" | "risk" | "business" | "other";

/** 11.10: a day's working hours, or null for a day off. */
export type DayHours = { start: string; end: string } | null;
export interface WorkSettings { focus_min: number; break_min: number; apps: string[] | null; calculators: boolean; career: boolean;
  /** 11.10: Monday first; null (the whole list) for Times of day, Monday to Friday. */
  hours_by_day?: DayHours[] | null;
  /** 12.38: the tracker's rounding, lunch off each day's contracted hours, and where the flexi balance starts. */
  round_min?: 0 | 6 | 15; lunch_min?: number; flexi_from?: string | null; flexi_opening?: number }

/** 12.38: the Now tracker, one timer shared by every device. */
export interface TrackerFocus { minutes: number; break_min: number; ends: string; seconds_left: number; done: boolean }
export interface TrackerRunning { what: string; code: string; project: string; started: string; start: string; elapsed_min: number;
  focus: TrackerFocus | null; kept: boolean }
export interface Codeword { word: string; code: string; project: string }
export interface TrackerState {
  running: TrackerRunning | null; paused: { what: string; code: string; project: string; since: string } | null;
  today_h: number; recent: { what: string; code: string }[]; codewords: Codeword[]; round_min: number; at: string;
  closed?: TimesheetEntry | null;
}
export interface DayBlock { id: string | null; what: string; code: string; project: string; start: string; end: string; hours: number; running?: boolean }
export interface WorkDayView {
  date: string; today: string; hours: { start: string; end: string } | null;
  blocks: DayBlock[]; gaps: { start: string; end: string }[];
  meetings: { title: string; start: string; end: string; logged: boolean }[];
  untimed: { id: string; what: string; code: string; hours: number }[];
  /** Hours against the contract (item 5). */
  hours_today: { hours: number; expected: number };
  week: { hours: number; expected: number; expected_so_far: number; days: { date: string; weekday: string; hours: number; expected: number }[] };
  flexi: { since: string; opening: number; hours: number; with_today: number } | null;
}

/** 9.8: rough timesheet notes. */
export interface TimesheetEntry { id: string; date: string; what: string; hours: number; code: string;
  /** 12.38: from the tracker, or a gap filled. */
  start?: string; end?: string; project?: string; from?: string }
export interface TimesheetWeek {
  week_of: string; today?: string; hours: number; text: string;
  days: { date: string; hours: number; entries: TimesheetEntry[] }[];
  by_code: { code: string; hours: number }[]; recent_codes?: string[];
}

export const work = {
  timesheet: (on?: string) => api<TimesheetWeek>(`/api/v1/work/timesheet${on ? `?on=${on}` : ""}`),
  addTime: (e: { what: string; hours?: number | null; date?: string; code?: string; start?: string; end?: string; project?: string }) =>
    api<TimesheetWeek & { entry: TimesheetEntry }>("/api/v1/work/timesheet", { method: "POST", body: JSON.stringify(e) }),
  changeTime: (id: string, e: { what?: string; code?: string; start?: string; end?: string; hours?: number }) =>
    api<TimesheetWeek & { entry: TimesheetEntry }>(`/api/v1/work/timesheet/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify(e) }),
  tracker: () => api<TrackerState>("/api/v1/work/tracker"),
  start: (text: string, code?: string) => api<TrackerState>("/api/v1/work/tracker/start", { method: "POST", body: JSON.stringify({ text, ...(code ? { code } : {}) }) }),
  pause: () => api<TrackerState>("/api/v1/work/tracker/pause", { method: "POST" }),
  resume: () => api<TrackerState>("/api/v1/work/tracker/resume", { method: "POST" }),
  stop: () => api<TrackerState>("/api/v1/work/tracker/stop", { method: "POST" }),
  keep: () => api<TrackerState>("/api/v1/work/tracker/keep", { method: "POST" }),
  trackerFocus: (minutes: number | null) => api<TrackerState>("/api/v1/work/tracker/focus", { method: "POST", body: JSON.stringify({ minutes }) }),
  codewords: () => api<{ codewords: Codeword[]; projects: string[] }>("/api/v1/work/codewords"),
  saveCodeword: (word: string, code: string, project: string) =>
    api<{ codewords: Codeword[] }>(`/api/v1/work/codewords/${encodeURIComponent(word)}`, { method: "PUT", body: JSON.stringify({ code, project }) }),
  removeCodeword: (word: string) => api<{ codewords: Codeword[] }>(`/api/v1/work/codewords/${encodeURIComponent(word)}`, { method: "DELETE" }),
  day: (on?: string) => api<WorkDayView>(`/api/v1/work/day${on ? `?on=${on}` : ""}`),
  removeTime: (id: string) => api<{ deleted: string }>(`/api/v1/work/timesheet/${encodeURIComponent(id)}`, { method: "DELETE" }),
  settings: (s: Partial<WorkSettings>) => api<WorkSettings>("/api/v1/work/settings", { method: "PUT", body: JSON.stringify(s) }),
  get: () => api<WorkDay>("/api/v1/work"),
  /** 9.9: with a label, the block also goes on the timesheet notes (added to an entry for the same thing today). */
  focus: (minutes: number, label?: string, code?: string) =>
    api<{ today: number; timesheet?: unknown }>("/api/v1/work/focus", { method: "POST", body: JSON.stringify({ minutes, ...(label ? { label } : {}), ...(label && code ? { code } : {}) }) }),
  todoDone: () => api<{ ok: boolean }>("/api/v1/work/todo-done", { method: "POST" }),
  logCpd: (c: { title: string; hours: number; category: CpdCategory; date?: string; provider?: string }) =>
    api<{ record: unknown; cpd: WorkDay["cpd"] }>("/api/v1/work/cpd", { method: "POST", body: JSON.stringify(c) }),
  wrapUp: (w: { done: string; carry: string[]; first: string; note: string; cpd?: { title: string; hours: number; category: CpdCategory } | null }) =>
    api<WorkWrapUpSaved>("/api/v1/work/wrapup", { method: "POST", body: JSON.stringify(w) }),
};

/** How far through the working day `at` is, 0 to 1 (0 before it starts, 1 after it ends). */
export function dayFraction(start: string, end: string, at = new Date()): number {
  const m = (t: string) => Number(t.slice(0, 2)) * 60 + Number(t.slice(3, 5));
  const now = at.getHours() * 60 + at.getMinutes() + at.getSeconds() / 60;
  return Math.min(1, Math.max(0, (now - m(start)) / Math.max(1, m(end) - m(start))));
}

/** "3 h 20 min", "45 min". */
export function span(minutes: number): string {
  const m = Math.max(0, Math.round(minutes));
  const h = Math.floor(m / 60);
  return h ? `${h} h${m % 60 ? ` ${m % 60} min` : ""}` : `${m} min`;
}
