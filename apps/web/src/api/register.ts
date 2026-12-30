import { api, json, request } from "./client";

/** The work register: see apps/backend/app/register/service.py. */
export interface Field { key: string; label: string; type: "text" | "long" | "date" }
export interface Kind { id: string; label: string; one: string; main: string; note: boolean; fields: Field[] }
export interface Picture { id: string; shown: boolean; sheet: string; row: number | null; near: string | null }
export type Fields = Record<string, string>;
export interface Entry { id: string; kind: string; number: string | null; fields: Fields; from: string; added_at: string; pictures: Picture[]; odd_date: string | null;
  /** SirisAI found it, and it still needs details from you. */ waiting?: boolean; /** The note it was found in. */ note?: string | null }
export interface LooseRow { id: string; sheet: string; row: number; text: string }
export interface Register { kinds: Kind[]; entries: Entry[]; tray: { pictures: Picture[]; rows: LooseRow[] } }
export interface SheetReport { title: string; kind: string | null; label?: string; new: number; changed: number; kept_yours: number; same: number; deleted: number; empty: number; headings: string[]; pictures: number }
export interface Report { sheets: SheetReport[]; pictures: number; rows: number; warnings: string[] }
/** An entry SirisAI found that needs more from you. `id` is the entry's. */
export interface Draft { id: string; kind: string; fields: Fields; missing: string[]; quote: string; where: string; on: string | null; note: string | null }
export interface Drafts { drafts: Draft[]; ask: boolean }
export interface NoteHit { title: string; snippet: string; work: boolean }

const R = "/api/v1/register";
const form = (file: File) => { const f = new FormData(); f.append("file", file); return { method: "POST", body: f }; };

export const register = {
  get: () => api<Register>(R),
  look: (file: File) => api<{ report: Report }>(`${R}/import?look=true`, form(file)),
  bringIn: (file: File) => api<{ report: Report; page: Register }>(`${R}/import`, form(file)),
  add: (kind: string, fields: Fields) => api<{ entry?: string; note?: string; page: Register }>(`${R}/entries`, json({ kind, fields })),
  change: (id: string, change: { fields?: Fields; date_ok?: boolean; done?: boolean }) => api<Register>(`${R}/entries/${id}`, { ...json(change), method: "PATCH" }),
  remove: (id: string) => api<Register>(`${R}/entries/${id}`, { method: "DELETE" }),
  addPicture: (id: string, file: File) => api<Register>(`${R}/entries/${id}/pictures`, form(file)),
  place: (picture: string, entry: string | null) => api<Register>(`${R}/pictures/${picture}`, { ...json({ entry }), method: "PUT" }),
  removePicture: (picture: string) => api<Register>(`${R}/pictures/${picture}`, { method: "DELETE" }),
  row: (id: string, kind: string | null) => api<Register>(`${R}/rows/${id}`, json({ kind })),
  notes: (q: string) => api<{ notes: NoteHit[]; reached: boolean }>(`${R}/notes?q=${encodeURIComponent(q)}`),
  drafts: () => api<Drafts>(`${R}/drafts`),
};

/** A picture never changes under its id, so each is fetched once. */
const pictures = new Map<string, Promise<string>>();
export function pictureUrl(id: string): Promise<string> {
  let url = pictures.get(id);
  if (!url) {
    url = request(`${R}/pictures/${id}`).then((r) => r.blob()).then((b) => URL.createObjectURL(b));
    url.catch(() => pictures.delete(id));
    pictures.set(id, url);
  }
  return url;
}

const ISO = /^\d{4}-\d{2}-\d{2}$/;
export function dayText(value: string | null | undefined): string {
  if (!value || !ISO.test(value)) return value ?? "";
  const d = new Date(`${value}T12:00:00`);
  return Number.isNaN(d.getTime()) ? value : d.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}
/** What an entry says, in one line: its main field, or whatever it has. */
export function saying(e: Pick<Entry, "fields">, kind: Kind | undefined): string {
  return (kind && e.fields[kind.main]) || e.fields.specific_topic || e.fields.topic || Object.entries(e.fields).find(([k, v]) => k !== "date" && v)?.[1] || "Nothing written";
}
const about = (e: Entry) => [e.fields.project ?? e.fields.topic, e.fields.project ? e.fields.topic : e.fields.area].filter(Boolean).join(" · ");
export const context = (e: Entry) => [dayText(e.fields.date), about(e)].filter(Boolean).join(" · ");
const year = (e: Entry) => (/^\d{4}/.exec(e.fields.date ?? "") ?? [""])[0];

export interface Filter { q: string; kind: string; group: string; year: string; check: boolean; waiting: boolean }
/** Every word has to be somewhere in the entry, dates as they're read out ("March") included. Newest first. */
export function find(reg: Register, f: Filter): Entry[] {
  const words = f.q.toLowerCase().split(/\s+/).filter(Boolean);
  const names = new Map(reg.kinds.map((k) => [k.id, k.one.toLowerCase()]));
  return reg.entries.filter((e) => {
    if (f.kind && e.kind !== f.kind) return false;
    if (f.group && e.fields.project !== f.group && e.fields.area !== f.group) return false;
    if (f.year && year(e) !== f.year) return false;
    if (f.check && !e.odd_date) return false;
    if (f.waiting && !e.waiting) return false;
    if (!words.length) return true;
    const all = `${names.get(e.kind)} ${Object.values(e.fields).join(" ")} ${dayText(e.fields.date)}`.toLowerCase();
    return words.every((w) => all.includes(w));
  }).sort((a, b) => (b.fields.date ?? "").localeCompare(a.fields.date ?? "") || b.added_at.localeCompare(a.added_at));
}
export const groups = (reg: Register, key: "project" | "area") => [...new Set(reg.entries.map((e) => e.fields[key]).filter(Boolean))].sort((a, b) => a.localeCompare(b));
export const years = (reg: Register) => [...new Set(reg.entries.map(year).filter(Boolean))].sort().reverse();
