import { api } from "./client";

/** 12.7: background jobs and how fresh the data from outside is. */
export interface Job {
  id: string; label: string; what: string; every_s: number; parent: string | null;
  state: "ok" | "failing" | "stale" | "waiting" | "off";
  runs?: number; failures?: number; streak?: number; last_run?: string; last_ok?: string; seconds?: number; detail?: string;
  last_error?: { at: string; error: string | null; trace?: string | null };
  /** 12.72: when you turned it off; whether its parent's switch did; whether it can be switched here; what you'd miss. */
  turned_off?: string | null; parent_off?: boolean; can_switch?: boolean; warning?: string | null;
}
export interface Feed { id: string; label: string; at: string | null; age_hours: number | null; stale_after_hours: number | null; stale: boolean; url: string; what: string }
export interface JobsOverview { jobs: Job[]; feeds: Feed[]; problems: number }

export const jobsApi = {
  overview: () => api<JobsOverview>("/api/v1/jobs"),
  switch: (id: string, on: boolean) => api<JobsOverview>(`/api/v1/jobs/${encodeURIComponent(id)}`, { method: "PUT", body: JSON.stringify({ on }) }),
  feeds: () => api<Feed[]>("/api/v1/jobs/feeds"),
};

/** "3 minutes ago", "5 hours ago", "2 days ago". */
export function ago(iso: string | null | undefined, now = Date.now()): string {
  if (!iso) return "never";
  const s = Math.max(0, (now - Date.parse(iso)) / 1000);
  if (s < 90) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} minutes ago`;
  if (s < 48 * 3600) return `${Math.round(s / 3600)} hour${Math.round(s / 3600) === 1 ? "" : "s"} ago`;
  return `${Math.round(s / 86400)} days ago`;
}
