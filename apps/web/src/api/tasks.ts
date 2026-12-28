import { api, json } from "./client";

export type TaskGroup = "overdue" | "today" | "week" | "later" | "someday";
export type Repeat = "none" | "daily" | "weekdays" | "weekly" | "fortnightly" | "monthly" | "every";

export interface TaskItem {
  id: string;
  source: "sirisos" | "siris" | "reminder";
  title: string;
  detail: string | null;
  due: string | null;
  time: string | null;
  repeat: Repeat;
  /** 12.12: with repeat "every", how many days apart. */
  every_days?: number | null;
  group: TaskGroup;
  snoozed_until?: string | null;
  note?: string;
  /** Work or personal (4.9): set on the task, else guessed from its words (`area_set` false). */
  area?: "work" | "personal";
  area_set?: boolean;
  /** 12.91.0: the Siris project it's in, in SirisOS only (`project_set`: you put it there, or took it out). */
  project?: string | null;
  project_set?: boolean;
  /** 12.91.0: its list in Apple Reminders, a repeat only Reminders can work out ("Every 3 months"), and whether what
   *  changed here is still on its way there. */
  list?: string | null;
  repeat_words?: string | null;
  waiting?: boolean;
}

export interface TaskList {
  date: string;
  groups: Record<TaskGroup, TaskItem[]>;
  counts: Record<TaskGroup, number>;
  /** 9.51: work tasks left out because it's the weekend, and whether it is. */
  hidden_work?: number;
  weekend?: boolean;
  /** 12.91.0: this list is Apple Reminders. */
  reminders?: boolean;
}

/** 12.91.0: Apple Reminders as the task list, synced by the iPhone app. */
export interface RemindersStatus {
  state: "new" | "on" | "undoing" | "off";
  last_sync: string | null;
  phone: string | null;
  problem: string | null;
  waiting?: number;
  default_list?: string | null;
  checked?: boolean;
  errors?: { title: string; error: string }[];
  held?: string[];
  move?: { at: string; total: number; arrived: number; tasks: { title: string; due: string | null; how: "moved" | "there" | "done" | "deleted" | "waiting" | "missing" }[] };
}

const R = "/api/v1/tasks/reminders";
export const reminders = {
  status: () => api<RemindersStatus>(R),
  undo: () => api<{ back: number; text: string }>(`${R}/undo`, { method: "POST" }),
  checked: () => api<RemindersStatus>(`${R}/checked`, { method: "POST" }),
  held: (action: "remove" | "restore") => api<{ tasks: number; text: string }>(`${R}/held`, json({ action })),
};

export interface NewTask {
  text?: string;
  title?: string;
  due?: string | null;
  time?: string | null;
  repeat?: Repeat;
  notes?: string;
  area?: "work" | "personal";
  project?: string | null;
}

/** 9.9: Home Assistant's to-do lists, through SirisAI 6.97. */
export interface HomeListItem { summary: string; status: "needs_action" | "completed"; due?: string | null; section?: string | null }
/** `sections`: on the shopping list, the parts of the shop with something still to get, in the order of the shop (SirisAI 4.136). */
export interface HomeList { entity_id: string; name: string; items: HomeListItem[]; sections?: string[] | null }
/** 12.100: your own lists, which SirisAI keeps (4.130.0). `own` is missing from an older SirisAI. */
export interface OwnList { id: string; name: string; items: { text: string; done: boolean }[]; touched_at?: string | null }
export interface HomeLists { guest_mode: boolean; available: boolean; lists: HomeList[] | null; own?: OwnList[] | null; can_restore?: string | null }

export const homeLists = {
  get: () => api<HomeLists>("/api/v1/tasks/lists"),
  add: (id: string, item: string) => api<HomeLists>(`/api/v1/tasks/lists/${encodeURIComponent(id)}/items`, json({ item })),
  done: (id: string, item: string, done: boolean) => api<HomeLists>(`/api/v1/tasks/lists/${encodeURIComponent(id)}/done`, json({ item, done })),
};

const OWN = "/api/v1/tasks/lists/own";
const own = (id: string, what: string, body: unknown = {}) => api<HomeLists>(`${OWN}/${encodeURIComponent(id)}/${what}`, json(body));

export const ownLists = {
  make: (name: string) => api<HomeLists>(OWN, json({ name })),
  restore: () => api<HomeLists>(`${OWN}/restore`, json({})),
  remove: (id: string) => api<HomeLists>(`${OWN}/${encodeURIComponent(id)}`, { method: "DELETE" }),
  again: (id: string) => own(id, "again"),
  add: (id: string, item: string) => own(id, "items", { item }),
  done: (id: string, item: string, done: boolean) => own(id, "done", { item, done }),
  removeItem: (id: string, item: string) => own(id, "remove", { item }),
};

export const tasks = {
  list: (all = false) => api<TaskList>(`/api/v1/tasks${all ? "?all=true" : ""}`),
  add: (task: NewTask) => api<{ id: string; title: string; due: string | null; time: string | null; repeat: Repeat }>("/api/v1/tasks", json(task)),
  done: (task: TaskItem) => api<{ id: string; action: string; next_due?: string }>(`/api/v1/tasks/${encodeURIComponent(task.id)}/done`,
    json(task.source === "siris" ? { note: task.note ?? task.detail, title: task.title } : {})),
  snooze: (id: string, until: string) => api<{ id: string; snoozed_until: string }>(`/api/v1/tasks/${encodeURIComponent(id)}/snooze`, json({ until })),
  update: (id: string, changes: Partial<NewTask>) => api(`/api/v1/tasks/${encodeURIComponent(id)}`, { ...json(changes), method: "PATCH" }),
  /** 12.65: the same to several of SirisOS's own tasks at once. `undo` takes it all back (upkeep.undo). */
  many: (ids: string[], action: "done" | "delete" | "move" | "area" | "project", more: { until?: string | null; area?: "work" | "personal"; project?: string | null } = {}) =>
    api<{ changed: number; missing: number; undo: string | null; queued?: boolean }>("/api/v1/tasks/many", json({ ids, action, ...more })),
  remove: (id: string) => api(`/api/v1/tasks/${encodeURIComponent(id)}`, { method: "DELETE" }),
};

/** "remind me to…" (or "todo:") in quick capture becomes a task, not a note. */
export const isTaskText = (text: string) => /^\s*(remind me( to)?|todo:?|to do:?|task:)\s+/i.test(text);

export const GROUP_LABEL: Record<TaskGroup, string> = { overdue: "Overdue", today: "Today", week: "This week", later: "Later", someday: "Someday" };

export function dueLabel(t: Pick<TaskItem, "due" | "time" | "group">, today = new Date()): string {
  if (!t.due) return "";
  const d = new Date(`${t.due}T00:00:00`);
  const days = Math.round((d.getTime() - new Date(today.getFullYear(), today.getMonth(), today.getDate()).getTime()) / 86_400_000);
  const day = days === 0 ? "Today" : days === 1 ? "Tomorrow" : days === -1 ? "Yesterday" : days < 0 ? `${-days} days late`
    : days < 7 ? d.toLocaleDateString(undefined, { weekday: "long" }) : d.toLocaleDateString(undefined, { day: "numeric", month: "short" });
  return t.time ? `${day} · ${t.time}` : day;
}
