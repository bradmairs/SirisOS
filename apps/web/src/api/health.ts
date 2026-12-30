import { api, json, request } from "./client";

export interface Contributor { key: string; label: string; unit: string; value: number | null; baseline: number | null; score: number; text: string }
export interface Readiness {
  date: string;
  score: number;
  band: "Primed" | "Steady" | "Recover";
  advice: string;
  early: boolean;
  contributors: Contributor[];
  summary: string;
  /** 5.9 (SirisAI 3.62): kept as it was this morning, so the day's HRV, a workout or a nap don't move it. */
  locked?: boolean;
  locked_at?: string;
  /** 12.102.3 (SirisAI 4.137.5): only on a score worked out without last night's sleep, with why. `waiting`: the night may still come in. */
  without_sleep?: { label: string; text: string; waiting: boolean } | null;
}
/** The day's energy (5.9, SirisAI 3.62): a Body Battery that starts from readiness at waking. */
export interface Energy {
  now: number;
  start: number;
  wake: string;
  timeline: { time: string; value: number }[];
  spent: { awake: number; activity: number; stress: number };
  regained: number;
  summary: string;
  /** No hourly data (Health Auto Export aggregated by day): worked out from the day's totals. */
  estimated: boolean;
  /** 12.69: it's My SETSTRA's charge, with the app's band and what each workout took. */
  source?: string;
  band?: "Charged" | "Steady" | "Low" | "Drained";
  workouts?: { label: string; time: string; points: number }[];
}
/** Strain 0-21 (6.4, SirisAI 4.03): today against a target from readiness. */
export interface Strain {
  today: number; target: [number, number]; status: "under" | "in range" | "over"; advice: string; max_hr: number;
  workouts: { name: string | null; start: string | null; minutes: number | null; strain: number }[];
  week: { date: string; strain: number }[];
}
/** The week's sleep in one report (6.4). */
export interface SleepWeek {
  nights: number; average: number | null; need: number; debt: number; bedtime_spread_min: number | null; short_nights: number;
  best: { date: string; hours: number }; worst: { date: string; hours: number }; factors: string[]; tip: string;
}
/** Is Health Auto Export set up right (6.4)? Each problem names the setting to change. */
export interface HealthSetup {
  connected: boolean; problems: string[];
  metrics?: { at: string; aggregation?: string; days_covered?: number } | null;
  workouts?: { at: string; days_covered?: number } | null;
}
export interface Trend { key: string; label: string; unit: string; week: number; baseline: number; change_pct: number; direction: "up" | "down" | "steady"; good: boolean | null }
export interface Night { date: string; hours: number | null; deep: number | null; rem: number | null; core: number | null; awake: number | null; in_bed: number | null; start: string | null; end: string | null }
export interface Point { date: string; value: number | null }
export interface Vital { key: string; label: string; unit: string; value: number; date: string; baseline: number | null; spread: number | null; state: "normal" | "high" | "low"; series: Point[] }
/** Energy is kept and shown in kcal, as Apple Health sends it (12.20: Brad's choice; kJ from 6.62). */
export const kcalOf = (kcal: number | null | undefined) => Math.round(kcal ?? 0);
export interface Workout { date: string; name: string; start: string; minutes: number | null; km: number | null; kcal: number | null; avg_hr: number | null; max_hr: number | null }

export interface WeightTrend { latest: number; latest_date: string; trend: number; per_week: number; goal_kg?: number; to_go_kg?: number; weeks_to_goal?: number | null; series: { date: string; weight: number; trend: number }[] }
export interface Insight { factor: string; minutes?: number; nights_with?: number; nights_without?: number; text: string;
  /** SirisAI 6.78: sleep, the next morning's recovery, or the month's trend, and whether it's good news. */
  kind?: "sleep" | "recovery" | "trend"; good?: boolean }
/** 12.59 (SirisAI 4.60): what sleep debt is counted against, and whether it counts in readiness. */
export interface SleepDebtSettings { target_h: number; in_readiness: boolean; updated_at: string | null }

export interface Bedtime { bedtime: string; wake: string; sleep_target_h: number; debt_7d: number; because: string; text: string;
  /** 12.44 (SirisAI 4.49): set by the 8-hour plan, with the day's caffeine cut-off. */
  plan?: boolean; caffeine_by?: string }
