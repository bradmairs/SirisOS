import { api, json, request } from "./client";

/** Plants and their watering: see apps/backend/app/plants/service.py. */
export type Thirst = "dry" | "low" | "medium" | "high";
export type Place = "inside" | "outside";
export type Season = "summer" | "autumn" | "winter" | "spring";

export interface PlantFields {
  name: string; species: string; place: Place; thirst: Thirst;
  /** Yours; null follows the recommendation. */
  every_days: number | null;
  /** Outside only: the rain reaches it. */
  rain: boolean;
  light: string; notes: string; last_watered: string | null;
}
/** SirisAI's reading of a photo of it. `every_days` is a watering cycle it suggests, until you take it or leave it. */
export interface CheckUp { on: string; looks: "healthy" | "watch" | "unwell"; seen: string; water: "less" | "same" | "more"; every_days: number | null; again_on: string | null;
  problems: { what: string; why: string; do: string; sure: string }[] }
export interface Plant extends PlantFields {
  /** Every photo kept, oldest first. */
  photos?: { id: string; on: string }[];
  check?: CheckUp | null;
  id: string; photo: string | null; snoozed_until: string | null; every: number; recommended: number; due_on: string; days: number;
  state: "due" | "rain" | "ok"; why: string;
}
export interface Plants {
  today: string; season: Season; plants: Plant[]; due: string[]; settings: { on: boolean; at: string };
  cycles: Record<Thirst, Record<Place, Record<Season, number>>>;
}
export interface Scan { name: string; species: string; sure: "high" | "medium" | "low"; others: string[]; thirst: Thirst | null; light: string; tip: string }

const P = "/api/v1/plants";
const form = (photo: Blob) => { const f = new FormData(); f.append("file", photo, "plant.jpg"); return { method: "POST", body: f }; };

export const plants = {
  get: () => api<Plants>(P),
  scan: (photo: Blob) => api<Scan>(`${P}/scan`, form(photo)),
  lookup: (name: string) => api<{ found: { thirst: Thirst; light: string } | null }>(`${P}/lookup?name=${encodeURIComponent(name)}`),
  add: (plant: PlantFields) => api<Plants & { added: string }>(P, json(plant)),
  change: (id: string, change: Partial<PlantFields> & { check?: "taken" | "left" }) => api<Plants>(`${P}/${id}`, { ...json(change), method: "PATCH" }),
  remove: (id: string) => api<Plants>(`${P}/${id}`, { method: "DELETE" }),
  photo: (id: string, photo: Blob) => api<Plants>(`${P}/${id}/photo`, form(photo)),
  removePhoto: (id: string, photo: string) => api<Plants>(`${P}/${id}/photos/${photo}`, { method: "DELETE" }),
  checkUp: (id: string, photo: Blob) => api<Plants>(`${P}/${id}/check-up`, form(photo)),
  checkDone: (id: string) => api<Plants>(`${P}/${id}/check-up`, { method: "DELETE" }),
  watered: (ids: string[]) => api<Plants>(`${P}/watered`, json({ ids })),
  damp: (ids: string[]) => api<Plants>(`${P}/damp`, json({ ids })),
  settings: (change: { on?: boolean; at?: string }) => api<Plants>(`${P}/settings`, { ...json(change), method: "PUT" }),
};

/** A photo never changes under its id, so each is fetched once. */
const photos = new Map<string, Promise<string>>();
export function photoUrl(photo: string): Promise<string> {
  let url = photos.get(photo);
  if (!url) {
    url = request(`${P}/photos/${photo}`).then((r) => r.blob()).then((b) => URL.createObjectURL(b));
    url.catch(() => photos.delete(photo));
    photos.set(photo, url);
  }
  return url;
}

export const days = (n: number) => (n === 1 ? "every day" : `every ${n} days`);
export function dueText(p: Pick<Plant, "days" | "state">): string {
  if (p.state === "rain") return "waiting for rain";
  if (p.days < 0) return p.days === -1 ? "due yesterday" : `due ${-p.days} days ago`;
  return p.days === 0 ? "water today" : p.days === 1 ? "tomorrow" : `in ${p.days} days`;
}
/** "Every 7 days in summer, 12 in winter." */
export function cycleText(cycle: Record<Season, number>, season: Season): string {
  const other: Season = season === "winter" ? "summer" : "winter";
  return `Water ${days(cycle[season])} in ${season}, ${cycle[other] === 1 ? "every day" : `every ${cycle[other]}`} in ${other}.`;
}
