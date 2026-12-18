import { api, json } from "./client";

export type GoalKind = "sleep_avg_h" | "rested_avg" | "running_km" | "cpd_hours" | "journal_days" | "tasks_done" | "chartered_ready" | "lift" | "count" | "done";

/** 12.36: what part of life a goal is about. */
export type GoalCategory = "health" | "fitness" | "career" | "development" | "finance" | "relationships" | "personal";

export const CATEGORY_LABEL: Record<GoalCategory, string> = {
  health: "Health", fitness: "Fitness", career: "Career", development: "Development",
  finance: "Finance", relationships: "Relationships", personal: "Personal",
};

export interface CategorySummary { id: GoalCategory; label: string; goals: number; done: number; behind: number }

export interface YearGoal {
  id: string;
  title: string;
  kind: GoalKind;
  target: number | null;
  unit: string;
  progress: number;
  done: boolean;
  notes: string;
  /** Where it stands now: measured for the first four kinds, your count, or 1/0 for done. */
  value: number | null;
  percent: number | null;
  state: "done" | "on_track" | "behind" | "open" | "unknown";
  source: string | null;
  /** 12.36: yours, or guessed from how it's tracked and its words. */
  category?: GoalCategory;
  /** 12.39: a lift goal set in My SETSTRA, kept in step with it, and the day it's due (YYYY-MM-DD). */
  from_app?: "setstra" | "gym" | null;
  by?: string | null;
  reps?: number | null;
}

export interface YearGoals {
  year: number;
  today: string;
  through_year: number;
  goals: YearGoal[];
  /** January, and no goals yet for this year. */
  set_them: boolean;
  /** 8.3: SirisAI is asking to set this year's goals (January, until you say they're set). */
  setting_due?: boolean;
  /** 8.3: SirisAI is asking to review this year's goals (December, or a missed one in January). */
  review_due?: boolean;
  reviewed?: boolean;
  /** 12.39.1: lift goals from SETSTRA due in a later year than the one shown. */
  later?: { year: number; id: string; title: string; by: string | null }[];
  /** 12.36: each category with goals in it, in order. */
  categories?: CategorySummary[];
}

export const KIND_LABEL: Record<GoalKind, string> = {
  lift: "A lift: SETSTRA's best estimated 1RM this year (kg)",
  running_km: "Running (km, counted for you)",
  cpd_hours: "CPD hours (counted for you)",
  journal_days: "Journal days (counted for you)",
  tasks_done: "Tasks done (counted for you)",
  chartered_ready: "Chartered application ready (%, from Career)",
  sleep_avg_h: "Hours asleep a night, on average (from Apple Health)",
  rested_avg: "How rested you feel, on average (%, from the morning tap)",
  count: "A number I'll count",
  done: "Done or not",
};

const G = "/api/v1/goals";

export interface NewGoalInput { title: string; kind: GoalKind; target?: number | null; unit?: string; exercise?: string; category?: GoalCategory }

export interface GoalsPrompt {
  kind: "set" | "review"; year: number; goals: number;
  /** 12.36: December, after the review: it's next year's goals being asked for. */
  ahead?: boolean;
}

export const goals = {
  prompt: () => api<{ prompt: GoalsPrompt | null }>(`${G}/prompt`),
  markSet: (year: number) => api<{ prompt: GoalsPrompt | null }>(`${G}/set?year=${year}`, { method: "POST" }),
  review: (year: number, carry: string[]) => api<{ carried: YearGoal[]; into: number }>(`${G}/review?year=${year}`, json({ carry })),
  get: (year: number) => api<YearGoals>(`${G}?year=${year}`),
  add: (year: number, goal: NewGoalInput) => api<YearGoal>(`${G}?year=${year}`, json(goal)),
  change: (year: number, id: string, changes: Partial<Pick<YearGoal, "title" | "target" | "progress" | "done" | "notes" | "unit" | "category">>) =>
    api<YearGoal>(`${G}/${encodeURIComponent(id)}?year=${year}`, { ...json(changes), method: "PATCH" }),
  remove: (year: number, id: string) => api<void>(`${G}/${encodeURIComponent(id)}?year=${year}`, { method: "DELETE" }),
};
