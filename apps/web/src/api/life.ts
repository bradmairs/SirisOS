import { api, json, request } from "./client";
import { nameFrom } from "./save";

/** Life Admin and reply speed from SirisAI 4.6 (SirisOS 7.3). */
export interface Due { date: string; what: string; amount: number | null }
export interface Doc {
  id: number; added_at: string; filename: string; title: string; kind: string; sender: string;
  summary: string; due: Due[]; note_title: string | null; text?: string; reminders?: number;
  /** The originals of a kept receipt: the email and its attachments (SirisAI 5.31). */
  files?: string[];
  /** Which file is the receipt itself: the invoice PDF, a photo, or the email (SirisAI 5.41). */
  receipt_file?: string | null;
  /** What a receipt came to, from its summary or read in the receipt itself, or why there's none (SirisAI 4.137.6). */
  total?: number | null; total_from?: "summary" | "receipt" | null; no_total?: "returned" | "not_found" | null;
}
/** 12.53: what adding a receipt did: the receipt kept, the things added, how many were in Things already. */
export interface AddedReceipt extends Doc {
  things: { id: number; name: string; shop?: string | null; bought?: string | null; warranty_until?: string | null; return_until?: string | null }[];
  already: number;
  /** 12.54 (SirisAI 4.55): the ones already there with no receipt, given this one. */
  linked?: { id: number; name: string }[];
  problem?: string;
}
export interface Bill {
  id: number; kind: "renewal" | "trial_ending" | "price_rise" | "bill_due"; service: string; subject: string;
  amount: number | null; old_amount: number | null; currency: string; due_date: string | null; status: string; label: string;
}
export interface Trip {
  title: string; destination: string; start: string; end: string; nights: number; key: string;
  weather: { date: string; high_c: number | null; low_c: number | null; rain_chance_percent: number | null }[];
  packing: string[]; house: string[]; away_mode: boolean;
}
export interface Stage { p50_ms: number | null; p95_ms: number | null; count: number }
export interface Job { name: string; runs?: number; last_start?: string; last_seconds?: number; last_error?: string | null; running?: boolean; slow?: boolean }
export interface Speed {
  timings: { stages: Record<string, Stage>; recent: { at: string; path: string; stages: Record<string, number> }[] };
  jobs: Job[];
}

export interface FromEmail {
  looked_at?: number; read?: number; kept?: number; added?: number; linked?: number; more?: number; problem?: string; skipped?: string;
  things?: { id: number; name: string; shop: string | null; bought: string | null }[];
}
export interface EmailStatus { connected: boolean; address: string | null; can_send: boolean; drafts_replies: boolean; label?: string | null; last: (FromEmail & { at: string }) | null }

/** 12.97.0: receipts the iPhone app found in Apple Photos, and where each went. */
export interface PhotoReceipt {
  id: string; state: "waiting" | "filed" | "unsure" | "deleted" | "kept"; taken: string; filed?: string | null; shop?: string | null; title?: string | null;
  bought?: string | null; total?: number | null; things?: string[] | null; why?: string | null; held?: string | null; doc_id?: number | null; problem?: string | null;
  where?: string | null;
}
export interface PhotoReceipts { on: boolean; waiting: number; phone: { at?: string; album?: boolean }; items: PhotoReceipt[] }
export const photoReceipts = () => api<PhotoReceipts>("/api/v1/photo-receipts");

const L = "/api/v1/life";

