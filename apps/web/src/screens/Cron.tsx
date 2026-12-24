import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { AlertTriangle, Bot, CheckCircle2, CirclePause, Clock, Plus, RefreshCw, Server, Timer } from "lucide-react";
import { ago } from "../api/jobs";
import { cron, EVERY, fromSchedule, isUnlocked, START, toSchedule, type CronEdit, type CronHost, type CronJob, type HermesJob, type CronOverview, type CronPreview, type When } from "../api/cron";
import { useResource } from "../api/resource";
import { Glass } from "../components/Glass";
import { List } from "../components/List";
import { IconButton, PageHead } from "../components/PageHead";
import { Sheet } from "../components/Sheet";
import { fieldProblem, fill, TEMPLATES, withLog, type CronTemplate } from "../data/cronTemplates";

/** 12.58: the servers' cron jobs, through SirisAI: what there is, when it next runs, and adding, changing and removing
 * them. A change needs a 2FA code, which then lasts 10 minutes.
 * 12.62: the system's own jobs can be changed and removed too, where SirisAI connects as root or has sudo without a
 * password, and the jobs Hermes Agent runs itself (from its own jobs.json, not a crontab) show and can be changed. */

const when = (iso: string) => new Date(iso).toLocaleString(undefined, { weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
type AnyJob = CronJob | HermesJob;
const isHermes = (j: AnyJob): j is HermesJob => j.kind === "hermes";
const title = (j: AnyJob) => (isHermes(j) ? j.name : j.name || j.inner || j.command);
const isSystem = (j: CronJob) => j.kind === "system" || (!j.kind && !j.editable);
/** What SirisAI needs to find the job again. */
const target = (j: AnyJob): Pick<CronEdit, "host" | "line" | "file" | "hermes_id" | "hermes_home"> =>
  isHermes(j) ? { host: j.host, hermes_id: j.id, hermes_home: j.home } : { host: j.host, line: j.line, ...(isSystem(j) && j.file ? { file: j.file } : {}) };
const message = (e: unknown) => (e instanceof Error ? e.message : "That didn't work.");
const failed = (j: CronJob) => j.enabled && j.watched && j.last_exit != null && j.last_exit !== 0;
/** Next to run first, switched-off ones last. */
const inOrder = (jobs: CronJob[]) => [...jobs].sort((a, b) => Number(b.enabled) - Number(a.enabled) || (a.next_run ? Date.parse(a.next_run) : Infinity) - (b.next_run ? Date.parse(b.next_run) : Infinity) || 0);

type Asking = { job: AnyJob; action: "delete" | "enable" | "disable" | "watch" | "unwatch" | "run" };

export function CronScreen() {
  useEffect(() => { document.title = "Cron jobs · SirisOS"; }, []);
  const res = useResource<CronOverview>("cron:overview", () => cron.overview(), { staleMs: 60_000 });
  // What SirisAI last saw shows at once, while it asks the servers.
  const [kept, setKept] = useState<CronOverview | null>(null);
  useEffect(() => { let live = true; if (!res.data) cron.overview(true).then((k) => live && k.hosts.length > 0 && setKept(k)).catch(() => undefined); return () => { live = false; }; }, []);  // eslint-disable-line react-hooks/exhaustive-deps
  const [editing, setEditing] = useState<CronJob | "new" | null>(null);
  const [editingHermes, setEditingHermes] = useState<HermesJob | null>(null);
  const [asking, setAsking] = useState<Asking | null>(null);
  const [server, setServer] = useState<"new" | CronHost | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const d = res.data ?? kept;
  const hosts = d?.hosts ?? [];
  const own = hosts.flatMap((h) => h.jobs.filter((j) => j.editable && !isSystem(j)));
  const trouble = own.filter((j) => failed(j) || (j.enabled && j.advice?.length)).length;

  const done = (text: string) => { setEditing(null); setEditingHermes(null); setAsking(null); setServer(null); setError(null); setNote(text); void res.reload(true); };
  /** Removing always asks. Anything else goes straight through while the last code still counts. */
  const ask = async (job: AnyJob, action: Asking["action"]) => {
    setNote(null); setError(null);
    if (action === "delete" || !isUnlocked()) { setAsking({ job, action }); return; }
    setBusy(true);
    try { await cron.edit({ action, ...target(job) }, ""); done(SAID[action](title(job))); } catch (e) { setError(message(e)); } finally { setBusy(false); }
  };

  return (
    <>
      <PageHead eyebrow={d ? (trouble ? `${trouble} need${trouble === 1 ? "s" : ""} a look` : `${own.length} job${own.length === 1 ? "" : "s"} on ${hosts.length} server${hosts.length === 1 ? "" : "s"}`) : "Server"} title="Cron jobs"
        actions={<IconButton label="Ask the servers again" onClick={() => void res.reload(true)}><RefreshCw size={18} aria-hidden="true" /></IconButton>} />
      {res.error && !d && <div className="error-banner" role="alert">{res.error}</div>}
      {error && <div className="error-banner" role="alert">{error}</div>}
      {!d && !res.error && <div className="skeleton" style={{ height: 220, marginTop: 16 }} aria-busy="true" />}
      {d && (
        <div className="stack" style={{ marginTop: 16 }}>
          {d.available && hosts.length > 0 && (d.two_factor
            ? <button type="button" className="button button--primary" style={{ justifySelf: "start", alignSelf: "flex-start" }} onClick={() => { setNote(null); setEditing("new"); }} disabled={!hosts.some((h) => h.reachable)}><Plus size={16} aria-hidden="true" /> New cron job</button>
            : <p className="muted" style={{ margin: 0 }}>To add or change jobs, <Link to="/terminal">set up 2FA on the Terminal page</Link> first. A cron job can run anything on the server, so each change needs a code.</p>)}
          {note && <p role="status" style={{ margin: 0 }}><CheckCircle2 size={15} className="job--ok" aria-hidden="true" /> {note}</p>}
          {!res.data && kept && <p className="muted" role="status" style={{ margin: 0, fontSize: 13 }}>As of {ago(kept.at)}. Asking the servers now…</p>}
          {!d.available && <Glass as="section" className="widget" style={{ minHeight: 0 }}><p style={{ margin: 0 }}>SirisAI looks after the cron jobs, and it isn't answering. Check it on <Link to="/status">Status</Link>.</p></Glass>}
          {d.available && res.data && hosts.length === 0 && <Glass as="section" className="widget" style={{ minHeight: 0 }}><p style={{ margin: 0 }}>No servers yet. Add one and its jobs show here.</p></Glass>}
          {hosts.map((h) => <HostCard key={h.host} h={h} canEdit={d.two_factor && !busy} onEdit={setEditing} onEditHermes={setEditingHermes} onAsk={ask} onRemove={() => { setNote(null); setServer(h); }} />)}
          {d.available && d.two_factor && <button type="button" className="button button--small" style={{ alignSelf: "flex-start" }} onClick={() => { setNote(null); setServer("new"); }}><Server size={15} aria-hidden="true" /> Add a server</button>}
        </div>
      )}
      {editing && <Editor job={editing === "new" ? null : editing} hosts={hosts.filter((h) => h.reachable)} onClose={() => setEditing(null)} onDone={done} />}
      {editingHermes && <HermesEditor job={editingHermes} onClose={() => setEditingHermes(null)} onDone={done} />}
      {server && <ServerSheet host={server === "new" ? null : server} onClose={() => setServer(null)} onDone={done} />}
      {asking && <AskSheet {...asking} onClose={() => setAsking(null)} onDone={done} />}
    </>
  );
}

function HostCard({ h, canEdit, onEdit, onEditHermes, onAsk, onRemove }: { h: CronHost; canEdit: boolean; onRemove: () => void; onEdit: (j: CronJob) => void; onEditHermes: (j: HermesJob) => void; onAsk: (j: AnyJob, a: Asking["action"]) => void }) {
  const own = inOrder(h.jobs.filter((j) => j.editable && !isSystem(j)));
  const system = inOrder(h.jobs.filter((j) => isSystem(j)));
  const hermes = [...(h.hermes ?? [])].sort((a, b) => Number(b.enabled) - Number(a.enabled) || (a.next_run ? Date.parse(a.next_run) : Infinity) - (b.next_run ? Date.parse(b.next_run) : Infinity) || 0);
  const systemEditable = system.some((j) => j.editable);
  return (
    <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label={`Cron jobs on ${h.hostname || h.host}`}>
      <header className="widget__head"><Server aria-hidden="true" /><span>{h.hostname || h.host}</span><span className="widget__source">{h.host}</span></header>
      {!h.reachable && <p className="tone-warning" style={{ margin: 0 }}>Couldn't reach it. {h.error}</p>}
      {h.reachable && own.length === 0 && hermes.length === 0 && <p className="muted" style={{ margin: 0 }}>No jobs of its own yet.</p>}
      {own.length > 0 && <List className="items" aria-label="Jobs">{own.map((j) => <JobRow key={j.line} j={j} logged={!!h.log_available} canEdit={canEdit} onEdit={onEdit} onAsk={onAsk} />)}</List>}
      {hermes.length > 0 && (
        <section aria-label="Hermes Agent's jobs" className="stack" style={{ gap: 4 }}>
          <h3 style={{ fontSize: 14, margin: "6px 0 0", display: "flex", gap: 6, alignItems: "center" }}><Bot size={15} aria-hidden="true" /> Hermes Agent ({hermes.length})</h3>
          <p className="muted" style={{ margin: 0, fontSize: 12 }}>Jobs Hermes Agent runs itself. They're kept in Hermes, not in a crontab.</p>
          <List className="items" aria-label="Hermes Agent jobs">{hermes.map((j) => <HermesRow key={`${j.home}:${j.id}`} j={j} canEdit={canEdit} onEdit={onEditHermes} onAsk={onAsk} />)}</List>
        </section>
      )}
      {system.length > 0 && (
        <details>
          <summary style={{ fontSize: 14 }}>The system's own ({system.length})</summary>
          <p className="muted" style={{ margin: "4px 0", fontSize: 12 }}>{systemEditable
            ? `Set up by the server's software, in /etc/crontab and /etc/cron.d. SirisAI ${h.system_access === "root" ? "connects as root" : h.system_access === "password" ? "will ask for your password" : "can use sudo"} here, so they can be changed, but take care: other software may expect them.`
            : "Set up by the server's software. They can be seen here but not changed: SirisAI's account there can't use sudo."}</p>
          <List className="items" aria-label="System jobs">{system.map((j, i) => <JobRow key={`${j.source}:${j.line}:${i}`} j={j} logged={!!h.log_available} canEdit={canEdit && j.editable} onEdit={onEdit} onAsk={onAsk} />)}</List>
        </details>
      )}
      {canEdit && <button type="button" className="chip chip--button" style={{ alignSelf: "flex-start" }} onClick={onRemove}>Stop showing this server</button>}
    </Glass>
  );
}

/** Add a server, or stop showing one (12.83.0). SirisAI signs in to a new one before keeping it. */
function ServerSheet({ host, onClose, onDone }: { host: CronHost | null; onClose: () => void; onDone: (text: string) => void }) {
  const [address, setAddress] = useState("");
  const [code, setCode] = useState("");
  const [pin, setPin] = useState("");
  const [askPin, setAskPin] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const name = host ? host.hostname || host.host : address.trim();
  const heading = host ? `Stop showing ${name}?` : "Add a server";
  const ready = codeReady(code) && (host || /^[\w.-]+@[A-Za-z0-9.-]+(:\d{1,5})?$/.test(address.trim())) && (!askPin || pin.trim());
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (host) { await cron.removeHost(host.host, code, pin.trim()); onDone(`${name} isn't shown any more. Its jobs still run.`); }
      else { const r = await cron.addHost(address.trim(), code, pin.trim()); onDone(`Added ${r.hostname || name}.`); }
    } catch (err) {
      const text = message(err);
      if (text.startsWith("pin:") && !askPin) setAskPin(true);  // the first time, just ask for it
      else setError(text.replace(/^pin: /, "").replace(/^locked: e/, "E"));
      setCode("");
      setPin("");
      setBusy(false);
    }
  };
  return (
    <Sheet label={heading} onClose={onClose}>
      <form onSubmit={(e) => void submit(e)} className="stack" style={{ gap: 12 }}>
        <h2 className="sheet__title">{heading}</h2>
        {host
          ? <p className="muted" style={{ margin: 0, fontSize: 14 }}>Its jobs stay on the server and keep running. You can add it again any time.</p>
          : <label className="protocol__field"><span>User and address</span>
              <input className="field cron-mono" autoCapitalize="off" autoCorrect="off" spellCheck={false} placeholder="user@address" value={address} onChange={(e) => setAddress(e.target.value)} />
              <small>SirisAI signs in with its own SSH key. If the server doesn't know that key yet, you'll get the line to add.</small></label>}
        <CodeBox code={code} setCode={setCode} />
        {askPin && <label className="protocol__field"><span>SirisAI's PIN</span>
          <input className="field terminal__code" type="password" inputMode="numeric" autoComplete="off" maxLength={32} value={pin} onChange={(e) => setPin(e.target.value)} />
          <small>SirisAI asks for its own PIN before its servers change.</small></label>}
        {error && <p className="tone-warning" role="alert" style={{ margin: 0, overflowWrap: "anywhere" }}>{error}</p>}
        <div className="row" style={{ justifyContent: "flex-end", gap: 6 }}>
          <button type="button" className="button button--small" onClick={onClose}>Cancel</button>
          <button type="submit" className={`button button--small ${host ? "button--danger" : "button--primary"}`} disabled={busy || !ready}>{busy ? "Asking SirisAI…" : host ? "Stop showing it" : "Add it"}</button>
        </div>
      </form>
    </Sheet>
  );
}

function JobRow({ j, logged, canEdit, onEdit, onAsk }: { j: CronJob; logged: boolean; canEdit: boolean; onEdit: (j: CronJob) => void; onAsk: (j: AnyJob, a: Asking["action"]) => void }) {
  const [open, setOpen] = useState(false);
  const bad = failed(j);
  const warn = bad || (j.enabled && !!j.advice?.length);
  const Icon = !j.enabled ? CirclePause : warn ? AlertTriangle : Timer;
  return (
    <li>
      <button type="button" className="item item--button" aria-expanded={open} onClick={() => setOpen(!open)}>
        <Icon size={18} className={!j.enabled ? "job--idle" : warn ? "job--bad" : "job--ok"} aria-label={!j.enabled ? "Off" : bad ? "Failed" : warn ? "Needs a look" : "On"} />
        <span className="item__text">
          <span className="item__title">{title(j)}</span>
          <span className="item__subtitle">{j.enabled ? j.description : `Off · ${j.description}`}{bad ? " · last run failed" : j.next_run ? ` · next ${when(j.next_run)}` : ""}</span>
        </span>
      </button>
      {open && (
        <div className="job-detail cron-detail">
          <code className="cron-command">{j.schedule} {j.inner || j.command}</code>
          {j.advice?.map((a) => <p key={a} className="tone-warning" style={{ margin: 0 }}>{a}</p>)}
          <p className="muted" style={{ margin: 0 }}><Clock size={12} aria-hidden="true" /> {j.last_run ? `Last ran ${ago(j.last_run)}.` : logged ? "No run in the last 3 days of the server's log." : "The server's log can't be read, so its last run isn't known."}{j.watched ? (j.last_exit == null ? " You'll hear if it fails." : j.last_exit === 0 ? " It worked." : ` It failed (exit ${j.last_exit}).`) : ""}</p>
          <p className="muted" style={{ margin: 0 }}>Runs as {j.run_as}{isSystem(j) ? `, from ${j.source}` : ""}.</p>
          {j.editable && canEdit && (
            <div className="row" style={{ gap: 6, flexWrap: "wrap", marginTop: 4 }}>
              <button type="button" className="button button--small" onClick={() => onEdit(j)}>Edit</button>
              <button type="button" className="button button--small" onClick={() => onAsk(j, j.enabled ? "disable" : "enable")}>{j.enabled ? "Switch off" : "Switch on"}</button>
              {!isSystem(j) && <button type="button" className="button button--small" onClick={() => onAsk(j, j.watched ? "unwatch" : "watch")}>{j.watched ? "Stop telling me if it fails" : "Tell me if it fails"}</button>}
              <button type="button" className="button button--small button--danger" onClick={() => onAsk(j, "delete")}>Remove</button>
            </div>
          )}
        </div>
      )}
    </li>
  );
}

function HermesRow({ j, canEdit, onEdit, onAsk }: { j: HermesJob; canEdit: boolean; onEdit: (j: HermesJob) => void; onAsk: (j: AnyJob, a: Asking["action"]) => void }) {
  const [open, setOpen] = useState(false);
  const bad = j.enabled && j.last_status === "error";
  const Icon = !j.enabled ? CirclePause : bad ? AlertTriangle : Timer;
  const words = j.description || j.schedule;
  return (
    <li>
      <button type="button" className="item item--button" aria-expanded={open} onClick={() => setOpen(!open)}>
        <Icon size={18} className={!j.enabled ? "job--idle" : bad ? "job--bad" : "job--ok"} aria-label={!j.enabled ? "Paused" : bad ? "Failed" : "On"} />
        <span className="item__text">
          <span className="item__title">{j.name}</span>
          <span className="item__subtitle">{j.enabled ? words : `${j.state === "completed" ? "Done" : "Paused"} · ${words}`}{bad ? " · last run failed" : j.next_run ? ` · next ${when(j.next_run)}` : ""}</span>
        </span>
      </button>
      {open && (
        <div className="job-detail cron-detail">
          <p style={{ margin: 0, whiteSpace: "pre-wrap" }}>{j.prompt}</p>
          {bad && j.last_error && <p className="tone-warning" style={{ margin: 0 }}>{j.last_error}</p>}
          <p className="muted" style={{ margin: 0 }}><Clock size={12} aria-hidden="true" /> {j.last_run ? `Last ran ${ago(j.last_run)}${j.last_status ? `, ${j.last_status === "ok" ? "fine" : j.last_status}` : ""}.` : "Hasn't run yet."} {j.source}.</p>
          {j.editable && canEdit && (
            <div className="row" style={{ gap: 6, flexWrap: "wrap", marginTop: 4 }}>
              <button type="button" className="button button--small" onClick={() => onEdit(j)}>Edit</button>
              <button type="button" className="button button--small" onClick={() => onAsk(j, j.enabled ? "disable" : "enable")}>{j.enabled ? "Pause" : "Resume"}</button>
              <button type="button" className="button button--small" onClick={() => onAsk(j, "run")}>Run now</button>
              <button type="button" className="button button--small button--danger" onClick={() => onAsk(j, "delete")}>Remove</button>
            </div>
          )}
        </div>
      )}
    </li>
  );
}

function HermesEditor({ job, onClose, onDone }: { job: HermesJob; onClose: () => void; onDone: (text: string) => void }) {
  const [name, setName] = useState(job.name);
  const [schedule, setSchedule] = useState(job.schedule);
  const [prompt, setPrompt] = useState(job.prompt);
  const c = useChange(onDone);
  const changes = {
    ...(name.trim() && name.trim() !== job.name ? { name: name.trim() } : {}),
    ...(schedule.trim() && schedule.trim() !== job.schedule ? { schedule: schedule.trim() } : {}),
    ...(prompt.trim() && prompt.trim() !== job.prompt.trim() ? { prompt: prompt.trim() } : {}),
  };
  const submit = (e: FormEvent) => { e.preventDefault(); void c.send({ action: "change", ...target(job), ...changes }, `Saved “${name.trim() || job.name}”.`); };
  return (
    <Sheet label="Edit Hermes job" onClose={onClose}>
      <form onSubmit={submit} className="stack cron-form" style={{ gap: 14 }}>
        <h2 className="sheet__title">Edit Hermes job</h2>
        <label className="protocol__field"><span>Name</span><input className="field" value={name} maxLength={120} onChange={(e) => setName(e.target.value)} /></label>
        <label className="protocol__field"><span>When it runs</span><input className="field cron-mono" autoCapitalize="off" autoCorrect="off" spellCheck={false} value={schedule} onChange={(e) => setSchedule(e.target.value)} />
          <small>A cron schedule like 0 7 * * *, or Hermes's own words: every 30m, every 2h, 1d.</small></label>
        <label className="protocol__field"><span>What Hermes does</span><textarea className="field" rows={5} value={prompt} onChange={(e) => setPrompt(e.target.value)} /></label>
        <CodeBox code={c.code} setCode={c.setCode} />
        {c.error && <p className="tone-warning" role="alert" style={{ margin: 0 }}>{c.error}</p>}
        <div className="row" style={{ justifyContent: "flex-end", gap: 6 }}>
          <button type="button" className="button button--small" onClick={onClose}>Cancel</button>
          <button type="submit" className="button button--small button--primary" disabled={c.busy || Object.keys(changes).length === 0 || !codeReady(c.code)}>{c.busy ? "Saving…" : "Save"}</button>
        </div>
      </form>
    </Sheet>
  );
}

const SAID: Record<Asking["action"], (name: string) => string> = {
  delete: (n) => `Removed “${n}”.`, enable: (n) => `“${n}” is on.`, disable: (n) => `“${n}” is off.`,
  watch: (n) => `You'll hear if “${n}” fails.`, unwatch: (n) => `You won't hear if “${n}” fails.`,
  run: (n) => `Hermes is running “${n}” now.`,
};
const ASK: Record<Asking["action"], { title: string; about: string; button: string }> = {
  delete: { title: "Remove this job?", about: "It comes out of the server's crontab and can't be brought back. To pause it, switch it off instead.", button: "Remove" },
  enable: { title: "Switch this job on?", about: "It runs at its next time.", button: "Switch on" },
  disable: { title: "Switch this job off?", about: "It stays in the list and can be switched on again.", button: "Switch off" },
  watch: { title: "Tell you if it fails?", about: "SirisAI adds a note of how each run went to the server's log, and tells you when one fails.", button: "Tell me" },
  unwatch: { title: "Stop telling you if it fails?", about: "The job keeps running as it is.", button: "Stop" },
  run: { title: "Run this job now?", about: "Hermes Agent runs it once now, and it keeps its usual times.", button: "Run now" },
};
/** The same words, said of where the job lives. */
const askFor = (job: AnyJob, action: Asking["action"]) => {
  const a = ASK[action];
  if (action !== "delete") return isHermes(job) && action === "disable" ? { ...a, title: "Pause this job?", about: "Hermes keeps it and it can be resumed.", button: "Pause" }
    : isHermes(job) && action === "enable" ? { ...a, title: "Resume this job?", about: "Hermes runs it at its next time.", button: "Resume" } : a;
  return { ...a, about: isHermes(job) ? "It comes out of Hermes Agent's jobs and can't be brought back. To stop it for now, pause it instead."
    : isSystem(job as CronJob) ? `It comes out of ${(job as CronJob).file ?? (job as CronJob).source} and can't be brought back. Software on the server may have put it there for a reason: to pause it, switch it off instead.` : a.about };
};

/** The code box, when the last code has run out. */
export function CodeBox({ code, setCode }: { code: string; setCode: (v: string) => void }) {
  if (isUnlocked()) return null;
  return (
    <label className="protocol__field"><span>Code from your authenticator app (good for 10 minutes)</span>
      <input className="field terminal__code" inputMode="numeric" autoComplete="one-time-code" maxLength={7} placeholder="000000" value={code} onChange={(e) => setCode(e.target.value)} /></label>
  );
}
export const codeReady = (code: string) => isUnlocked() || code.replace(/\D/g, "").length === 6;

/** One change, with the code when it's needed. A code works once, so it's cleared after a try. */
function useChange(onDone: (text: string) => void) {
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const send = async (change: CronEdit, said: string) => {
    setBusy(true);
    setError(null);
    try { await cron.edit(change, code); onDone(said); } catch (e) { setError(message(e).replace(/^locked: e/, "E")); setCode(""); setBusy(false); }
  };
  return { code, setCode, busy, error, send };
}

function AskSheet({ job, action, onClose, onDone }: Asking & { onClose: () => void; onDone: (text: string) => void }) {
  const c = useChange(onDone);
  const a = askFor(job, action);
  const submit = (e: FormEvent) => { e.preventDefault(); void c.send({ action, ...target(job) }, SAID[action](title(job))); };
  return (
    <Sheet label={a.title} onClose={onClose}>
      <form onSubmit={submit} className="stack" style={{ gap: 12 }}>
        <h2 className="sheet__title">{a.title}</h2>
        <p style={{ margin: 0 }}><strong>{title(job)}</strong> <span className="muted">· {job.description || job.schedule}</span></p>
        <p className="muted" style={{ margin: 0, fontSize: 14 }}>{a.about}</p>
        <CodeBox code={c.code} setCode={c.setCode} />
        {c.error && <p className="tone-warning" role="alert" style={{ margin: 0 }}>{c.error}</p>}
        <div className="row" style={{ justifyContent: "flex-end", gap: 6 }}>
          <button type="button" className="button button--small" onClick={onClose}>Cancel</button>
          <button type="submit" className={`button button--small ${action === "delete" ? "button--danger" : "button--primary"}`} disabled={c.busy || !codeReady(c.code)}>{c.busy ? "Saving…" : a.button}</button>
        </div>
      </form>
    </Sheet>
  );
}

const KINDS: { id: When["kind"]; label: string }[] = [
  { id: "minutes", label: "Every few minutes" }, { id: "hourly", label: "Every hour" }, { id: "daily", label: "Every day" }, { id: "weekly", label: "On certain days" },
  { id: "monthly", label: "Every month" }, { id: "startup", label: "When it starts up" }, { id: "custom", label: "Custom" },
];
const DAYS: [number, string][] = [[1, "Mon"], [2, "Tue"], [3, "Wed"], [4, "Thu"], [5, "Fri"], [6, "Sat"], [0, "Sun"]];
const EXAMPLES: [string, string][] = [["0 8 * * 1-5", "Weekdays at 8am"], ["0 */6 * * *", "Every 6 hours"], ["*/10 9-17 * * *", "Every 10 minutes, 9 to 5"], ["0 3 1 1,7 *", "1 January and 1 July"]];

function Chips<T extends string | number>({ label, options, on, pick }: { label: string; options: [T, string][]; on: (v: T) => boolean; pick: (v: T) => void }) {
  return (
    <div className="row cron-chips" role="group" aria-label={label}>
      {options.map(([v, text]) => <button key={v} type="button" aria-pressed={on(v)} className={`chip chip--button ${on(v) ? "chip--active" : ""}`} onClick={() => pick(v)}>{text}</button>)}
    </div>
  );
}

function WhenPicker({ w, set }: { w: When; set: (w: When) => void }) {
  const at = <label className="protocol__field"><span>At</span><input type="time" className="field" value={w.time} onChange={(e) => e.target.value && set({ ...w, time: e.target.value })} /></label>;
  return (
    <fieldset className="cron-when">
      <legend>When it runs</legend>
      <Chips label="How often" options={KINDS.map((k): [When["kind"], string] => [k.id, k.label])} on={(k) => w.kind === k} pick={(kind) => set({ ...w, kind, custom: kind === "custom" ? toSchedule(w) : w.custom })} />
      {w.kind === "minutes" && <Chips label="Minutes" options={EVERY.map((n): [number, string] => [n, `${n} min`])} on={(n) => w.every === n} pick={(every) => set({ ...w, every })} />}
      {w.kind === "hourly" && <label className="protocol__field"><span>Minutes past the hour</span><input type="number" inputMode="numeric" min={0} max={59} className="field" value={w.minute} onChange={(e) => set({ ...w, minute: Math.min(59, Math.max(0, Math.round(+e.target.value) || 0)) })} /></label>}
      {w.kind === "weekly" && <Chips label="Days" options={DAYS} on={(n) => w.days.includes(n)} pick={(n) => { const days = w.days.includes(n) ? w.days.filter((x) => x !== n) : [...w.days, n]; if (days.length) set({ ...w, days }); }} />}
      {w.kind === "monthly" && <label className="protocol__field"><span>Day of the month{w.date > 28 ? " (skipped in shorter months)" : ""}</span><input type="number" inputMode="numeric" min={1} max={31} className="field" value={w.date} onChange={(e) => set({ ...w, date: Math.min(31, Math.max(1, Math.round(+e.target.value) || 1)) })} /></label>}
      {(w.kind === "daily" || w.kind === "weekly" || w.kind === "monthly") && at}
      {w.kind === "custom" && (
        <>
          <label className="protocol__field"><span>Minute, hour, day, month, weekday</span><input className="field cron-mono" autoCapitalize="off" autoCorrect="off" spellCheck={false} value={w.custom} onChange={(e) => set({ ...w, custom: e.target.value })} /></label>
          <p className="muted" style={{ margin: 0, fontSize: 13 }}>* is every, */6 is every 6th, 1-5 is a range and 1,7 is a list. Sunday is 0. For example:</p>
          <Chips label="Examples" options={EXAMPLES} on={(v) => w.custom === v} pick={(custom) => set({ ...w, custom })} />
        </>
      )}
    </fieldset>
  );
}

function Switch({ label, about, on, set }: { label: string; about: string; on: boolean; set: (v: boolean) => void }) {
  return (
    <div className="row row--between" style={{ gap: 12, alignItems: "center" }}>
      <span className="item__text"><span className="item__title" style={{ whiteSpace: "normal" }}>{label}</span><span className="item__subtitle" style={{ whiteSpace: "normal" }}>{about}</span></span>
      <button type="button" role="switch" aria-checked={on} aria-label={label} className={`toggle ${on ? "toggle--on" : ""}`} onClick={() => set(!on)}><span className="toggle__knob" aria-hidden="true" /></button>
    </div>
  );
}

function Editor({ job, hosts, onClose, onDone }: { job: CronJob | null; hosts: CronHost[]; onClose: () => void; onDone: (text: string) => void }) {
  const [picking, setPicking] = useState(!job);
  const [template, setTemplate] = useState<CronTemplate | null>(null);
  const [values, setValues] = useState<Record<string, string>>({});
  const [host, setHost] = useState(job?.host ?? hosts[0]?.host ?? "");
  const [name, setName] = useState(job?.name ?? "");
  const [typed, setTyped] = useState(job ? job.inner || job.command : "");
  const [w, setW] = useState<When>(job ? fromSchedule(job.schedule) : START);
  const [watch, setWatch] = useState(true);
  const [log, setLog] = useState(false);
  const [look, setLook] = useState<{ for: string; p: CronPreview | null; error: string | null } | null>(null);
  const c = useChange(onDone);

  const problems = template ? template.fields.map((f) => fieldProblem(template, f, values[f.key] ?? "")).filter((p): p is string => !!p) : [];
  const base = (template ? fill(template, values) : typed).trim();
  const command = !job && log && base ? withLog(base, name || template?.name || "job") : base;
  const schedule = toSchedule(w);
  const ready = !!command && !problems.length;
  const asked = JSON.stringify([schedule, ready ? command : "", host]);

  useEffect(() => {
    if (picking) return undefined;
    let live = true;
    const t = window.setTimeout(() => {
      cron.preview(schedule, ready ? command : "", host).then((p) => live && setLook({ for: asked, p, error: null })).catch((e) => live && setLook({ for: asked, p: null, error: message(e) }));
    }, 300);
    return () => { live = false; window.clearTimeout(t); };
  }, [asked, picking]);  // eslint-disable-line react-hooks/exhaustive-deps

  const start = (t: CronTemplate | null) => {
    setTemplate(t);
    setPicking(false);
    if (!t) return;
    setValues(Object.fromEntries(t.fields.map((f) => [f.key, f.value ?? ""])));
    setName(t.name);
    setW(fromSchedule(t.schedule));
    setLog(!!t.log);
  };
  const p = look?.p;
  const same = !!job && schedule === job.schedule && command === (job.inner || job.command) && name.trim() === (job.name ?? "");
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const label = name.trim() || command;
    if (!job) void c.send({ action: "add", host, schedule, command, name: name.trim(), watch }, `Added “${label}”: ${p?.description ? p.description[0].toLowerCase() + p.description.slice(1) : schedule}.`);
    else void c.send({ action: "change", ...target(job),
      ...(schedule !== job.schedule ? { schedule } : {}), ...(command !== (job.inner || job.command) ? { command } : {}), ...(name.trim() !== (job.name ?? "") ? { name: name.trim() } : {}) }, `Saved “${label}”.`);
  };

  let body: ReactNode;
  if (picking) {
    body = (
      <>
        <h2 className="sheet__title">New cron job</h2>
        <p className="muted" style={{ margin: "0 0 10px" }}>Start from one of these, or write your own.</p>
        <ul className="items" aria-label="Templates">
          <li><button type="button" className="item item--button" onClick={() => start(null)}><span className="item__text"><span className="item__title">Write my own</span><span className="item__subtitle" style={{ whiteSpace: "normal" }}>Any command you like.</span></span></button></li>
          {TEMPLATES.map((t) => <li key={t.id}><button type="button" className="item item--button" onClick={() => start(t)}><span className="item__text"><span className="item__title">{t.name}</span><span className="item__subtitle" style={{ whiteSpace: "normal" }}>{t.about}</span></span></button></li>)}
        </ul>
      </>
    );
  } else {
    body = (
      <form onSubmit={submit} className="stack cron-form" style={{ gap: 14 }}>
        <div>
          {!job && <button type="button" className="chip chip--button" onClick={() => setPicking(true)}>Back to templates</button>}
          <h2 className="sheet__title" style={{ margin: "6px 0 0" }}>{job ? "Edit cron job" : template?.name ?? "New cron job"}</h2>
        </div>
        {template?.danger && <p className="tone-warning" style={{ margin: 0 }}><AlertTriangle size={14} aria-hidden="true" /> {template.danger}</p>}
        {!(job && isSystem(job)) && <label className="protocol__field"><span>Name</span><input className="field" value={name} maxLength={120} placeholder="What it's for" onChange={(e) => setName(e.target.value)} /></label>}
        {job && isSystem(job) && <p className="muted" style={{ margin: 0, fontSize: 13 }}>In {job.file ?? job.source}, run as {job.run_as}.</p>}
        {!job && hosts.length > 1 && <label className="protocol__field"><span>Server</span><select className="field" value={host} onChange={(e) => setHost(e.target.value)}>{hosts.map((h) => <option key={h.host} value={h.host}>{h.hostname ? `${h.hostname} (${h.host})` : h.host}</option>)}</select></label>}
        {template?.fields.map((f) => (
          <label key={f.key} className="protocol__field"><span>{f.label}</span>
            <input className="field" inputMode={f.kind === "number" ? "numeric" : f.kind === "url" ? "url" : undefined} autoCapitalize="off" autoCorrect="off" spellCheck={false} placeholder={f.placeholder}
              value={values[f.key] ?? ""} onChange={(e) => setValues({ ...values, [f.key]: e.target.value })} />
            {f.help && <small>{f.help}</small>}</label>
        ))}
        {template
          ? <div className="stack" style={{ gap: 6 }}><code className="cron-command" aria-label="The command">{command}</code>
              <button type="button" className="chip chip--button" style={{ alignSelf: "flex-start" }} disabled={problems.length > 0} onClick={() => { setTyped(base); setTemplate(null); }}>Edit the command myself</button></div>
          : <label className="protocol__field"><span>Command</span><textarea className="field cron-mono" rows={3} autoCapitalize="off" autoCorrect="off" spellCheck={false} placeholder="sh $HOME/scripts/backup.sh" value={typed} onChange={(e) => setTyped(e.target.value.replace(/[\r\n]+/g, " "))} />
              {/(^|[^\\])%/.test(typed) && <button type="button" className="chip chip--button" style={{ justifySelf: "start" }} onClick={() => setTyped(typed.replace(/(^|[^\\])%/g, "$1\\%").replace(/(^|[^\\])%/g, "$1\\%"))}>Fix the % signs</button>}</label>}
        <WhenPicker w={w} set={setW} />
        <div className="cron-preview" role="status" aria-label="When it runs">
          {look?.error ? <p className="tone-warning" style={{ margin: 0 }}>{look.error}</p>
            : p && !p.valid ? <p className="tone-warning" style={{ margin: 0 }}>{p.error}</p>
            : p ? <><strong>{p.description}</strong>{p.next_runs.length > 0 && <span className="muted">Next: {p.next_runs.map(when).join(" · ")}</span>}{p.advice.map((a) => <span key={a} className="tone-warning">{a}</span>)}</>
            : <span className="muted">Working it out…</span>}
        </div>
        {!job && <Switch label="Tell me if it fails" about="SirisAI notes how each run went, and tells you when one fails." on={watch} set={setWatch} />}
        {!job && <Switch label="Keep a log" about="Saves what it says to a file in the home folder." on={log} set={setLog} />}
        {problems.length > 0 && <p className="muted" style={{ margin: 0, fontSize: 13 }}>{problems[0]}.</p>}
        <CodeBox code={c.code} setCode={c.setCode} />
        {c.error && <p className="tone-warning" role="alert" style={{ margin: 0 }}>{c.error}</p>}
        <div className="row" style={{ justifyContent: "flex-end", gap: 6 }}>
          <button type="button" className="button button--small" onClick={onClose}>Cancel</button>
          <button type="submit" className="button button--small button--primary" disabled={c.busy || !ready || same || look?.for !== asked || !p?.valid || !codeReady(c.code)}>{c.busy ? "Saving…" : job ? "Save" : "Add"}</button>
        </div>
      </form>
    );
  }
  return <Sheet label={job ? "Edit cron job" : "New cron job"} onClose={onClose}>{body}</Sheet>;
}