/** 12.44: one evening habit against the sleep that followed (patterns in your data, not proof). */
export interface RestedToday { date: string; available: boolean; today: number | null }
export interface SleepFactor { factor: string; evenings: number; others: number; sleep_diff_h: number; readiness_diff: number | null; rested_diff: number | null; weight: number; text?: string; costs?: boolean;
  /** 12.86.0: about the night itself (awake over an hour), not the evening before. */
  night?: boolean;
  /** How far back it was weighed: 365 for something too rare for the usual weeks. */
  days?: number }
/** 12.44 (SirisAI 4.49): the 8-hour sleep plan. Lights out moves earlier 15 minutes a week, after 5 nights made. */
export interface SleepPlan {
  on: boolean; target_h: number; wake: string; wake_set: boolean; goal_bed: string; bed: string; at_goal: boolean; step_min: number; made_needed: number;
  week: { start: string; made: number; nights: number; average_h: number | null };
  history: { week: string; bed: string; made: number; nights: number; stepped: boolean }[];
  month: { average_h: number | null; nights: number; at_target: number };
  caffeine_by: string; caffeine_text: string;
  rested: { average_pct: number | null; ratings: number; today: number | null };
  factors: { factors: SleepFactor[]; clearest: SleepFactor[]; text: string };
  gp: string | null; text: string;
}
/** 12.62 (SirisAI 4.63): one of yesterday's tags. `source` is "you", "apple_health" (ticked from what the iPhone sent) or null. */
export interface SleepTag {
  key: string; label: string; on: boolean; source: "you" | "apple_health" | null;
  /** 12.73 (SirisAI 4.72): shown before you open the rest, and whether Apple Health can fill it in. */
  front?: boolean; auto?: boolean;
  /** 12.86.0: about the night that followed, not the evening. */
  night?: boolean;
}
export interface SleepTags {
  guest_mode?: boolean; date: string; tags: SleepTag[];
  /** 12.86.0: how broken last night was, in a line. */
  night?: string | null;
  /** 12.73: a tag to try now there's room, and the ones taken off as never used. */
  suggest?: { key: string; label: string; auto: boolean } | null;
  removed?: { key: string; label: string; on: string }[] | null;
  /** The earliest evening that can be changed, and whether you set any of this one's tags. */
  first?: string | null; yours?: boolean | null;
}
/** An earlier evening: the tags it had, then the night and morning that followed. */
export interface TaggedEvening {
  date: string; tags: { key: string; label: string; source: "you" | "apple_health"; night: boolean }[]; yours: boolean;
  sleep_h: number | null; readiness: number | null; rested: number | null; without_sleep?: boolean;
}
export interface TagHistory { guest_mode?: boolean; first?: string | null; evenings?: TaggedEvening[] | null }
export interface RestedYear { year: number; available: boolean; average_pct: number | null; mornings: number; goal_pct: number | null }

/** 12.62 (SirisAI 4.63): what SirisAI learns from How rested you feel. Matches are correlations, -1 to 1. */
export interface RestedLearning {
  mornings: number; readiness_match: number | null; sleep_match: number | null; rested_sleep_h: number | null; tired_sleep_h: number | null;
  rested_readiness: number | null; tired_readiness: number | null; target_h: number; suggested_target_h: number | null;
  better_guide: "readiness" | "sleep" | null; text: string;
}
export interface HealthNote { id: number; day: string; kind: string; text: string; at: string }
export interface Goal { goal_id: number; metric: string; target: number; start: string; end: string; title: string; done: number; expected_by_now: number; percent: number | null; on_pace: boolean; needed_per_week: number | null }

