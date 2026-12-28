import { api, json } from "./client";

/** SirisOS 12.14: check it live, done for you, things that come together, did you mean to, the week's power, a year ago,
 * how decisions turned out, ask your life, this weekend's picks and the trip recap. */

export interface CheckResult { name: string; state: "ok" | "warn" | "fail" | "skip"; detail: string }
export interface PhoneCheck { id: string; title: string; how: string; ok?: boolean; note?: string; at?: string }
export interface LiveCheck { ran: string | null; results: CheckResult[]; counts: Record<string, number>; phone: PhoneCheck[]; phone_done: number }

export interface DoneItem { id: string; who: string; time: string; what: string; why: string; area: string; outcome: string; undo: string | null }
export interface DoneForYou { days: number; count: number; items: DoneItem[]; learned: { target: string; how: string; fixes_this_week: number }[]; sirisai: boolean; summary: string }

export interface Together { id: string; a: string; b: string; times: number; of: number; on: string; task: string; text: string }
export interface SpendCheck { id: string; kind: "twice" | "unusual" | "overseas" | "new"; shop: string; date: string; amount: number; description: string; title: string; why: string }
export interface EnergyStory { from: string; to: string; kwh: number; last_kwh: number | null; change_pct: number | null; cost: number | null; last_cost: number | null;
  /** NEXT_VERSION: last week's kWh and the cost of each, and what the total is of. */
  top: { name: string; kwh: number; share: number | null; last_kwh?: number | null; cost?: number | null }[]; tip: string | null; estimated: boolean;
  whole_house?: boolean; devices?: number }
export interface YearAgo { from: string; to: string; lines: { kind: string; text: string; day: string; url: string }[];
  notes: { title: string; when: string | null; text: string; ago: string | null }[]; decisions: { date: string; text: string }[] }
export interface DecisionDue { id: string; date: string; text: string; stage: string; question: string }
export interface Picks { watch: { kind: string; title: string; when: string | null; why: string; match: boolean }[]; play: { title: string; url: string; source: string }[];
  read: { title: string; url: string; source: string }[]; guest_mode?: boolean }
export interface TripRecap { id: string; destination: string; start: string; end: string; days: number; walks: { title: string; detail: string; day: string }[];
  workouts: number; spent: number; top_shops: { shop: string; amount: number }[]; photos: number }
export interface SmartHome { energy: EnergyStory | null; year_ago: YearAgo | null; picks: Picks | null; decisions: DecisionDue[]; together: Together[];
  spending: SpendCheck[]; trip_recap: TripRecap | null }
export interface LifeAnswer { answer: string; chart: { type: "bar" | "line"; points: { label: string; value: number }[]; unit: string } | null;
  spec: Record<string, unknown> | null; event?: { day: string; title: string; url: string } }

const enc = encodeURIComponent;

export const smart2 = {
  home: () => api<SmartHome>("/api/v1/smart/home"),
  liveCheck: () => api<LiveCheck>("/api/v1/livecheck"),
  runLiveCheck: () => api<LiveCheck>("/api/v1/livecheck/run", { method: "POST" }),
  tick: (id: string, ok: boolean, note = "") => api<LiveCheck>(`/api/v1/livecheck/${enc(id)}`, json({ ok, note })),
  done: (days = 7) => api<DoneForYou>(`/api/v1/done-for-you?days=${days}`),
  undo: (id: string) => api<{ text: string }>("/api/v1/done-for-you/undo", json({ id })),
  togetherTask: (id: string) => api<{ text: string }>(`/api/v1/together/${id.split("/").map(enc).join("/")}/task`, { method: "POST" }),
  notRelated: (id: string) => api<{ ok: boolean }>(`/api/v1/together/${id.split("/").map(enc).join("/")}`, { method: "DELETE" }),
  spendingChecks: () => api<{ items: SpendCheck[] }>("/api/v1/spending/checks"),
  fine: (id: string) => api<{ text: string }>(`/api/v1/spending/checks/${enc(id)}/fine`, { method: "POST" }),
  cancel: (id: string) => api<{ text: string }>(`/api/v1/spending/checks/${enc(id)}/cancel`, { method: "POST" }),
  answer: (id: string, text: string) => api<{ text: string }>("/api/v1/decisions/answer", json({ id, text })),
  later: (id: string, skip = false) => api<{ ok: boolean }>("/api/v1/decisions/later", json({ id, skip })),
  ask: (question: string) => api<LifeAnswer>("/api/v1/ask-your-life", json({ question })),
};
