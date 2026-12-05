import { api, json, request } from "./client";

/** SirisOS 12.18: read later, return windows, site visits, gift ideas, places you've been and breach watch. */

export interface LaterItem {
  id: string; url: string; title: string; source: string; topic: string; added: string;
  summary: string | null; no_summary?: string; read_at?: string; clears_in_days: number | null;
}
export interface ReturnWindow {
  id: string; shop: string; title: string; bought: string; by: string; days_left: number;
  from: "receipt" | "usual" | "yours"; state: "keeping" | "returned" | null; amount: number | null; open: boolean;
}
export interface VisitPhoto { id: string; at: string; lat: number | null; lon: number | null; caption: string }
export interface SiteVisit {
  id: string; project: string; started: string; where: string; lat: number | null; lon: number | null;
  notes: { id: string; at: string; text: string }[]; photos: VisitPhoto[]; memos: { id: string; at: string; text: string }[];
  draft?: { note: string; actions: string[] }; ended?: string; filed?: string | null; actions?: string[];
}
export interface SiteVisitState {
  active: SiteVisit | null; recent: SiteVisit[];
  suggest: { project: string; where: string; event: string } | null;
}
export interface GiftIdea { id: string; text: string; added: string; source: string; given: string | null }
export interface GiftPerson { name: string; birthday: string | null; ideas: GiftIdea[]; next_birthday: string | null; days: number | null }
export interface Place { id: string; name: string | null; kind: string | null; lat: number; lon: number; visits: number; last: string; first: string; named_by: string | null }
export interface Spend { name: string; count: number; spent: number; last: string; first: string }
export interface TripPin { name: string; lat: number; lon: number; start: string; end: string }
export interface Places { places: Place[]; spends: Spend[]; trips: TripPin[]; osm: boolean; tracking: boolean }
export interface LastTime { day: string; what: string; how: string; kind: "place" | "spend" | "trip" }
export interface Breach { name: string; domain: string; date: string; leaked: string[]; records: number | null; advice: string[]; seen: string }
export interface BreachStatus {
  emails: { email: string; from_settings: boolean; breaches: Breach[]; error: string | null; checked: boolean }[];
  checked: string | null; service: string; new?: number;
}

export const readLater = {
  list: () => api<{ items: LaterItem[]; unread: number }>("/api/v1/read-later"),
  save: (s: { url: string; title: string; source: string; topic: string }) => api<LaterItem>("/api/v1/read-later", json(s)),
  read: (id: string, read = true) => api<LaterItem>(`/api/v1/read-later/${id}/read`, json({ read })),
  remove: (id: string) => api<{ ok: boolean }>(`/api/v1/read-later/${id}`, { method: "DELETE" }),
};

export const returnsApi = {
  list: () => api<{ windows: ReturnWindow[]; unavailable?: string }>("/api/v1/returns"),
  change: (id: string, c: { by?: string; state?: "keeping" | "returned" | "" }) => api<Record<string, string>>(`/api/v1/returns/${id}`, json(c)),
};

export const siteVisit = {
  get: () => api<SiteVisitState>("/api/v1/site-visit"),
  start: (b: { project: string; lat?: number | null; lon?: number | null; where?: string }) => api<SiteVisit>("/api/v1/site-visit/start", json(b)),
  note: (text: string) => api<SiteVisit>("/api/v1/site-visit/note", json({ text })),
  photo: (file: Blob, info: { lat?: number | null; lon?: number | null; caption?: string }) => {
    const form = new FormData();
    form.append("photo", file, "photo.jpg");
    if (info.lat != null && info.lon != null) { form.append("lat", String(info.lat)); form.append("lon", String(info.lon)); }
    if (info.caption) form.append("caption", info.caption);
    return api<SiteVisit>("/api/v1/site-visit/photo", { method: "POST", body: form });
  },
  memo: (audio: Blob, name = "memo.webm") => {
    const form = new FormData();
    form.append("audio", audio, name);
    return api<SiteVisit>("/api/v1/site-visit/memo", { method: "POST", body: form });
  },
  finish: () => api<SiteVisit>("/api/v1/site-visit/finish", { method: "POST" }),
  save: (b: { note: string; actions: string[]; due?: string | null }) => api<{ text: string; tasks: number; filed: string | null }>("/api/v1/site-visit/save", json(b)),
  cancel: () => api<{ ok: boolean }>("/api/v1/site-visit", { method: "DELETE" }),
  forProject: (project: string) => api<{ visits: { id: string; started: string; where: string | null; photos: VisitPhoto[]; filed: string | null; actions: string[] }[] }>(
    `/api/v1/site-visits?project=${encodeURIComponent(project)}`),
  photoUrl: async (visit: string, photo: string) => URL.createObjectURL(await (await request(`/api/v1/site-visits/${visit}/photos/${photo}`)).blob()),
};

export const gifts = {
  list: () => api<{ people: GiftPerson[] }>("/api/v1/gifts"),
  idea: (person: string, idea: string) => api<{ people: GiftPerson[] }>("/api/v1/gifts/ideas", json({ person, idea })),
  birthday: (person: string, birthday: string | null) => api<{ people: GiftPerson[] }>("/api/v1/gifts/birthday", json({ person, birthday })),
  given: (person: string, id: string, given = true) => api<{ people: GiftPerson[] }>("/api/v1/gifts/given", json({ person, id, given })),
  remove: (person: string, id?: string) => api<{ people: GiftPerson[] }>("/api/v1/gifts/remove", json({ person, id: id ?? null })),
};

export const places = {
  get: () => api<Places>("/api/v1/places"),
  last: (q: string) => api<{ found: LastTime | null }>(`/api/v1/places/last?q=${encodeURIComponent(q)}`),
  rename: (id: string, name: string | null) => api<Place>(`/api/v1/places/${id}`, json({ name })),
  forget: (id: string) => api<{ ok: boolean }>(`/api/v1/places/${id}`, { method: "DELETE" }),
  osm: (osm: boolean) => api<{ osm: boolean }>("/api/v1/places/settings", json({ osm })),
};

export const breachWatch = {
  get: () => api<BreachStatus>("/api/v1/breach-watch"),
  add: (email: string) => api<BreachStatus>("/api/v1/breach-watch/emails", json({ email })),
  remove: (email: string) => api<BreachStatus>("/api/v1/breach-watch/emails/remove", json({ email })),
  check: () => api<BreachStatus>("/api/v1/breach-watch/check", { method: "POST" }),
};