export interface Health {
  today: string;
  available: boolean;
  guest_mode?: boolean;
  /** SirisOS's old store is still being moved into SirisAI (5.8). */
  migrating?: boolean;
  sources: { sirisai: boolean; health_auto_export: boolean; days: number; imports?: Record<string, { at: string; days?: number; last_day?: string; sent_on?: string; aggregation?: string }> };
  readiness: Readiness | null;
  /** SirisAI 4.44: the kept readiness of the last 90 mornings, oldest first (12.30's trend graph). */
  readiness_history?: { date: string; score: number | null; band?: string; without_sleep?: boolean }[];
  energy?: Energy | null;
  strain?: Strain | null;
  sleep_week?: SleepWeek | null;
  setup?: HealthSetup | null;
  sleep: {
    need: number; last_night: Night | null; score: number | null; debt_7d: number; bedtime_spread_min: number | null; average_7d: number | null; nights: Night[];
    /** SirisAI 4.60: hours owed against debt_target_h over the last 14 nights; null with fewer than 7 on file. */
    debt_h?: number | null; debt_nights?: number; debt_target_h?: number; debt_in_readiness?: boolean;
  };
  /** SirisAI 4.60: the sleep debt settings, the same in My SETSTRA. */
  sleep_debt_settings?: SleepDebtSettings | null;
  /** 12.62 (SirisAI 4.63): readiness and hours slept against How rested you feel. */
  rested_learning?: RestedLearning | null;
  activity: {
    steps: number | null; active_energy_kcal: number | null; exercise_minutes: number | null; stand_hours: number | null;
    load: { acute_min_per_day: number; chronic_min_per_day: number; ratio: number | null; zone: "low" | "sweet spot" | "building" | "spike" | null };
    exercise_series: Point[]; steps_series: Point[]; workouts: Workout[];
  };
  vitals: Vital[];
  /** 5.8, from SirisAI 3.51 */
  weight?: WeightTrend | null;
  /** `early` (6.1, SirisAI 3.82): two signs today alone; `likely`: two days running. */
  getting_sick?: { date: string; today: string[]; yesterday: string[]; level?: "early" | "likely" } | null;
  /** This week against your last 30 days (6.1). */
  trends?: Trend[];
  logged?: { water_ml: number | null; caffeine_mg: number | null; alcohol_drinks: number | null; mood: number | null; notes: HealthNote[] } | null;
  insights?: Insight[];
  bedtime?: Bedtime | null;
  /** 12.44: null when the plan is off (or SirisAI is older than 4.49). */
  sleep_plan?: SleepPlan | null;
}

export type LogKind = "water" | "caffeine" | "alcohol" | "mood" | "energy" | "symptom" | "supplement" | "medication" | "feeling" | "note";

async function upload<T>(path: string, file: File): Promise<T> {
  const body = new FormData();
  body.append("file", file);
  const r = await request(path, { method: "POST", body });
  return (await r.json()) as T;
}

export interface Sources {
  day: string; priority: string[];
  metrics: { metric: string; value: number; trusted: string; sources: { source: string; value: number; updated_at: string | null }[] }[];
  workouts: { name: string; start: string; minutes: number | null; source: string }[];
  sleep: { start: string; end: string } | null;
}

/** 12.78.0: recovery, training, sleep and body measurements side by side, and what stands out across them. */
type Way = "up" | "down" | "steady" | null;
export interface WeekPart { value: number; before: number | null; change?: number | null; direction: Way; points: (number | null)[] }
export interface HealthWeek {
  available: boolean; guest_mode?: boolean; compared?: boolean; ask?: boolean; today?: string; from?: string;
  recovery?: WeekPart | null;
  training?: (WeekPart & { sessions: number; change_pct: number | null; lifts: { change_pct: number; exercises: number; direction: Way; best: { name: string; change_pct: number } | null } | null }) | null;
  sleep?: (WeekPart & { target: number | null }) | null;
  body?: { part: string; label: string; unit: string; date: string; value: number; before: number | null; since: string | null; change: number | null; direction: Way }[];
  notes?: { key: string; text: string; good: boolean | null }[];
}
export type WokeKind = "temperature" | "noise" | "movement";
/** Your wake-ups against the bedroom's sensors in Home Assistant (SirisAI's app/health/woke.py). */
export interface Woke {
  guest_mode: boolean; available: boolean; sensors: Record<WokeKind, string[]> | null; chosen: boolean;
  choices: Record<WokeKind, { id: string; name: string }[]> | null; text: string | null;
  causes: { kind: string; likely: boolean; text: string }[] | null; nights: number; wakeups: number; read: number;
  recent: { day: string; wakes: { at: string; minutes: number; temperature: number | null; noise: boolean | null; movement: boolean | null }[] }[] | null;
}

