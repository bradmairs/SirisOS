import { api, json } from "./client";

export type GoalKind = "sleep_avg_h" | "rested_avg" | "mood_avg" | "running_km" | "cpd_hours" | "journal_days" | "tasks_done" | "chartered_ready" | "lift" | "count" | "done" | "measure";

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
  /** 12.48: tracked a way SirisAI made up: the measure's id, and for it the total so far, whether it counts days or
   *  amounts, over the year or as an average a week or month, and what's logged today. */
  measure?: string | null;
  total?: number | null;
  days_gone?: number;
  entry?: "day" | "amount";
  per?: "year" | "week" | "month" | "share";
  /** 12.79.0: what's counted one at a time: nights, for something done at night. */
  each?: "day" | "night";
  today_logged?: number;
  /** A mood goal's average and target in Apple's words ("Slightly pleasant"). */
  value_word?: string | null;
  target_word?: string | null;
  /** How many days (or nights) an average is of. */
  days_logged?: number;
  /** 12.53: the year hasn't started (YYYY-01-01): no progress is recorded or shown until then. */
  starts?: string;
}

/** 12.48: a way of tracking a goal, made up by SirisAI and kept for next time. */
export interface MeasureSpec {
  entry: "day" | "amount";
  per: "year" | "week" | "month" | "share";
  direction: "at_least" | "at_most";
  source: "manual" | "mindful" | "gym" | "run" | "brushing";
  unit: string;
  label: string;
}
export interface Measure extends MeasureSpec { id: string; by: "sirisai" | "you" }

/** 12.48: how SirisAI would track a goal. */
export interface GoalSuggestion {
  kind: GoalKind;
  measure: string | null;
  new_measure: MeasureSpec | null;
  target: number | null;
  unit: string;
  category: GoalCategory;
  why: string;
  /** "sirisai": SirisAI's model worked it out; "words": the goal said it plainly. */
  by: "sirisai" | "words";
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
  /** 12.48: the ways of tracking SirisAI has made up, offered in "How it's tracked". */
  measures?: Measure[];
  /** 12.53: set while the year hasn't started. */
  starts?: string | null;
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
  mood_avg: "Mood, on average (State of Mind in Apple Health)",
  count: "A number I'll count",
  done: "Done or not",
  measure: "A way SirisAI made up",
};

/** A mood goal's targets: where each of Apple's bands starts, -1 to 1 (the backend's mind.word). */
export const MOODS = [{ at: 0.143, label: "Slightly pleasant" }, { at: 0.43, label: "Pleasant" }, { at: 0.715, label: "Very pleasant" }] as const;

/** Tracked as an average: on track whenever it's at its target, however early in the year. */
export const isAverage = (g: Pick<YearGoal, "kind" | "per">) =>
  ["sleep_avg_h", "rested_avg", "mood_avg"].includes(g.kind) || (g.kind === "measure" && ["week", "month", "share"].includes(g.per ?? ""));

/** "Neutral (0.08), goal Slightly pleasant or better": a mood goal in words. Null for any other. */
export function moodFigure(g: { kind?: string; value: number | null; target_word?: string | null; value_word?: string | null }): string | null {
  if (g.kind !== "mood_avg") return null;
  const now = g.value == null ? "No mood logged yet" : `${g.value_word} (${g.value > 0 ? "+" : ""}${g.value.toFixed(2)})`;
  return `${now}, goal ${g.target_word === "Very pleasant" ? "Very pleasant" : `${g.target_word} or better`}`;
}

/** The fixed ways, in the order "How it's tracked" offers them (12.48: "measure" comes from the saved ones instead). */
export const FIXED_KINDS = (Object.keys(KIND_LABEL) as GoalKind[]).filter((k) => k !== "measure");

const G = "/api/v1/goals";

export interface NewGoalInput {
  title: string; kind: GoalKind; target?: number | null; unit?: string; exercise?: string; category?: GoalCategory;
  /** 12.48: a saved way of tracking, or a new one SirisAI suggested, saved with the goal. */
  measure?: string; new_measure?: MeasureSpec;
}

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
  /** 12.48: how SirisAI would track a goal, its target and category. */
  suggest: (title: string) => api<GoalSuggestion>(`${G}/suggest`, json({ title })),
  /** 12.48: a day ticked (1) or not (0), or a day's amount. */
  log: (year: number, id: string, day: string, amount: number) =>
    api<YearGoal>(`${G}/${encodeURIComponent(id)}/log?year=${year}`, json({ day, amount })),
  remove: (year: number, id: string) => api<void>(`${G}/${encodeURIComponent(id)}?year=${year}`, { method: "DELETE" }),
};
