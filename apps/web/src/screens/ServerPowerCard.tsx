import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { CheckCircle2, Clock, Download, Power, RefreshCw, RotateCw, Sun, type LucideIcon } from "lucide-react";
import { isUnlocked } from "../api/cron";
import { ago } from "../api/jobs";
import { power, type PowerAction, type PowerServer } from "../api/serverPower";
import { useResource } from "../api/resource";
import { Glass } from "../components/Glass";
import { List } from "../components/List";
import { Sheet } from "../components/Sheet";
import { CodeBox, codeReady } from "./Cron";

const WORDS: Record<PowerAction, { button: string; short: string; Icon: LucideIcon; title: (n: string) => string; about: string }> = {
  reboot: { button: "Restart", short: "Restart", Icon: RotateCw, title: (n) => `Restart ${n}?`, about: "Everything on it stops for a few minutes. If SirisOS runs on it, this page goes too, until it's back." },
  shutdown: { button: "Shut down", short: "Shut down", Icon: Power, title: (n) => `Shut down ${n}?`, about: "It stays off until someone turns it on. If SirisOS runs on it, you can't turn it back on from here." },
  wake: { button: "Wake", short: "Wake", Icon: Sun, title: (n) => `Wake ${n}?`, about: "Sends the Wake-on-LAN signal. It has to be switched on in that machine's BIOS." },
  updates: { button: "Install updates", short: "Update", Icon: Download, title: (n) => `Install ${n}'s updates?`, about: "Every update that's waiting, in the background. You'll be told if it needs a restart afterwards." },
  service: { button: "Restart service", short: "Service", Icon: RefreshCw, title: (n) => `Restart a service on ${n}`, about: "Only that service stops, usually for a few seconds." },
  cancel: { button: "Cancel it", short: "Cancel", Icon: Clock, title: (n) => `Keep ${n} on?`, about: "Cancels the restart or shutdown that's waiting." },
};
const LATER = [0, 5, 15, 30, 60];

/** Quick buttons for each server: restart, shut down, wake, install updates, restart a service. Each one asks, and needs a 2FA
 * code. On Status it also says when a restart is waiting, and can cancel it. */
