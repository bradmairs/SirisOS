import { api } from "./client";

/** 12.17: meeting minutes from a transcript. */
export interface MinutesMeta { title: string; project: string; date: string; time: string; location: string; chair: string; minute_taker: string; attendees: string[]; apologies: string[] }
export interface MinutesItem { heading: string; points: string[]; decisions: string[] }
export interface MinutesAction { action: string; owner: string; due: string; status: string }
export interface MinutesBody { summary: string; items: MinutesItem[]; actions: MinutesAction[]; next_meeting: string }
export interface Filed { topic: string; learning: string; note: string; action: string; path: string }
export interface Learning { status: "learning" | "done" | "failed"; filed: Filed[]; error: string | null }
export interface MeetingMinutes {
  id: string; created: string; updated: string; status: "queued" | "writing" | "done" | "failed"; progress: [number, number]; error: string | null;
  meta: MinutesMeta; speakers: string[]; minutes: MinutesBody | null; learning: Learning | null; transcript_chars: number; transcript_start: string;
}
export interface MinutesListItem { id: string; status: MeetingMinutes["status"]; error: string | null; created: string; updated: string; meta: MinutesMeta; actions: number; learned: number }

const M = "/api/v1/engineering/minutes";
export const minutesApi = {
  list: () => api<MinutesListItem[]>(M),
  get: (id: string) => api<MeetingMinutes>(`${M}/${id}`),
  create: (form: FormData) => api<MeetingMinutes>(M, { method: "POST", body: form }),
  change: (id: string, body: { meta?: MinutesMeta; minutes?: MinutesBody }) => api<MeetingMinutes>(`${M}/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  redo: (id: string) => api<MeetingMinutes>(`${M}/${id}/redo`, { method: "POST" }),
  learn: (id: string) => api<MeetingMinutes>(`${M}/${id}/learn`, { method: "POST" }),
  link: (id: string) => api<{ url: string; filename: string }>(`${M}/${id}/link`),
  remove: (id: string) => api<{ ok: boolean }>(`${M}/${id}`, { method: "DELETE" }),
};
