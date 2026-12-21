import { api, json, request } from "./client";

export interface Backup {
  name: string;
  kind: "nightly" | "manual" | "before-restore";
  created: string;
  bytes: number;
}

export interface BackupCheck { at: string; name: string | null; ok: boolean; files: number; problems: string[] }

export interface Backups {
  enabled: boolean;
  folder: string;
  newest: string | null;
  count: number;
  stale: boolean;
  error: string | null;
  nightly_hour: number;
  /** 8.9: the copy off the server (SIRISOS_BACKUP_COPY_DIR), and the last restore check. */
  copy?: { folder: string; newest: string | null; stale: boolean; error: string | null } | null;
  check?: BackupCheck | null;
  /** 12.64: the encrypted copy outside the house. */
  offsite?: Offsite | null;
  backups: Backup[];
}

export interface Offsite {
  configured: boolean; missing: string[]; sent: string | null; sent_at: string | null; bytes: number | null; error: string | null; stale: boolean;
  check: BackupCheck | null; keep: number; files?: { name: string; bytes: number }[];
}

const B = "/api/v1/backups";

export const backups = {
  list: () => api<Backups>(B),
  create: () => api<Backup & { files: number }>(B, { method: "POST" }),
  check: () => api<BackupCheck>(`${B}/check`, { method: "POST" }),
  offsite: () => api<Offsite>(`${B}/offsite`),
  offsiteSend: () => api<{ sent: string; bytes: number }>(`${B}/offsite/send`, { method: "POST" }),
  offsiteCheck: () => api<BackupCheck>(`${B}/offsite/check`, { method: "POST" }),
  offsiteFetch: (name: string) => api<{ name: string }>(`${B}/offsite/${encodeURIComponent(name)}/fetch`, { method: "POST" }),
  restore: (name: string) => api<{ restored: number; from: string; undo: string }>(`${B}/${encodeURIComponent(name)}/restore`, json({ confirm: "restore" })),
  async download(name: string) {
    const blob = await (await request(`${B}/${encodeURIComponent(name)}`)).blob();
    const url = URL.createObjectURL(blob);
    const a = Object.assign(document.createElement("a"), { href: url, download: name });
    a.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
  },
};
