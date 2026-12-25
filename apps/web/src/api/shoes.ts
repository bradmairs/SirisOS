import { api, json } from "./client";

/** Shoes and boots: see apps/backend/app/fitness/shoes.py. */
export type WornFor = "run" | "walk" | "hike";
export interface Shoe {
  id: string; name: string; worn_for: WornFor[]; start_km: number; limit_km: number; since: string; retired_on: string | null;
  km: number; share: number; left_km: number; workouts: number; last_on: string | null; state: "ok" | "nearly" | "worn";
}
export interface ShoeWorkout { key: string; date: string; name: string; kind: WornFor; km: number; shoe: string | null }
export interface Shoes { shoes: Shoe[]; recent: ShoeWorkout[]; worn_km: Record<WornFor, number> }
export interface ShoeFields { name: string; worn_for: WornFor[]; since: string; start_km: number; limit_km: number }

const S = "/api/v1/shoes";
export const shoes = {
  get: () => api<Shoes>(S),
  add: (pair: ShoeFields) => api<Shoes>(S, json(pair)),
  change: (id: string, change: Partial<ShoeFields> & { retired?: boolean }) => api<Shoes>(`${S}/${id}`, { ...json(change), method: "PATCH" }),
  remove: (id: string) => api<Shoes>(`${S}/${id}`, { method: "DELETE" }),
  wore: (key: string, shoe: string | null) => api<Shoes>(`${S}/worn`, { ...json({ key, shoe }), method: "PUT" }),
};
