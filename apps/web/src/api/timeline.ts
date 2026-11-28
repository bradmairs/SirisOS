import { api } from "./client";

/** 12.9: what happened each day, from every section. */
export interface TimelineEvent { at: string | null; day: string; kind: string; title: string; detail: string; url: string; id?: string }
export interface TimelineDay { day: string; events: TimelineEvent[]; kinds: string[] }
export interface TimelineSearch { q: string; count: number; events: TimelineEvent[]; last: TimelineEvent | null }

export const timelineApi = {
  day: (day: string) => api<TimelineDay>(`/api/v1/timeline?day=${day}`),
  search: (q: string) => api<TimelineSearch>(`/api/v1/timeline/search?q=${encodeURIComponent(q)}`),
};