export const life = {
  documents: (q = "") => api<Doc[]>(`${L}/documents?not_kind=receipt${q ? `&q=${encodeURIComponent(q)}` : ""}`),
  receipts: (q = "") => api<Doc[]>(`${L}/documents?kind=receipt&limit=300${q ? `&q=${encodeURIComponent(q)}` : ""}`),
  /** An original: it needs the sign-in, so it comes as a blob rather than through a plain link. */
  /** 11.8.0: one receipt to save, named by date and who it's from. */
  downloadReceipt: async (id: number) => {
    const r = await request(`${L}/documents/${id}/download`);
    return { blob: await r.blob(), name: nameFrom(r.headers.get("content-disposition"), `receipt-${id}`) };
  },
  /** 11.8.0: receipts as a zip with receipts.csv: a search, a date range or chosen ones. */
  downloadReceipts: async (opts: { q?: string; ids?: number[]; start?: string; end?: string } = {}) => {
    const p = new URLSearchParams();
    if (opts.q) p.set("q", opts.q);
    if (opts.ids?.length) p.set("ids", opts.ids.join(","));
    if (opts.start) p.set("start", opts.start);
    if (opts.end) p.set("end", opts.end);
    const r = await request(`${L}/receipts/download${p.toString() ? `?${p}` : ""}`);
    return { blob: await r.blob(), name: nameFrom(r.headers.get("content-disposition"), "Receipts.zip"), count: Number(r.headers.get("x-receipts") ?? 0) };
  },
  documentFile: async (id: number, name: string) => (await request(`${L}/documents/${id}/files/${encodeURIComponent(name)}`)).blob(),
  addDocument: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return api<Doc>(`${L}/documents`, { method: "POST", body: form });
  },
  /** 12.53: a receipt added by hand; SirisAI keeps it and adds what was bought to Things. */
  addReceipt: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return api<AddedReceipt>(`${L}/receipts`, { method: "POST", body: form });
  },
  document: (id: number) => api<Doc>(`${L}/documents/${id}`),
  deleteDocument: (id: number) => api<{ deleted: number }>(`${L}/documents/${id}`, { method: "DELETE" }),
  bills: (all = false) => api<Bill[]>(`${L}/bills${all ? "?all=true" : ""}`),
  scanBills: () => api<{ looked_at?: number; added?: number; skipped?: string }>(`${L}/bills/scan`, { method: "POST" }),
  /** 12.60 (SirisAI 4.61): deleted, and not found in email again. */
  deleteBill: (id: number) => api<{ deleted: number }>(`${L}/bills/${id}`, { method: "DELETE" }),
  /** 12.60: a trip from the calendar out of Life Admin; the calendar event stays. */
  hideTrip: (key: string) => api<{ hidden: string }>(`${L}/travel/hide`, json({ key })),
  setBill: (id: number, status: "done" | "ignored" | "open") => api<Bill>(`${L}/bills/${id}/status`, json({ status })),
  email: () => api<EmailStatus>(`${L}/email`),
  thingsFromEmail: (days: number) => api<FromEmail>(`${L}/things/from-email?days=${days}`, { method: "POST" }),
  travel: () => api<Trip[]>(`${L}/travel`),
  away: (on: boolean) => api<{ away_mode: string }>(`${L}/travel/away?on=${on}`, { method: "POST" }),
  speed: () => api<Speed>(`${L}/speed`),
};

/** Things you own and people (7.7, SirisAI 5.0). */
export interface Thing {
  id: number; name: string; brand: string; model: string; room: string; bought: string | null; price: number | null; shop: string;
  warranty_until: string | null; manual: string; notes: string; document_id: number | null;
  /** 12.54 (SirisAI 4.55): the receipt it came with, in short. */
  receipt?: { title: string; sender: string; summary: string } | null; warranty_days_left?: number; under_warranty?: boolean;
  /** SirisAI 5.94: the last day it can go back (from the receipt, or set by hand). */
  return_until?: string | null; return_days_left?: number;
  /** SirisAI 4.137.7: it's fuel, which belongs with your receipts, not here. */
  fuel?: boolean;
}
export interface Person {
  id: number; name: string; relation: string; birthday: string | null; anniversary: string | null; notes: string; last_contact: string | null;
  keep_in_touch_days: number | null; next_birthday?: string; days_to_birthday?: number; next_anniversary?: string; days_to_anniversary?: number; turning?: number | null;
}

export const things = {
  list: (q = "") => api<Thing[]>(`${L}/things${q ? `?q=${encodeURIComponent(q)}` : ""}`),
  add: (t: Partial<Thing> & { warranty_months?: number }) => api<Thing>(`${L}/things`, json(t)),
  update: (id: number, t: Partial<Thing>) => api<Thing>(`${L}/things/${id}`, { method: "PUT", body: JSON.stringify(t) }),
  /** 12.54: a photo or PDF kept as this thing's receipt. */
  attachReceipt: (id: number, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return api<Thing>(`${L}/things/${id}/receipt`, { method: "POST", body: form });
  },
  remove: (id: number) => api<{ deleted: number }>(`${L}/things/${id}`, { method: "DELETE" }),
};

export const people = {
  list: () => api<Person[]>(`${L}/people`),
  add: (p: Partial<Person>) => api<Person>(`${L}/people`, json(p)),
  update: (id: number, p: Partial<Person>) => api<Person>(`${L}/people/${id}`, { method: "PUT", body: JSON.stringify(p) }),
  remove: (id: number) => api<{ deleted: number }>(`${L}/people/${id}`, { method: "DELETE" }),
  gifts: (id: number) => api<{ ideas: string[]; last_seen: { text: string; days_ago?: number } }>(`${L}/people/${id}/gifts`),
};