export function ServerPowerCard({ home = false }: { home?: boolean }) {
  const res = useResource("server-power", () => power.get(), { staleMs: 60_000 });
  const [asking, setAsking] = useState<{ server: PowerServer; action: PowerAction } | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const d = res.data;
  if (!d?.available || (home && (!d.set_up || !d.two_factor))) return null;
  const ask = (server: PowerServer, action: PowerAction) => { setNote(null); setAsking({ server, action }); };
  return (
    <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Server buttons">
      <header className="widget__head"><Power aria-hidden="true" /><span>Server buttons</span></header>
      {note && <p role="status" style={{ margin: 0 }}><CheckCircle2 size={15} className="job--ok" aria-hidden="true" /> {note}</p>}
      {!d.set_up && <p className="muted" style={{ margin: 0, fontSize: 14 }}>No servers yet. In SirisAI's settings, under Servers, add each one as name=user@address.</p>}
      {d.set_up && !d.two_factor && <p className="muted" style={{ margin: 0, fontSize: 14 }}>To use these, <Link to="/terminal">set up 2FA on the Terminal page</Link> first.</p>}
      {d.servers.length > 0 && (
        <List className="items" aria-label="Servers">
          {d.servers.map((s) => (
            <li key={s.name} className="item server-buttons">
              <span className="item__text"><span className="item__title">{s.name}</span>
                <span className={`item__subtitle ${s.up ? "" : "tone-warning"}`}>{s.up ? "On" : `Not answering${s.last_ok ? ` · last seen ${ago(s.last_ok)}` : ""}`}</span></span>
              {d.two_factor && s.actions.length > 0 && (
                <span className="server-buttons__row">
                  {s.actions.map((a) => {
                    const { Icon, short, button } = WORDS[a];
                    return (
                      <button key={a} type="button" className={`server-buttons__button ${a === "shutdown" ? "server-buttons__button--danger" : ""}`} aria-label={a === "service" ? `Restart a service on ${s.name}` : `${button} ${a === "updates" ? "on " : ""}${s.name}`}
                        onClick={() => ask(s, a)}><Icon size={18} aria-hidden="true" /><span>{short}</span></button>
                    );
                  })}
                </span>
              )}
              {!home && d.two_factor && s.up && <Waiting server={s} onCancel={() => ask(s, "cancel")} />}
            </li>
          ))}
        </List>
      )}
      {asking && <PowerSheet {...asking} onClose={() => setAsking(null)} onDone={(text) => { setAsking(null); setNote(text); void res.reload(true); }} />}
    </Glass>
  );
}

const controlsKey = (name: string) => `server-controls:${name}`;

/** A restart or shutdown that's set for later on this server, with a way out. */
function Waiting({ server, onCancel }: { server: PowerServer; onCancel: () => void }) {
  const pending = useResource(controlsKey(server.name), () => power.controls(server.name), { staleMs: 60_000 }).data?.pending;
  if (!pending) return null;
  return (
    <span className="server-buttons__waiting tone-warning"><Clock size={14} aria-hidden="true" /> {pending.action === "reboot" ? "Restarts" : "Shuts down"} at {new Date(pending.at).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" })}
      <button type="button" className="button button--small" aria-label={`Cancel it on ${server.name}`} onClick={onCancel}>Cancel it</button></span>
  );
}

function PowerSheet({ server, action, onClose, onDone }: { server: PowerServer; action: PowerAction; onClose: () => void; onDone: (text: string) => void }) {
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [later, setLater] = useState(0);
  const [service, setService] = useState("");
  const w = WORDS[action];
  const controls = useResource(controlsKey(server.name), () => power.controls(server.name), { staleMs: 60_000, enabled: action === "service" });
  const services = controls.data?.services ?? [];
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    const more = action === "service" ? { service } : later ? { delay_minutes: later } : {};
    try {
      const { message } = await power.act(server.name, action, code, more);
      void controls.reload?.(true);
      onDone(message);
    } catch (err) { setError(err instanceof Error ? err.message.replace(/^locked: e/, "E") : "That didn't work."); setCode(""); setBusy(false); }
  };
  return (
    <Sheet label={w.title(server.name)} onClose={onClose}>
      <form onSubmit={(e) => void submit(e)} className="stack" style={{ gap: 12 }}>
        <h2 className="sheet__title">{w.title(server.name)}</h2>
        <p className="muted" style={{ margin: 0, fontSize: 14 }}>{w.about}</p>
        {(action === "reboot" || action === "shutdown") && (
          <label className="protocol__field"><span>When</span>
            <select className="field" value={later} onChange={(e) => setLater(Number(e.target.value))}>
              {LATER.map((m) => <option key={m} value={m}>{m === 0 ? "Now" : m === 60 ? "In an hour" : `In ${m} minutes`}</option>)}
            </select></label>
        )}
        {action === "service" && (services.length > 0 ? (
          <label className="protocol__field"><span>Service</span>
            <select className="field" value={service} onChange={(e) => setService(e.target.value)}>
              <option value="">Choose one…</option>
              {services.map((x) => <option key={x.unit} value={x.unit}>{x.name}{x.failed ? " (failed)" : ""}</option>)}
            </select>
            {service && <small>{services.find((x) => x.unit === service)?.description}</small>}</label>
        ) : <p className="muted" role="status" style={{ margin: 0 }}>{controls.data || controls.error ? `Couldn't read ${server.name}'s services. SirisAI may need an update.` : "Reading its services…"}</p>)}
        <CodeBox code={code} setCode={setCode} />
        {error && <p className="tone-warning" role="alert" style={{ margin: 0, overflowWrap: "anywhere" }}>{error}</p>}
        <div className="row" style={{ justifyContent: "flex-end", gap: 6 }}>
          <button type="button" className="button button--small" onClick={onClose}>Close</button>
          <button type="submit" className={`button button--small ${action === "shutdown" ? "button--danger" : "button--primary"}`} disabled={busy || !(isUnlocked() || codeReady(code)) || (action === "service" && !service)}>{busy ? "Asking…" : w.button}</button>
        </div>
      </form>
    </Sheet>
  );
}
