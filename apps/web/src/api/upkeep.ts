import { api, json } from "./client";

/** 12.64: Changes and Speed, under Server. */
export interface Change { id: string; action: "added" | "removed" | "changed"; label: string; detail: string[]; undone: boolean }
export interface Save { id: string; at: string; area: string; url: string; who: string; total: number; undoable: boolean; changes: Change[] }
export interface Changes { saves: Save[]; more: string | null; areas: string[]; keep_days: number }

export interface SpeedRow { name: string; count: number; average_ms: number; slow_ms: number; max_ms: number; failed: number; before_ms: number | null }
export interface SpeedError { on: "server" | "screen"; where: string; what: string; n: number; at: string }
export interface Speed { since: string; requests: number; quick_share: number | null; average_ms: number | null; screens: SpeedRow[]; routes: SpeedRow[]; errors: SpeedError[] }

export interface ChangeFilter { area?: string; by?: string; q?: string }

export const upkeep = {
  changes: (f: ChangeFilter, before?: string) => {
    const q = new URLSearchParams(Object.entries({ ...f, before }).filter((e): e is [string, string] => !!e[1]));
    return api<Changes>(`/api/v1/changes${q.size ? `?${q}` : ""}`);
  },
  undo: (id: string) => api<{ undone: number; text: string }>(`/api/v1/changes/${encodeURIComponent(id)}/undo`, { method: "POST" }),
  speed: () => api<Speed>("/api/v1/speed"),
  report: (body: { screens: { screen: string; ms: number }[]; errors: { screen: string; what: string }[] }) => api("/api/v1/speed/report", json(body)),
};
