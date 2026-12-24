import { api, request } from "./client";

/** 11.11: the running version against main's on GitHub, and the last update's log. */
export interface Updates { current: string; latest: string | null; newer: boolean; headline: string; notes: string | null; error: string | null; log: string[] }

export const updates = {
  get: (fresh = false) => api<Updates>(`/api/v1/updates${fresh ? "?fresh=1" : ""}`),
  /** The Terminal shortcut that runs make update on the server (behind a fresh 2FA code). */
  command: "builtin:update-sirisos",
};

/** What arrived since "Got it" was last pressed, for Home's What's new card. */
export interface WhatsNew { version: string; since: string | null; items: { version: string; headline: string; points: string[]; /** NEXT_VERSION */ pictures?: { name: string; alt: string }[] }[] }

export const whatsNew = {
  get: () => api<WhatsNew>("/api/v1/updates/new"),
  picture: async (name: string) => URL.createObjectURL(await (await request(`/api/v1/updates/new/pictures/${encodeURIComponent(name)}`)).blob()),
  seen: () => api<WhatsNew>("/api/v1/updates/new/seen", { method: "POST" }),
};
