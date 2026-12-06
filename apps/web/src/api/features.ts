import { api, json } from "./client";

/** 12.19: sections and cards not used in three months. */
export interface UnusedFeature {
  id: string; kind: "section" | "sub"; label: string; section: string | null; page: string;
  last_used: string | null; first_seen: string; idle_days: number; decision: string | null; removed_on?: string | null;
}
export interface FeatureUse { due: UnusedFeature[]; removed: UnusedFeature[]; removed_ids: string[]; counting_since: string | null; unused_days: number }
export type FeatureChoice = "keep" | "remove" | "later" | "restore";

export const features = {
  get: () => api<FeatureUse>("/api/v1/features"),
  seen: (present: { id: string; kind: "section" | "sub"; label: string; section?: string }[], used: string[]) =>
    api<{ ok: boolean }>("/api/v1/features/seen", json({ present, used })),
  decide: (id: string, choice: FeatureChoice) => api<FeatureUse & { text: string }>("/api/v1/features/decide", json({ id, choice })),
};
