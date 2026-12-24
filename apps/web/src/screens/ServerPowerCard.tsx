import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { CheckCircle2, Power } from "lucide-react";
import { isUnlocked } from "../api/cron";
import { ago } from "../api/jobs";
import { power, type PowerAction, type PowerServer } from "../api/serverPower";
import { useResource } from "../api/resource";
import { Glass } from "../components/Glass";
import { List } from "../components/List";
import { Sheet } from "../components/Sheet";
import { CodeBox, codeReady } from "./Cron";

const WORDS: Record<PowerAction, { button: string; title: (n: string) => string; about: string }> = {
  reboot: { button: "Restart", title: (n) => `Restart ${n}?`, about: "Everything on it stops for a few minutes. If SirisOS runs on it, this page goes too, until it's back." },
  shutdown: { button: "Shut down", title: (n) => `Shut down ${n}?`, about: "It stays off until someone turns it on. If SirisOS runs on it, you can't turn it back on from here." },
  wake: { button: "Wake", title: (n) => `Wake ${n}?`, about: "Sends the Wake-on-LAN signal. It has to be switched on in that machine's BIOS." },
};

/** Restart, shut down or wake a server (NEXT_VERSION). Each one asks, and needs a 2FA code. */
export function ServerPowerCard() {
  const res = useResource("server-power", () => power.get(), { staleMs: 60_000 });
  const [asking, setAsking] = useState<{ server: PowerServer; action: PowerAction } | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const d = res.data;
  if (!d?.available) return null;
  return (
    <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Server power">
      <header className="widget__head"><Power aria-hidden="true" /><span>Server power</span></header>
      {note && <p role="status" style={{ margin: 0 }}><CheckCircle2 size={15} className="job--ok" aria-hidden="true" /> {note}</p>}
      {!d.set_up && <p className="muted" style={{ margin: 0, fontSize: 14 }}>No servers yet. In SirisAI's settings, under Servers, add each one as name=user@address. Its account needs to be allowed to restart it without a password.</p>}
      {d.set_up && !d.two_factor && <p className="muted" style={{ margin: 0, fontSize: 14 }}>To use these, <Link to="/terminal">set up 2FA on the Terminal page</Link> first.</p>}
      {d.servers.length > 0 && (
        <List className="items" aria-label="Servers">
          {d.servers.map((s) => (
            <li key={s.name} className="item" style={{ flexWrap: "wrap" }}>
              <span className="item__text"><span className="item__title">{s.name}</span>
                <span className={`item__subtitle ${s.up ? "" : "tone-warning"}`}>{s.up ? "On" : `Not answering${s.last_ok ? ` · last seen ${ago(s.last_ok)}` : ""}`}</span></span>
              {d.two_factor && s.actions.map((a) => (
                <button key={a} type="button" className={`button button--small ${a === "shutdown" ? "button--danger" : ""}`} aria-label={`${WORDS[a].button} ${s.name}`}
                  onClick={() => { setNote(null); setAsking({ server: s, action: a }); }}>{WORDS[a].button}</button>
              ))}
            </li>
          ))}
        </List>
      )}
      {asking && <PowerSheet {...asking} onClose={() => setAsking(null)} onDone={(text) => { setAsking(null); setNote(text); void res.reload(true); }} />}
    </Glass>
  );
}

function PowerSheet({ server, action, onClose, onDone }: { server: PowerServer; action: PowerAction; onClose: () => void; onDone: (text: string) => void }) {
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const w = WORDS[action];
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try { onDone((await power.act(server.name, action, code)).message); } catch (err) { setError(err instanceof Error ? err.message.replace(/^locked: e/, "E") : "That didn't work."); setCode(""); setBusy(false); }
  };
  return (
    <Sheet label={w.title(server.name)} onClose={onClose}>
      <form onSubmit={(e) => void submit(e)} className="stack" style={{ gap: 12 }}>
        <h2 className="sheet__title">{w.title(server.name)}</h2>
        <p className="muted" style={{ margin: 0, fontSize: 14 }}>{w.about}</p>
        <CodeBox code={code} setCode={setCode} />
        {error && <p className="tone-warning" role="alert" style={{ margin: 0 }}>{error}</p>}
        <div className="row" style={{ justifyContent: "flex-end", gap: 6 }}>
          <button type="button" className="button button--small" onClick={onClose}>Cancel</button>
          <button type="submit" className={`button button--small ${action === "shutdown" ? "button--danger" : "button--primary"}`} disabled={busy || !(isUnlocked() || codeReady(code))}>{busy ? "Asking…" : w.button}</button>
        </div>
      </form>
    </Sheet>
  );
}