export const health = {
  woke: () => api<Woke>("/api/v1/health/woke"),
  setWokeSensors: (sensors: Record<WokeKind, string[]>) => api<Woke>("/api/v1/health/woke/sensors", { method: "PUT", body: JSON.stringify(sensors) }),
  week: () => api<HealthWeek>("/api/v1/health/week"),
  sources: (day: string) => api<Sources>(`/api/v1/health/sources?day=${day}`),
  get: () => api<Health>("/api/v1/health"),
  today: () => api<{ readiness: Readiness | null; energy?: Energy | null; strain?: Strain | null; /** 12.104.0: null when no sleep was recorded last night. */ sleep?: { date: string; hours: number } | null }>("/api/v1/health/today"),
  /** Kept on the phone and sent later when there's no connection (7.7). */
  log: async (kind: LogKind, amount?: number, text?: string): Promise<{ logged: unknown; queued?: boolean }> => {
    try {
      return await api<{ logged: unknown }>("/api/v1/health/log", json({ kind, amount, text: text ?? "" }));
    } catch (e) {
      const { keep, unreachable } = await import("./outbox");
      if (unreachable(e) && keep({ kind: "health_log", log: { kind, amount, text } })) return { logged: null, queued: true };
      throw e;
    }
  },
  meal: (file: File) => upload<{ kcal: number; protein_g: number | null; note: HealthNote }>("/api/v1/health/meal", file),
  goals: () => api<{ goals: Goal[] }>("/api/v1/health/goals"),
  addGoal: (goal: { metric: string; target: number; end: string; start?: string; title?: string }) => api<{ goal: Goal }>("/api/v1/health/goals", json(goal)),
  /** 12.20: stop tracking a goal (SirisAI 4.42). */
  removeNote: (id: number) => api<{ removed: number }>(`/api/v1/health/notes/${id}`, { method: "DELETE" }),
  removeGoal: (id: number) => api<{ removed: number }>(`/api/v1/health/goals/${id}`, { method: "DELETE" }),
  /** 12.44: turn the 8-hour plan on or off, or change its target or wake-up time. */
  setSleepPlan: (change: { on?: boolean; target_h?: number; wake?: string; clear_wake?: boolean }) =>
    api<{ plan: SleepPlan | null }>("/api/v1/health/sleep-plan", { ...json(change), method: "PUT" }),
  /** 12.59: the sleep debt settings (SirisAI keeps them, My SETSTRA shares them). */
  sleepDebt: () => api<SleepDebtSettings>("/api/v1/health/sleep-debt"),
  /** 12.59: change them; every kept readiness morning is scored again. */
  setSleepDebt: (change: { target_h?: number; in_readiness?: boolean }) =>
    api<SleepDebtSettings & { changed?: boolean; rescored?: number }>("/api/v1/health/sleep-debt", { ...json(change), method: "PUT" }),
  /** 12.62: yesterday's tags (or `date`'s), ticked from Apple Health where it knows. */
  tags: (date?: string) => api<SleepTags>(`/api/v1/health/tags${date ? `?date=${date}` : ""}`),
  /** 12.73: add a tag to the list (a suggestion, or one that went), or turn a suggestion down for good. */
  changeTagList: (key: string, action: "add" | "decline") => api<SleepTags>("/api/v1/health/tags/list", { ...json({ key, action }), method: "PUT" }),
  /** 12.62: set some of an evening's tags. */
  tagHistory: (days: number, until?: string) => api<TagHistory>(`/api/v1/health/tags/history?days=${days}${until ? `&until=${until}` : ""}`),
  /** null takes back what you said, so the evening goes by Apple Health again. */
  setTags: (tags: Record<string, boolean | null>, date?: string) => api<SleepTags>("/api/v1/health/tags", { ...json({ tags, ...(date ? { date } : {}) }), method: "PUT" }),
  /** 12.51: whether this morning's "how rested?" is answered: a quick read, so Home's question doesn't wait on the overview. */
  restedToday: () => api<RestedToday>("/api/v1/health/rested"),
  /** NEXT_VERSION: How rested you feel, averaged from 1 January: the figure the year's goal goes by. */
  restedYear: () => api<RestedYear>("/api/v1/health/rested/year"),
  /** 12.44: this morning's "how rested do you feel?" (1-5). */
  rested: (rating: number) => api<{ date: string; rating: number; pct: number }>("/api/v1/health/rested", json({ rating })),
  backfill: (file: File) => upload<{ source: string; days: number; readings: number; workouts: number; from: string | null }>("/api/v1/health/apple-export", file),
  remove: (start: string, end: string, source = "") =>
    api<{ readings: number; workouts: number }>(`/api/v1/health/data?${new URLSearchParams({ start, end, ...(source ? { source } : {}) })}`, { method: "DELETE" }),
  async download(path: string, filename: string) {
    const url = URL.createObjectURL(await (await request(path)).blob());
    const a = Object.assign(document.createElement("a"), { href: url, download: filename });
    a.click();
    URL.revokeObjectURL(url);
  },
};

export const BAND_TONE: Record<Readiness["band"], string> = { Primed: "tone-good", Steady: "tone-warning", Recover: "tone-critical" };
