import { api, json } from "./client";

/** 12.19: sections and cards not used in three months. */
export type FeatureKind = "section" | "sub" | "tab" | "page" | "tool";
export interface UnusedFeature {
  id: string; kind: FeatureKind; label: string; section: string | null; page: string;
  last_used: string | null; first_seen: string; idle_days: number; decision: string | null; removed_on?: string | null;
  /** 12.67: not used at all, or used on only a few of the days counted. */
  why?: "unused" | "rare"; days_used?: number; counted_days?: number;
}
/** 12.67: a tool, or a tab or page inside a section, and how often it's used. */
export interface FeaturePart extends UnusedFeature { every: number }
export interface FeatureUse { due: UnusedFeature[]; removed: UnusedFeature[]; removed_ids: string[]; counting_since: string | null; unused_days: number }
export type FeatureChoice = "keep" | "remove" | "later" | "restore";

export const features = {
  get: () => api<FeatureUse>("/api/v1/features"),
  parts: () => api<{ parts: FeaturePart[]; unused_days: number }>("/api/v1/features/parts"),
  seen: (present: { id: string; kind: FeatureKind; label: string; section?: string }[], used: string[]) =>
    api<{ ok: boolean }>("/api/v1/features/seen", json({ present, used })),
  decide: (id: string, choice: FeatureChoice) => api<FeatureUse & { text: string }>("/api/v1/features/decide", json({ id, choice })),
};
