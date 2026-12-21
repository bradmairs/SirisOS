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
}

export interface TaskList {
  date: string;
  groups: Record<TaskGroup, TaskItem[]>;
  counts: Record<TaskGroup, number>;
  /** 9.51: work tasks left out because it's the weekend, and whether it is. */
  hidden_work?: number;
  weekend?: boolean;
}

export interface NewTask {
  text?: string;
  title?: string;
  due?: string | null;
  time?: string | null;
  repeat?: Repeat;
  notes?: string;
  area?: "work" | "personal";
}

/** 9.9: Home Assistant's to-do lists, through SirisAI 6.97. */
export interface HomeListItem { summary: string; status: "needs_action" | "completed"; due?: string | null }
export interface HomeList { entity_id: string; name: string; items: HomeListItem[] }
export interface HomeLists { guest_mode: boolean; available: boolean; lists: HomeList[] | null }

export const homeLists = {
  get: () => api<HomeLists>("/api/v1/tasks/lists"),
  add: (id: string, item: string) => api<HomeLists>(`/api/v1/tasks/lists/${encodeURIComponent(id)}/items`, json({ item })),
  done: (id: string, item: string, done: boolean) => api<HomeLists>(`/api/v1/tasks/lists/${encodeURIComponent(id)}/done`, json({ item, done })),
};

export const tasks = {
  list: (all = false) => api<TaskList>(`/api/v1/tasks${all ? "?all=true" : ""}`),
  add: (task: NewTask) => api<{ id: string; title: string; due: string | null; time: string | null; repeat: Repeat }>("/api/v1/tasks", json(task)),
  done: (task: TaskItem) => api<{ id: string; action: string; next_due?: string }>(`/api/v1/tasks/${encodeURIComponent(task.id)}/done`,
    json(task.source === "siris" ? { note: task.note ?? task.detail, title: task.title } : {})),
  snooze: (id: string, until: string) => api<{ id: string; snoozed_until: string }>(`/api/v1/tasks/${encodeURIComponent(id)}/snooze`, json({ until })),
  update: (id: string, changes: Partial<NewTask>) => api(`/api/v1/tasks/${encodeURIComponent(id)}`, { ...json(changes), method: "PATCH" }),
  /** 12.65: the same to several of SirisOS's own tasks at once. `undo` takes it all back (upkeep.undo). */
  many: (ids: string[], action: "done" | "delete" | "move" | "area", more: { until?: string | null; area?: "work" | "personal" } = {}) =>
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
