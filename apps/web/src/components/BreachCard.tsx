import { List } from "./List";
import { useEffect, useRef, useState } from "react";
import { ShieldAlert, X } from "lucide-react";
import { breachWatch } from "../api/everyday";
import { refreshResource, useResource } from "../api/resource";
import { Glass } from "./Glass";

/** 12.18: a weekly look for your email addresses in new data breaches: which site, what leaked, what to change. */
export function BreachCard() {
  const res = useResource("breach-watch", () => breachWatch.get(), { staleMs: 60_000 });
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const ref = useRef<HTMLElement>(null);
  const data = res.data;
  useEffect(() => {
    if (new URLSearchParams(window.location.search).get("view") === "breaches" && data) ref.current?.scrollIntoView?.({ block: "start" });
  }, [data]);
  const run = async (fn: () => Promise<{ new?: number }>, done?: (r: { new?: number }) => string) => {
    setBusy(true); setMsg(null);
    try { const r = await fn(); if (done) setMsg(done(r)); refreshResource("breach-watch"); }
    catch (e) { setMsg(e instanceof Error ? e.message : "That didn't work."); } finally { setBusy(false); }
  };
  return (
    <Glass as="section" ref={ref} className="widget" style={{ minHeight: 0 }} aria-label="Data breach watch">
      <header className="widget__head"><ShieldAlert aria-hidden="true" /><span>Data breach watch</span>
        {data && <span className="widget__source">{data.service}</span>}</header>
      {data?.emails.map((e) => (
        <div key={e.email} className="stack" style={{ gap: 6 }}>
          <div className="row" style={{ gap: 6, justifyContent: "space-between" }}>
            <strong style={{ overflowWrap: "anywhere" }}>{e.email}</strong>
            {!e.from_settings && <button type="button" className="icon-link" aria-label={`Stop watching ${e.email}`} onClick={() => run(() => breachWatch.remove(e.email))}><X size={15} aria-hidden="true" /></button>}
          </div>
          {e.error && <p className="tone-warning" style={{ margin: 0, fontSize: 13 }}>{e.error}</p>}
          {!e.checked ? <p className="muted" style={{ margin: 0, fontSize: 13 }}>Not checked yet.</p>
            : e.breaches.length === 0 ? <p className="tone-good" style={{ margin: 0, fontSize: 13 }}>In no known breaches.</p> : (
              <List className="everyday-list">
                {e.breaches.map((b) => (
                  <li key={b.name} className="everyday-row"><span className="everyday-row__main">
                    <strong>{b.name}</strong>{b.date ? ` (${b.date.slice(0, 4)})` : ""}{b.domain ? <span className="muted"> · {b.domain}</span> : null}
                    {b.leaked.length > 0 && <span className="item__subtitle" style={{ display: "block" }}>Leaked: {b.leaked.join(", ").toLowerCase()}</span>}
                    {b.advice.map((a) => <span key={a} style={{ display: "block", fontSize: 13 }}>{a}</span>)}
                  </span></li>
                ))}
              </List>
            )}
        </div>
      ))}
      <form className="row" style={{ gap: 6 }} onSubmit={(ev) => { ev.preventDefault(); if (email.trim()) void run(async () => { const r = await breachWatch.add(email.trim()); setEmail(""); return r; }); }}>
        <input className="field" type="email" value={email} onChange={(ev) => setEmail(ev.target.value)} placeholder="An email address to watch" aria-label="An email address to watch" />
        <button type="submit" className="button button--small" disabled={!email.trim() || busy}>Watch</button>
      </form>
      {data && data.emails.length > 0 && (
        <button type="button" className="button button--small button--primary" style={{ alignSelf: "flex-start" }} disabled={busy}
          onClick={() => run(() => breachWatch.check(), (r) => (r.new ? `${r.new} new breach${r.new === 1 ? "" : "es"}.` : "Checked: nothing new."))}>{busy ? "Checking…" : "Check now"}</button>
      )}
      {msg && <p className="muted" role="status" style={{ margin: 0, fontSize: 13 }}>{msg}</p>}
      <p className="muted" style={{ margin: 0, fontSize: 12 }}>Checked every Monday morning; a new breach is a notification. Addresses stay on your server and only go to the breach service. SIRISOS_HIBP_KEY uses Have I Been Pwned instead of XposedOrNot.</p>
    </Glass>
  );
}
