import { api, json } from "./client";

/** SirisOS 12.12: tasks that keep slipping, things that repeat, what changed, home watch, dinners, the notification log. */

export interface Slipping { id: string; title: string; due: string | null; snoozes: number; why: string; step: string }
export interface RepeatIdea { id: string; source: "tasks" | "bank"; key: string; title: string; every_days: number; gap: string; next: string; last: string; times: number; why: string }
export interface Change { id: string; kind: "task" | "budget" | string; ref: string; label: string; field: string; before: unknown; after: unknown; by: string; why: string; at: string; undoable?: boolean }
export interface NoteVersion { commit: string; at: string; message: string; added: string[]; removed: string[]; more?: number }
export interface HomeAlert { key: string; kind: "power" | "cold" | "door" | "leak" | "quiet" | string; entity: string; title: string; body: string; since: string; urgent: boolean }
export interface HomeWatch { alerts: HomeAlert[]; watching: number; learned: { power: number; cold: number; doors: number } }
export interface DinnerIdea { date: string; title: string; slug: string | null; recipe_id: string | null; ingredients: string[] | null; quick: boolean; why: string }
export interface DinnerPlan { start: string; suggestions: DinnerIdea[]; busy: string[]; why: string | null }
export interface LogItem { key: string; kind: string; label: string; title: string | null; outcome: string; at: string; steps: { at: string; what: string; why: string }[] }

export const smart = {
  slipping: () => api<{ items: Slipping[] }>("/api/v1/tasks/slipping"),
  triage: (id: string, action: "today" | "smaller" | "drop", step?: string) =>
    api<{ action: string; text: string }>(`/api/v1/tasks/${encodeURIComponent(id)}/triage`, json({ action, ...(step ? { step } : {}) })),
  repeats: () => api<{ items: RepeatIdea[] }>("/api/v1/tasks/repeats"),
  makeRepeat: (id: string, title?: string) => api<{ task: string; text: string }>(`/api/v1/tasks/repeats/${encodeURIComponent(id)}`, json(title ? { title } : {})),
  notAThing: (id: string) => api<{ ok: boolean }>(`/api/v1/tasks/repeats/${encodeURIComponent(id)}`, { method: "DELETE" }),
  /** A task ("sirisos:…") or budget line ("budget:…"), or "kind:budget" for every change of a kind. */
  history: (ref: string) => api<{ items: Change[] }>(`/api/v1/history?${new URLSearchParams(ref.startsWith("kind:") ? { kind: ref.slice(5) } : { ref })}`),
  undo: (id: string) => api<{ text: string }>(`/api/v1/history/${encodeURIComponent(id)}/undo`, { method: "POST" }),
  noteHistory: (title: string) => api<{ title: string; path: string; changes: NoteVersion[] }>(`/api/v1/brain/note/history?${new URLSearchParams({ title })}`),
  restoreNote: (title: string, commit: string) => api<unknown>("/api/v1/brain/note/restore", json({ title, commit })),
  homeWatch: () => api<HomeWatch>("/api/v1/home/watch"),
  normal: (key: string) => api<HomeWatch>("/api/v1/home/watch/normal", json({ key })),
  dinners: (start?: string) => api<DinnerPlan>(`/api/v1/meals/suggest${start ? `?start=${start}` : ""}`),
  acceptDinners: (items: DinnerIdea[], start?: string) =>
    api<unknown>("/api/v1/meals/suggest/accept", json({ start, items: items.map(({ date, title, slug, recipe_id, ingredients }) => ({ date, title, slug, recipe_id, ingredients })) })),
  log: (days = 7) => api<{ items: LogItem[] }>(`/api/v1/push/log?days=${days}`),
};

/** A value in a change, in words. */
export function shown(v: unknown): string {
  if (v === null || v === undefined || v === "") return "nothing";
  if (typeof v === "boolean") return v ? "yes" : "no";
  if (typeof v === "object") return JSON.stringify(v);
  return String(v);
}
