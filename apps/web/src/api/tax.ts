import { api, json, request } from "./client";
import { nameFrom } from "./save";

/** Tax-claimable receipts (11.18), by Australian financial year (named by the year it ends: 2027 is 2026-27). */
export interface TaxClaim {
  id: string; date: string; vendor: string; description: string; category: string; amount: number; work_pct: number;
  reimbursed: boolean; has_receipt: boolean; set_item?: boolean; doc_id?: number | null; note?: string; source: "email" | "manual";
  claimable: number; treatment: "deduct" | "depreciate" | "check" | "none"; treatment_note: string; work: boolean; held?: boolean;
}
export interface TaxToSort { doc_id: number; date: string; vendor: string; description: string; amount: number | null; category: string;
  /** 12.102.4 (SirisAI 4.137.6): why there's no amount: it's about a return, or the receipt doesn't state a total. */
  no_amount?: "returned" | "not_found" | null;
  /** 12.103.0: the cost of running the car it is, if it is one, and one like it already in the car log. */
  car_kind?: CarKind; like?: TwiceEntry }
/** 12.103.0: two entries that look like one purchase. Only `counted` counts until you say which it is. */
export interface TwiceEntry { id: string; where: "car" | "claims"; date: string; vendor: string | null; description: string | null; amount: number; doc_id: number | null }
export interface TwicePair { counted: TwiceEntry; held: TwiceEntry; same_receipt: boolean }
export interface TaxYear {
  fy: number; label: string; start: string; end: string; claims: TaxClaim[];
  by_category: { category: string; label: string; count: number; claimable: number; depreciate: number }[];
  wfh: { hours: number; rate: number; claimable: number }; car: { km: number; rate: number; cap: number; claimable: number; counted?: boolean; other?: boolean };
  /** 12.33.0: the car by the logbook method, from Tax → Car. */
  car_logbook?: { work_pct: number; spent: number; deduction: number; work_km: number; total_km: number; tax_rate?: number; tax_back?: number; counted?: boolean };
  twice?: TwicePair[];
  work_total: number; total: number; missing_receipts: string[]; checks: { level: "ok" | "info" | "warn"; text: string }[];
  to_sort: TaxToSort[]; years: number[]; categories: { id: string; label: string; hint: string }[]; email_problem: string | null;
}
export type TaxClaimInput = Partial<Omit<TaxClaim, "id" | "claimable" | "treatment" | "treatment_note" | "work" | "source" | "held">> & { car?: CarKind | false };

/** The car at tax time, logbook method (12.33.0). */
export interface CarTrip { id: string; date: string; start_km: number | null; end_km: number | null; km: number; source?: string; destination?: string; purpose?: string; note?: string }
export interface CarReading { id: string; date: string; km: number; note?: string }
export type CarKind = "fuel" | "service" | "parts" | "registration" | "insurance" | "roadside" | "loan" | "other" | "parking";
export interface CarExpense {
  id: string; date: string; vendor: string; description: string; kind: CarKind; amount: number | null; doc_id?: number | null;
  has_receipt: boolean; source: "email" | "auto" | "manual" | "upload" | "photo"; note?: string; check?: boolean; read_by?: string;
  /** 12.103.0: no receipt is linked, but this kept one looks like it. */
  receipt_like?: number;
  /** 12.106.0: a fuel receipt's litres and odometer, once added. */
  fill?: { litres: number | null; km: number | null; full: boolean };
}
export interface CarYearSummary { fy: number; label: string; total_km: number; work_km: number; private_km: number; work_pct: number; trips: number; spent: number; deduction: number; tax_back?: number }
export interface CarYear extends CarYearSummary {
  opening_km: number | null; opening_from: "set" | "last year" | "first reading" | null; opening_set: number | null; latest_km: number | null;
  work_days: number; first_trip: string | null; last_trip: string | null;
  by_kind: { kind: CarKind; label: string; count: number; spent: number; deduction: number }[];
  /** NEXT_VERSION: parking and tolls, kept apart: not in `spent` or the deduction. */
  parking?: { count: number; spent: number; to_come: number };
  expenses: CarExpense[]; trip_list: CarTrip[]; readings: CarReading[]; no_amount: string[];
  checks: { level: "ok" | "info" | "warn"; text: string }[]; years: number[]; history: CarYearSummary[];
  defaults: { destination: string; purpose: string }; kinds: { id: CarKind; label: string; hint: string }[];
  /** 12.34.0: regular costs this year, what's still to come by 30 June, and receipts read from an upload to check. */
  regular: CarRegularYear[]; all_regular: CarRegular[]; regular_to_come: number; year_estimate: number; deduction_by_june: number;
  /** 12.34.1: the marginal rate (%, Medicare levy included), and what the deduction is worth at it. */
  tax_rate: number; tax_back: number; tax_back_by_june: number;
  to_check: string[]; every: { id: CarEvery; label: string }[];
  email_problem: string | null; from_email_now: number; twice?: TwicePair[];
}
/**
 * 12.34.2: the car logbook with every field there, whatever SirisOS sent it. A copy saved on the device by an older
 * SirisOS (the iPhone app keeps one) lacks the newer fields, and the screen failed on them.
 */
