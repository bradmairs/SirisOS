import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { CheckCircle2 } from "lucide-react";
import { isUnlocked } from "../api/cron";
import { ago } from "../api/jobs";
import { useResource } from "../api/resource";
import { ups, type ShutdownAction, type ShutdownServer } from "../api/ups";
import { List } from "../components/List";
import { Sheet } from "../components/Sheet";
import { CodeBox, codeReady } from "./Cron";

const WORDS: Record<ShutdownAction, { title: (n: string) => string; about: string; button: string; busy: string }> = {
  setup: { title: (n) => `Shut ${n} down safely`, button: "Set it up", busy: "Setting it up…",
    about: "In a long power cut it will turn itself off before the battery runs out. SirisAI installs what it needs and connects it to the UPS. Works on Debian and Ubuntu; a NAS has its own setting for this." },
  practice: { title: (n) => `Practise on ${n}`, button: "Practise", busy: "Practising…",
    about: "It's told the power is out and does everything except the last step, so nothing is turned off. For about a minute it wouldn't notice a real power cut." },
  remove: { title: (n) => `Stop ${n} shutting itself down?`, button: "Stop it", busy: "Stopping…", about: "In a long power cut it would lose power without warning. Its settings from before go back." },
};

function status(s: ShutdownServer): [string, string] {
  if (s.has_ups) return ["The UPS is plugged into this one, so it has its own setting", ""];
  const tried = s.practice === "worked" && s.practised_at ? `practice worked ${ago(s.practised_at)}` : s.practice && s.practice !== "worked" ? `practice failed: ${s.practice}` : null;
  if (s.set_up && s.listening === false) return ["Set up, but not listening to the UPS now", "tone-warning"];
  if (s.set_up) return [`Will shut itself down · ${tried ?? "not practised yet"}`, tried?.startsWith("practice failed") ? "tone-warning" : ""];
  return s.listening ? ["Listening, set up outside SirisOS", ""] : ["Won't shut itself down in a power cut", "tone-warning"];
}

/** Which servers turn themselves off before the UPS runs out, with a practice run to prove it. */
export function UpsShutdown() {
  const res = useResource("ups:shutdown", () => ups.shutdown(), { staleMs: 60_000 });
  const [asking, setAsking] = useState<{ server: ShutdownServer; action: ShutdownAction } | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const d = res.data;
  if (!d?.available || !d.servers.length) return null;
  return (
    <>
      <p style={{ margin: 0, fontWeight: 600, fontSize: 14 }}>In a power cut</p>
      {note && <p role="status" style={{ margin: 0 }}><CheckCircle2 size={15} className="job--ok" aria-hidden="true" /> {note}</p>}
      {!d.two_factor && <p className="muted" style={{ margin: 0, fontSize: 14 }}>To set these up, <Link to="/terminal">set up 2FA on the Terminal page</Link> first.</p>}
      <List className="items" aria-label="Shutting down in a power cut">
        {d.servers.map((s) => {
          const [words, tone] = status(s);
          const ask = (action: ShutdownAction) => { setNote(null); setAsking({ server: s, action }); };
          return (
            <li key={s.name} className="item plant">
              <span className="item__text"><span className="item__title">{s.name}</span><span className={`item__subtitle career-wrap ${tone}`}>{words}</span></span>
              {d.two_factor && !s.has_ups && (
                <span className="row plant__acts">
                  {s.set_up && <button type="button" className="button button--small" aria-label={`Practise on ${s.name}`} onClick={() => ask("practice")}>Practise</button>}
                  {s.set_up ? <button type="button" className="button button--small" aria-label={`Stop ${s.name} shutting itself down`} onClick={() => ask("remove")}>Stop</button>
                    : <button type="button" className="button button--small button--primary" aria-label={`Set up ${s.name}`} onClick={() => ask("setup")}>Set up</button>}
                </span>
              )}
            </li>
          );
        })}
      </List>
      {asking && <ShutdownSheet {...asking} onClose={() => setAsking(null)} onDone={(text) => { setAsking(null); setNote(text); void res.reload(true); }} onFailed={() => void res.reload(true)} />}
    </>
  );
}

function ShutdownSheet({ server, action, onClose, onDone, onFailed }: { server: ShutdownServer; action: ShutdownAction; onClose: () => void; onDone: (text: string) => void; onFailed: () => void }) {
  const [code, setCode] = useState("");
  const [user, setUser] = useState("monuser");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const w = WORDS[action];
  const setup = action === "setup";
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true); setError(null);
    try { onDone((await ups.act(server.name, action, code, setup ? { user: user.trim(), password } : {})).message); }
    catch (err) { setError(err instanceof Error ? err.message.replace(/^locked: e/, "E") : "That didn't work."); setCode(""); setBusy(false); onFailed(); }
  };
  return (
    <Sheet label={w.title(server.name)} onClose={busy ? () => undefined : onClose}>
      <form onSubmit={(e) => void submit(e)} className="stack" style={{ gap: 12 }}>
        <h2 className="sheet__title">{w.title(server.name)}</h2>
        <p className="muted" style={{ margin: 0, fontSize: 14 }}>{w.about}</p>
        {setup && (
          <>
            <label className="protocol__field"><span>The UPS's user name</span>
              <input className="field" autoCapitalize="off" autoCorrect="off" spellCheck={false} autoComplete="off" maxLength={64} required value={user} onChange={(e) => setUser(e.target.value)} /></label>
            <label className="protocol__field"><span>The UPS's password</span>
              <input className="field" type="password" autoComplete="off" maxLength={64} required value={password} onChange={(e) => setPassword(e.target.value)} />
              <small>From the machine the UPS is plugged into, where it's shared. On a Synology it's monuser and secret, and this server's address has to be on its allowed list. It's saved only on {server.name}.</small></label>
          </>
        )}
        <CodeBox code={code} setCode={setCode} />
        {busy && <p role="status" className="muted" style={{ margin: 0 }}>This can take a few minutes.</p>}
        {error && <p className="tone-warning" role="alert" style={{ margin: 0, overflowWrap: "anywhere" }}>{error}</p>}
        <div className="row" style={{ justifyContent: "flex-end", gap: 6 }}>
          <button type="button" className="button button--small" disabled={busy} onClick={onClose}>Close</button>
          <button type="submit" className={`button button--small ${action === "remove" ? "button--danger" : "button--primary"}`} disabled={busy || !(isUnlocked() || codeReady(code)) || (setup && (!user.trim() || !password))}>{busy ? w.busy : w.button}</button>
        </div>
      </form>
    </Sheet>
  );
}
