import type { YearGoal } from "./goals";
import { api, json } from "./client";
import type { Tone } from "./types";

export interface BriefStatus {
  date: string;
  /** Inside the morning window and not dismissed today: open the brief by itself. */
  show: boolean;
  dismissed_today: boolean;
  from: string;
  until: string;
}

export interface BriefStory {
  title: string;
  url: string;
  source: string;
  published: string | null;
  topic: string;
  /** 12.12: which part of a mixed topic it's from (Games, Marvel, DC, Celebrities). */
  part?: string;
  /** Interests from Siris this story mentions. */
  matches: string[];
}

export interface Brief {
  date: string;
  weekday: string;
  generated_at: string;
  greeting: string;
  headline: string[];
  weather: {
    now: { temperature_c?: number; conditions?: string } | null;
    today: { high_c?: number; low_c?: number; conditions?: string; rain_chance_percent?: number } | null;
  };
  schedule: { title: string; time: string; start?: string | null; location?: string | null; calendar?: string | null }[];
  tasks: { title: string; detail?: string | null; tone: Tone; source: string }[];
  /** Picked in last night's wrap-up (2.10). */
  top3?: string[];
  todo: string[];
  email: { unread: number; important: { from: string; subject: string }[] } | null;
  health: string[];
  /** Today's readiness (5.7), from the Health section; null without enough data or in guest mode. */
  readiness?: import("./health").Readiness | null;
  /** The day's energy so far (5.9). */
  energy?: import("./health").Energy | null;
  /** Today's training session, and why it changed (6.1). */
  training?: { title: string; kind: string; km: number | null; changed: boolean; why: string | null; level: string | null } | null;
  /** SETSTRA's day (6.93): the next routine day with what to lift. */
  gym?: { done: boolean; title: string; lifts?: { name: string; sets: number; reps: string; weight: number | null }[]; more?: number; note?: string | null; days_since?: number | null } | null;
  /** 12.70: the year's goals, the most behind first, each with this week's step. Not in guest mode or older briefs. */
  year_goals?: BriefGoals | null;
  home: string[];
  apps_attention: { name: string; state: string; detail: string }[];
  brain: { inbox: number; auto_linked: number; pending_links: number; unsure_links: number; highlights: string[] };
  career?: {
    cpd: { total: number; required: number; records: number; expiring_90_days: number };
    next_steps: { title: string; detail: string; kind: string }[];
    goals: { title: string; target_date: string | null }[];
  } | null;
  news: { topics: { topic: string; stories: BriefStory[] }[]; interests_from?: string; feeds_failed?: number; feeds_total?: number };
  /** SirisAI's attention counts (ADR 110); null from an older SirisAI. */
  attention?: { open: number; urgent: number } | null;
  /** SirisAI's guest mode: personal sections were left out. */
  guest_mode?: boolean;
  unavailable: string[];
  status: BriefStatus;
  /** What's different from the last kept brief; null when there's none. */
  changes?: { since: string; label: string; lines: string[] } | null;
}

export interface BriefGoals {
  year: number; through_year: number; total: number; behind: number; on_track: number; done: number; more: number;
  goals: (Pick<YearGoal, "id" | "title" | "kind" | "target" | "unit" | "value" | "percent" | "state" | "done"> & { step: string | null })[];
}

export interface PastBrief {
  date: string;
  weekday: string;
  headline: string[];
}

export const brief = {
  /** 12.12: a story you opened, so the brief learns what you read. */
  // keepalive (12.15): opening a story leaves the app on an iPhone, and the request still has to arrive.
  opened: (s: BriefStory) => api<{ ok: boolean }>("/api/v1/brief/news/opened", { ...json({ title: s.title, topic: s.topic, source: s.source, part: s.part ?? null, matches: s.matches.slice(0, 10) }), keepalive: true }),
  learned: () => api<{ opened: number; interests: string[] }>("/api/v1/brief/news/learned"),
  forget: (term: string) => api<{ opened: number; interests: string[] }>("/api/v1/brief/news/forget", json({ term })),
  get: (fresh = false) => api<Brief>(`/api/v1/brief${fresh ? "?fresh=true" : ""}`),
  status: () => api<BriefStatus>("/api/v1/brief/status"),
  dismiss: () => api<BriefStatus>("/api/v1/brief/dismiss", { method: "POST" }),
  history: () => api<{ days: PastBrief[] }>("/api/v1/brief/history"),
  past: (day: string) => api<Brief>(`/api/v1/brief/history/${encodeURIComponent(day)}`),
};
