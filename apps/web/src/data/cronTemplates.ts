/** 12.58: ready-made cron jobs. `{field}` in a command is filled from its fields, quoted for the shell. */
export interface TemplateField { key: string; label: string; placeholder: string; value?: string; kind: "path" | "word" | "number" | "url"; help?: string }
export interface CronTemplate { id: string; name: string; about: string; command: string; schedule: string; fields: TemplateField[]; danger?: string; log?: boolean }

export const TEMPLATES: CronTemplate[] = [
  { id: "script", name: "Run a script", about: "Any script on the server, on a timer.", command: "sh {script}", schedule: "0 3 * * *", log: true,
    fields: [{ key: "script", label: "Script", placeholder: "$HOME/scripts/backup.sh", kind: "path", help: "The whole path. $HOME is the home folder." }] },
  { id: "backup", name: "Back up a folder", about: "Zips a folder into a dated file.", command: "tar -czf {to}/backup-$(date +\\%F).tar.gz {from}", schedule: "0 2 * * *",
    fields: [{ key: "from", label: "Folder to back up", placeholder: "$HOME/Docker", kind: "path" }, { key: "to", label: "Save it in", placeholder: "/mnt/nas/backups", kind: "path", help: "The folder has to be there already." }] },
  { id: "copy", name: "Copy a folder somewhere else", about: "Copies what's new or changed, to a NAS say. Never deletes anything.", command: "rsync -a {from}/ {to}/", schedule: "0 4 * * *",
    fields: [{ key: "from", label: "Copy from", placeholder: "$HOME/photos", kind: "path" }, { key: "to", label: "Copy to", placeholder: "/mnt/nas/photos", kind: "path" }] },
  { id: "old-files", name: "Delete old files", about: "Clears files older than a number of days, such as old backups.", command: "find {folder} -type f -mtime +{days} -delete", schedule: "30 4 * * 0",
    danger: "This deletes files for good, in every folder inside this one too. Check the folder twice.",
    fields: [{ key: "folder", label: "Folder", placeholder: "/mnt/nas/backups", kind: "path" }, { key: "days", label: "Older than (days)", placeholder: "30", value: "30", kind: "number" }] },
  { id: "restart", name: "Restart a container", about: "For an app that gets slow after a while.", command: "docker restart {container}", schedule: "0 4 * * 1",
    fields: [{ key: "container", label: "Container", placeholder: "open-webui", kind: "word", help: "Its name in Docker, as Home Lab shows it." }] },
  { id: "docker-tidy", name: "Tidy up Docker", about: "Removes images nothing uses that are over a week old, to free space.", command: "docker image prune -af --filter until=168h", schedule: "0 5 * * 0", log: true, fields: [] },
  { id: "disk", name: "Warn when the disk is filling up", about: "Fails when the disk is too full, so with “Tell me if it fails” on you hear about it.",
    command: "test $(df --output=pcent {path} | tail -n 1 | tr -dc 0-9) -lt {percent}", schedule: "0 9 * * *",
    fields: [{ key: "path", label: "Disk", placeholder: "/", value: "/", kind: "path" }, { key: "percent", label: "Warn at (% full)", placeholder: "85", value: "85", kind: "number" }] },
  { id: "web", name: "Check a website is up", about: "Fails when the address doesn't answer.", command: "curl -fsS -m 20 -o /dev/null {url}", schedule: "0 * * * *",
    fields: [{ key: "url", label: "Address", placeholder: "https://example.com", kind: "url" }] },
  { id: "git", name: "Keep a code folder up to date", about: "Pulls the latest from GitHub.", command: "git -C {folder} pull --ff-only -q", schedule: "15 * * * *",
    fields: [{ key: "folder", label: "Folder", placeholder: "$HOME/Docker/my-app", kind: "path" }] },
  { id: "reboot", name: "Restart the server", about: "Only works on a server SirisAI signs in to as root.", command: "/sbin/shutdown -r now", schedule: "0 0 * * 0",
    danger: "Everything on the server stops while it restarts.", fields: [] },
];

/** A value as one shell word. $HOME still works; a % gets the backslash cron needs. */
export function shellWord(value: string): string {
  const v = value.trim();
  const quoted = /^[\w@%+=:,./~$-]+$/.test(v) && !/\$(?!HOME\b)/.test(v) ? v : `"${v.replace(/^~(?=\/)/, "$HOME").replace(/(["\\`])/g, "\\$1").replace(/\$(?!HOME\b)/g, "\\$")}"`;
  return quoted.replace(/%/g, "\\%");
}

/** Why a field isn't ready, or null. */
export function fieldProblem(t: CronTemplate, f: TemplateField, value: string): string | null {
  const v = value.trim();
  if (!v) return `${f.label} is needed`;
  if (f.kind === "number") return /^\d{1,5}$/.test(v) ? null : `${f.label} is a whole number`;
  if (f.kind === "url") return /^https?:\/\/\S+$/.test(v) ? null : "Start the address with https:// or http://";
  if (f.kind === "word") return /^[A-Za-z0-9][\w.-]*$/.test(v) ? null : `${f.label} is one name, with no spaces`;
  if (!/^(\/|~\/|\$HOME(\/|$))/.test(v)) return `${f.label}: use the whole path, starting with / or $HOME`;
  if (t.id === "old-files" && !/^(\/[^/]+|~|\$HOME)\/+[^/\s.][^/]*/.test(v)) return "That's too much to clear: choose a folder further in";
  if (t.id === "old-files" && /^\/(home|Users)\/[^/]+\/*$/.test(v)) return "That's the whole home folder: choose one inside it";
  if (t.id === "old-files" && /(^|\/)\.\.(\/|$)/.test(v)) return "Use the folder's real path, without ..";
  return null;
}

export function fill(t: CronTemplate, values: Record<string, string>): string {
  return t.command.replace(/\{(\w+)\}/g, (whole, key: string) => {
    const f = t.fields.find((x) => x.key === key);
    const v = (values[key] ?? "").trim();
    if (!f || !v) return whole;
    return shellWord(f.kind === "path" && v.length > 1 ? v.replace(/\/+$/, "") : v);
  });
}

/** Adds "keep a log" to a command. */
export function withLog(command: string, name: string): string {
  const slug = name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "job";
  return `${/[;&|]/.test(command) ? `( ${command} )` : command} >> "$HOME/cron-${slug}.log" 2>&1`;
}
