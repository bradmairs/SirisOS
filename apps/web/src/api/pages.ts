import { api, json, request } from "./client";
import { nameFrom } from "./save";

/** The pages added in 12.66: the year in review, home running costs, the car, and the report for the GP. */

export type CostKind = "power" | "gas" | "water" | "internet";
export type ByKind = Record<CostKind, number>;
export interface CostMonth { month: string; future: boolean; kinds: ByKind; total: number; last: ByKind; last_total: number; kwh: number | null; last_kwh: number | null }
export interface CostLine { kind: CostKind; label: string; total: number; last_so_far: number; last_total: number; change: number | null }
export interface CostBill { id: string; date: string; amount: number; name: string; kind: CostKind; from: "bank" | "hand" | "email"; start?: string | null; end?: string | null; company: string; sure: boolean; note?: string }
export interface CostAsk { company: string; name: string; guess: CostKind; count: number; total: number; latest: string }
export interface Costs {
  /** 12.98.2: false when the kWh is only some devices'. */
  kwh_whole?: boolean;
  year: number; today: string; so_far: boolean; months: CostMonth[]; kinds: CostLine[]; total: number; last_so_far: number; last_total: number; change: number | null;
  bills: CostBill[]; ask: CostAsk[]; years: number[]; companies: { company: string; kind: CostKind | "none" }[];
}
export interface BillInput { kind: CostKind; amount: number; date: string; name?: string; start?: string | null; end?: string | null }

export const costs = {
  year: (y?: number) => api<Costs>(`/api/v1/costs${y ? `?year=${y}` : ""}`),
  add: (b: BillInput) => api<CostBill>("/api/v1/costs/bills", json(b)),
  change: (id: string, b: BillInput) => api<CostBill>(`/api/v1/costs/bills/${id}`, { ...json(b), method: "PUT" }),
  remove: (id: string) => api(`/api/v1/costs/bills/${id}`, { method: "DELETE" }),
  company: (company: string, kind: CostKind | "none" | null) => api("/api/v1/costs/company", { ...json({ company, kind }), method: "PUT" }),
};

export type DueState = "fine" | "soon" | "overdue" | "unknown";
export interface CarDue { kind: "service" | "rotate" | "tyres"; label: string; last: string | null; last_km: number | null; on: string | null; at_km: number | null; km_left: number | null; days_left: number | null; state: DueState }
export interface CarFill { id: string; date: string; amount: number | null; where: string; litres: number | null; km: number | null; full: boolean; per_100: number | null; price: number | null;
  /** 12.102.5: its kept receipt, when it has one. */
  doc_id?: number;
  /** NEXT_VERSION: a receipt in the logbook that looks like it, not counted until it's put with it. */
  maybe?: { id: string; date: string; vendor: string; doc_id: number } }
/** A fill-up as it's typed: whatever's known. Null takes the litres, km or receipt off. */
export interface CarFillInput { date: string; litres: number | null; amount: number | null; km: number | null; full: boolean; where: string; doc_id?: number | null }
export interface CarSpan { total: number; km: number; cents_km: number | null; by_kind: { kind: string; label: string; amount: number }[] }
export type CarWorkKind = "service" | "tyres" | "rotate" | "brakes" | "battery" | "repair" | "other";
export interface CarWork { id: string; date: string; km: number | null; kind: CarWorkKind; label: string; what: string; where: string; amount: number | null; doc_id?: number }
export interface CarSettings { name: string; service_km: number; service_months: number; rotate_km: number; tyre_km: number }
export interface CarPage {
  today: string; settings: CarSettings; odometer: { km: number; date: string } | null; km_a_year: number | null; due: CarDue[];
  rego: { id: string; name: string; expires: string; days_left: number; state: DueState } | null;
  fuel: { fills: CarFill[]; per_100: number | null; recent_per_100: number | null; tanks: number; price: number | null };
  costs: { last_12: CarSpan; years: (CarSpan & { year: number })[] }; work: CarWork[]; kinds: { id: CarWorkKind; label: string }[];
}
export const car = {
  get: () => api<CarPage>("/api/v1/car"),
  fill: (f: CarFillInput) => api("/api/v1/car/fills", json(f)),
  changeFill: (id: string, f: Partial<CarFillInput>) => api(`/api/v1/car/fills/${id}`, { ...json(f), method: "PUT" }),
  removeFill: (id: string) => api(`/api/v1/car/fills/${id}`, { method: "DELETE" }),
  work: (w: { date: string; kind: CarWorkKind; km?: number | null; what?: string; amount?: number | null; where?: string }) => api("/api/v1/car/work", json(w)),
  removeWork: (id: string) => api(`/api/v1/car/work/${id}`, { method: "DELETE" }),
  settings: (s: Partial<CarSettings>) => api<CarSettings>("/api/v1/car/settings", { ...json(s), method: "PUT" }),
};

export interface YearReview {
  year: number; today: string; so_far: boolean; years: number[]; saved_at: string | null; saved_as: string | null;
  health: { rows: { key: string; label: string; unit: string; places: number; more_is_better: boolean; value: number; before: number | null }[]; weight: { start: number; end: number } | null; runs_km: number; sleep_months: (number | null)[] } | null;
  training: { sessions: number; hours: number; sets: number; volume: number; previous: { sessions: number; volume: number }; months: { month: string; sessions: number; volume: number; records: number }[]; best: { exercise: string; name: string; e1rm: number; date: string }[] } | null;
  money: { spent: number; spent_before: number | null; income: number; months: number[]; top: { name: string; amount: number }[]; net_worth: number | null; net_worth_change: number | null; currency: string } | null;
  walks: { walks: number; hikes: number; km: number; ascent_m: number; before_km: number; longest: { id: string; name: string; km: number | null; date: string }; new_places: string[]; months: number[] } | null;
  goals: { title: string; percent: number | null; state: string }[] | null;
  work: { timesheet_hours: number; cpd_hours: number; tasks_done: number } | null;
  habits: { name: string; kept: number; of: number }[] | null;
  trips: { name: string; start: string; end: string }[] | null;
  home: { running: number | null; running_before: number | null; kinds: CostLine[]; car: number | null; car_km: number | null } | null;
}
export const yearReview = {
  get: (y?: number) => api<YearReview>(`/api/v1/year-review${y ? `?year=${y}` : ""}`),
  save: (y: number) => api<{ saved_as: string; saved_at: string }>(`/api/v1/year-review/${y}/save`, { method: "POST" }),
};

export interface GpNote { id: number; day: string; kind: "symptom" | "medication" | "supplement" | "feeling"; text: string; ticked: boolean }
export interface GpPreview { start: string; end: string; days: number; rows: { key: string; label: string; unit: string; places: number; average: number; low: number; high: number; days: number; before: number | null }[]; workouts: number; notes: GpNote[]; notes_from: string }
export const gpReport = {
  preview: (start: string, end: string) => api<GpPreview>(`/api/v1/health/gp-report?${new URLSearchParams({ start, end })}`),
  pdf: async (body: { start: string; end: string; notes: number[]; about: string; name: string }) => {
    const r = await request("/api/v1/health/gp-report", json(body));
    return { blob: await r.blob(), name: nameFrom(r.headers.get("content-disposition"), "Health summary.pdf") };
  },
};