export function carYearOf(raw: Partial<CarYear> & Pick<CarYear, "fy">): CarYear {
  const n = (v: number | null | undefined, d = 0) => (typeof v === "number" ? v : d);
  const deduction = n(raw.deduction);
  const rate = n(raw.tax_rate, 32);
  const byJune = n(raw.deduction_by_june, deduction);
  return {
    label: `${raw.fy - 1}-${String(raw.fy).slice(-2)}`, total_km: 0, work_km: 0, private_km: 0, work_pct: 0, trips: 0, spent: 0,
    opening_km: null, opening_from: null, opening_set: null, latest_km: null, work_days: 0, first_trip: null, last_trip: null,
    defaults: { destination: "", purpose: "" }, email_problem: null, from_email_now: 0, regular_to_come: 0,
    ...raw,
    deduction, deduction_by_june: byJune, year_estimate: n(raw.year_estimate, n(raw.spent)),
    tax_rate: rate, tax_back: n(raw.tax_back, Math.round(deduction * rate) / 100),
    tax_back_by_june: n(raw.tax_back_by_june, Math.round(byJune * rate) / 100),
    by_kind: raw.by_kind ?? [], expenses: raw.expenses ?? [], trip_list: raw.trip_list ?? [], readings: raw.readings ?? [],
    no_amount: raw.no_amount ?? [], checks: raw.checks ?? [], years: raw.years?.length ? raw.years : [raw.fy], history: raw.history ?? [],
    kinds: raw.kinds ?? [], regular: raw.regular ?? [], all_regular: raw.all_regular ?? [], to_check: raw.to_check ?? [], every: raw.every ?? [],
  };
}

export type CarEvery = "week" | "fortnight" | "month" | "quarter" | "half" | "year";
export interface CarRegular { id: string; name: string; kind: CarKind; amount: number; every: CarEvery; start: string; end?: string | null; note?: string }
export interface CarRegularYear extends CarRegular { times: number; so_far: number; to_come: number; year_total: number }
export type CarRegularInput = Partial<Omit<CarRegular, "id">>;
export interface CarRead { date: string | null; vendor: string; description: string; total: number | null; kind: CarKind; litres: number | null; odometer: number | null; read_by: "model" | "rules"; missing: string[] }
export type CarTripInput = Partial<Pick<CarTrip, "date" | "start_km" | "end_km" | "destination" | "purpose" | "note">> & { km?: number | null };
export interface CarImport { added: number; skipped: number; problems: string[]; too_many: boolean }
export type CarExpenseInput = Partial<Pick<CarExpense, "date" | "vendor" | "description" | "kind" | "amount" | "doc_id" | "has_receipt" | "note" | "check">>;

const T = "/api/v1/tax";
const C = `${T}/car`;
/** 12.41.0: a work trip a reading at a time, asked for on Home and by notification on the days you drive to work. */
export interface TripDay { day: number; name: string; start: string; end: string }
export interface TripAsk { kind: "start" | "end"; date: string; time: string | null; start_km?: number; last_km?: number | null; destination?: string }
export interface TripOpen { date: string; start_km: number; destination: string; purpose: string }
export interface OdometerState { ask: TripAsk | null; open: TripOpen | null; days: TripDay[]; today: string; trip?: CarTrip }

