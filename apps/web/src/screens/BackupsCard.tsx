import { useState } from "react";
import { AsOf } from "../components/AsOf";
import { Archive, Download, RotateCcw, Save } from "lucide-react";
import { useResource } from "../api/resource";
import { backups, type Backup, type Offsite } from "../api/backups";
import { List } from "../components/List";
import { Glass } from "../components/Glass";
import { useShowMore } from "../components/ShowMore";

const KIND: Record<Backup["kind"], string> = { nightly: "Nightly", manual: "Made by hand", "before-restore": "Before a restore" };

function size(bytes: number) {
  return bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

function stamp(iso: string) {
  return new Date(iso).toLocaleString(undefined, { weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
}

/** 12.64: the encrypted copy outside the house: when it last went, whether it would restore, and getting one back. */
function OffsiteLines({ offsite: o, busy, run }: { offsite?: Offsite | null; busy: string | null; run: (key: string, work: () => Promise<string>) => void }) {
  const [files, setFiles] = useState<{ name: string; bytes: number }[] | null>(null);
  if (!o) return null;
  if (!o.configured) {
    return <p className={o.missing.length ? "tone-warning" : "muted"} style={{ margin: 0, fontSize: 13 }}>
      {o.missing.length ? `Off-site backup is part set up: ${o.missing.join(", ")} missing.` : "No copy outside the house: the setup checklist says how to add an encrypted one."}</p>;
  }
  const bad = o.error ? `The off-site copy failed: ${o.error}` : o.check && !o.check.ok ? `The off-site copy didn't pass its check: ${o.check.problems.slice(0, 2).join("; ")}` : null;
  const when = (name: string) => { const m = /(\d{4})(\d\d)(\d\d)-(\d\d)(\d\d)(\d\d)/.exec(name); return m ? stamp(`${m[1]}-${m[2]}-${m[3]}T${m[4]}:${m[5]}:${m[6]}Z`) : name; };
  return (
    <div className="stack" style={{ gap: 8 }}>
      <p className={bad ? "tone-critical" : o.stale ? "tone-warning" : "muted"} style={{ margin: 0, fontSize: 14 }}>
        {bad ?? (o.sent_at ? `Encrypted copy sent off-site ${stamp(o.sent_at)}${o.stale ? ": over two days ago" : ""}.${o.check?.ok ? ` Brought back and checked ${stamp(o.check.at)}.` : ""}` : "Off-site copies are set up: the first goes after tonight's backup.")}</p>
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <button type="button" className="chip chip--button" disabled={busy !== null} onClick={() => run("send", async () => `Sent off-site: ${size((await backups.offsiteSend()).bytes)}, encrypted.`)}>{busy === "send" ? "Sending…" : "Send off-site now"}</button>
        <button type="button" className="chip chip--button" disabled={busy !== null || !o.sent} onClick={() => run("offcheck", async () => { const c = await backups.offsiteCheck(); if (!c.ok) throw new Error(`It wouldn't restore: ${c.problems.join("; ")}`); return `Brought back, decrypted and checked: all ${c.files} files are good.`; })}>{busy === "offcheck" ? "Testing…" : "Test the off-site copy"}</button>
        <button type="button" className="chip chip--button" disabled={busy !== null} aria-expanded={files !== null} onClick={() => (files ? setFiles(null) : run("list", async () => { const f = (await backups.offsite()).files ?? []; setFiles(f); return `${f.length} off-site.`; }))}>{files ? "Hide them" : "What's off-site"}</button>
      </div>
      {files && files.length > 0 && (
        <List className="items">
          {files.map((f) => (
            <li key={f.name} className="item">
              <span className="item__text"><span className="item__title">{when(f.name)}</span><span className="item__subtitle">{size(f.bytes)}, encrypted</span></span>
              <button type="button" className="chip chip--button" disabled={busy !== null} onClick={() => run(f.name, async () => { await backups.offsiteFetch(f.name); return "It's back in the list below, ready to restore."; })}>{busy === f.name ? "Bringing…" : "Bring back"}</button>
            </li>
          ))}
        </List>
      )}
    </div>
  );
}

/** SirisOS's own data, backed up every night, with one-tap restore (3.7). */
export function BackupsCard() {
  const { data, reload } = useResource("backups", () => backups.list(), { staleMs: 60_000 });
  const [busy, setBusy] = useState<string | null>(null);
  const [confirm, setConfirm] = useState<string | null>(null);
  const [note, setNote] = useState<{ tone: "good" | "critical"; text: string } | null>(null);
  const { shown, toggle } = useShowMore(data?.backups ?? []);
  if (!data) return null;

  async function run(key: string, work: () => Promise<string>) {
    setBusy(key);
    setNote(null);
    try {
      setNote({ tone: "good", text: await work() });
      await reload(true);
    } catch (e) {
      setNote({ tone: "critical", text: e instanceof Error ? e.message : String(e) });
    } finally {
      setBusy(null);
      setConfirm(null);
    }
  }

  const hour = new Date(2000, 0, 1, data.nightly_hour).toLocaleTimeString(undefined, { hour: "numeric" });
  return (
    <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="SirisOS backups">
      <header className="widget__head"><Archive aria-hidden="true" /><span>SirisOS backups</span><AsOf feed="backup" prefix="newest" />
        <button type="button" className="button button--small" style={{ marginLeft: "auto" }} disabled={busy !== null}
          onClick={() => run("now", async () => `Backed up ${(await backups.create()).files} files.`)}>
          <Save size={14} aria-hidden="true" /> {busy === "now" ? "Backing up…" : "Back up now"}
        </button>
      </header>
      <p className="muted" style={{ margin: 0, fontSize: 14 }}>
        Tasks, journal, reviews, career and CPD, Home layout, links, keys and settings: {data.enabled ? `every night after ${hour}` : "nightly backups are off"}, to <code>{data.folder}</code>.
      </p>
      {data.error && <p className="tone-critical" role="alert" style={{ margin: 0 }}>The last backup failed: {data.error}</p>}
      {!data.error && data.stale && data.newest && <p className="tone-warning" style={{ margin: 0 }}>The newest backup is over a day old.</p>}
      {/* 8.9: a copy off the server, and a weekly check that the newest would restore. */}
      {data.copy ? (
        <p className={data.copy.error || data.copy.stale ? "tone-warning" : "muted"} style={{ margin: 0, fontSize: 14 }}>
          {data.copy.error ? `The copy off the server failed: ${data.copy.error}` : data.copy.newest ? `Copied off the server to ${data.copy.folder}, last ${stamp(data.copy.newest)}${data.copy.stale ? ": over a day ago" : ""}.` : `Nothing copied to ${data.copy.folder} yet: it goes after tonight's backup.`}</p>
      ) : (
        <p className="muted" style={{ margin: 0, fontSize: 13 }}>Backups stay on the server's disk. Set SIRISOS_BACKUP_COPY_DIR to a NAS folder for a copy off it.</p>
      )}
      <OffsiteLines offsite={data.offsite} busy={busy} run={run} />
      <div className="row" style={{ gap: 8, alignItems: "center", flexWrap: "wrap" }}>
        <span className={data.check ? (data.check.ok ? "tone-good" : "tone-critical") : "muted"} style={{ fontSize: 14 }}>
          {data.check ? (data.check.ok ? `Restore check passed ${stamp(data.check.at)}: all ${data.check.files} files there and readable.` : `Restore check failed ${stamp(data.check.at)}: ${data.check.problems.slice(0, 2).join("; ")}`) : "Not checked yet: it's checked weekly."}</span>
        <button type="button" className="chip chip--button" disabled={busy !== null || !data.backups.length}
          onClick={() => run("check", async () => { const c = await backups.check(); return c.ok ? `The newest backup would restore: ${c.files} files checked.` : `It wouldn't restore cleanly: ${c.problems.join("; ")}`; })}>
          {busy === "check" ? "Checking…" : "Check it now"}</button>
      </div>
      {data.backups.length === 0 ? (
        <p className="muted" style={{ margin: 0, fontSize: 14 }}>None yet.</p>
      ) : (
        <ul className="items">
          {shown.map((b) => (
            <li key={b.name} className="item">
              <span className="item__text">
                <div className="item__title">{stamp(b.created)}</div>
                <div className="item__subtitle">{KIND[b.kind]} · {size(b.bytes)}</div>
              </span>
              {confirm === b.name ? (
                <span className="row" style={{ gap: 6 }}>
                  <button type="button" className="button button--small button--primary" disabled={busy !== null}
                    onClick={() => run(b.name, async () => { const r = await backups.restore(b.name); return `Put back ${r.restored} files. What was there before is saved as a "Before a restore" backup.`; })}>
                    {busy === b.name ? "Restoring…" : "Restore"}
                  </button>
                  <button type="button" className="button button--small" onClick={() => setConfirm(null)}>Cancel</button>
                </span>
              ) : (
                <span className="row" style={{ gap: 2 }}>
                  <button type="button" className="icon-link" aria-label={`Download the backup from ${stamp(b.created)}`} onClick={() => backups.download(b.name).catch(() => undefined)}><Download size={15} aria-hidden="true" /></button>
                  <button type="button" className="icon-link" aria-label={`Restore the backup from ${stamp(b.created)}`} onClick={() => setConfirm(b.name)}><RotateCcw size={15} aria-hidden="true" /></button>
                </span>
              )}
            </li>
          ))}
        </ul>
      )}
      {toggle}
      {confirm && <p className="muted" role="status" style={{ margin: 0, fontSize: 13 }}>Restoring puts every file in that backup back. Anything changed since is saved first, so you can undo it.</p>}
      {note && <p className={`tone-${note.tone}`} role="status" style={{ margin: 0, fontSize: 14 }}>{note.text}</p>}
    </Glass>
  );
}