export const carTax = {
  odometer: () => api<OdometerState>(`${C}/odometer`),
  startTrip: (km: number) => api<OdometerState>(`${C}/odometer/start`, json({ km })),
  endTrip: (km: number) => api<OdometerState>(`${C}/odometer/end`, json({ km })),
  changeStart: (t: { km?: number; date?: string }) => api<OdometerState>(`${C}/odometer/start`, { ...json(t), method: "PUT" }),
  cancelTrip: () => api<OdometerState>(`${C}/odometer/start`, { method: "DELETE" }),
  notDriving: () => api<OdometerState>(`${C}/odometer/not-driving`, json({})),
  setTripDays: (days: { day: number; start: string; end: string }[]) => api<OdometerState>(`${C}/odometer/days`, { ...json({ days }), method: "PUT" }),
  year: (fy?: number) => api<CarYear>(`${C}${fy ? `?fy=${fy}` : ""}`),
  addTrip: (t: CarTripInput) => api<CarTrip>(`${C}/trips`, json(t)),
  changeTrip: (id: string, t: CarTripInput) => api<CarTrip>(`${C}/trips/${id}`, { ...json(t), method: "PUT" }),
  importTrips: (csv: string) => api<CarImport>(`${C}/trips/import`, json({ csv })),
  removeTrip: (id: string) => api<{ ok: boolean }>(`${C}/trips/${id}`, { method: "DELETE" }),
  addReading: (r: { date: string; km: number; note?: string }) => api<CarReading>(`${C}/readings`, json(r)),
  changeReading: (id: string, r: { date?: string; km?: number; note?: string }) => api<CarReading>(`${C}/readings/${id}`, { ...json(r), method: "PUT" }),
  removeReading: (id: string) => api<{ ok: boolean }>(`${C}/readings/${id}`, { method: "DELETE" }),
  setRate: (rate: number) => api<{ ok: boolean }>(`${C}/rate`, { ...json({ rate }), method: "PUT" }),
  setOpening: (fy: number, km: number | null) => api<{ ok: boolean }>(`${C}/opening/${fy}`, { ...json({ km }), method: "PUT" }),
  fromEmail: () => api<{ added: number }>(`${C}/from-email`, json({})),
  addExpense: (e: CarExpenseInput) => api<CarExpense>(`${C}/expenses`, json(e)),
  changeExpense: (id: string, e: CarExpenseInput) => api<CarExpense>(`${C}/expenses/${id}`, { ...json(e), method: "PUT" }),
  /** A photo or PDF of a receipt: SirisAI reads it and the expense is added, filled in, to check. */
  readReceipt: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return api<{ expense: CarExpense; read: CarRead; same_as: CarExpense | null }>(`${C}/expenses/read`, { method: "POST", body: form });
  },
  addRegular: (r: CarRegularInput) => api<CarRegular>(`${C}/regular`, json(r)),
  changeRegular: (id: string, r: CarRegularInput) => api<CarRegular>(`${C}/regular/${id}`, { ...json(r), method: "PUT" }),
  removeRegular: (id: string) => api<{ ok: boolean }>(`${C}/regular/${id}`, { method: "DELETE" }),
  removeExpense: (id: string, notCar = false) => api<{ ok: boolean }>(`${C}/expenses/${id}${notCar ? "?not_car=true" : ""}`, { method: "DELETE" }),
  export: async (fy: number) => {
    const r = await request(`${C}/export?fy=${fy}`);
    return { blob: await r.blob(), name: nameFrom(r.headers.get("content-disposition"), `Car logbook ${fy}.csv`) };
  },
};
export const tax = {
  year: (fy?: number) => api<TaxYear>(`${T}${fy ? `?fy=${fy}` : ""}`),
  add: (c: TaxClaimInput) => api<TaxClaim & { in?: "car" }>(`${T}/claims`, json(c)),
  toCar: (id: string) => api<CarExpense>(`${T}/claims/${id}/to-car`, json({})),
  settle: (keep: string, other: string, same: boolean) => api<{ ok: boolean }>(`${T}/twice`, json({ keep, other, same })),
  change: (id: string, c: TaxClaimInput) => api<TaxClaim>(`${T}/claims/${id}`, { ...json(c), method: "PUT" }),
  remove: (id: string) => api<{ ok: boolean }>(`${T}/claims/${id}`, { method: "DELETE" }),
  notTax: (docId: number, on = true) => api<{ ok: boolean }>(`${T}/not-tax/${docId}${on ? "" : "?on=false"}`, { method: "POST" }),
  setYear: (fy: number, body: { wfh_hours?: number; car_km?: number; car_other?: boolean }) => api<Record<string, number>>(`${T}/years/${fy}`, { ...json(body), method: "PUT" }),
  export: async (fy: number) => {
    const r = await request(`${T}/export?fy=${fy}`);
    return { blob: await r.blob(), name: nameFrom(r.headers.get("content-disposition"), `Tax claims ${fy}.csv`) };
  },
};
