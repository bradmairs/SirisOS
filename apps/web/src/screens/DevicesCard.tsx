import { List } from "../components/List";
import { useEffect, useState } from "react";
import { Trash2, Watch } from "lucide-react";
import { devices, type PairedDevice } from "../api/devices";
import { Glass } from "../components/Glass";

/** The SirisOS iPhone and Apple Watch apps (12.21): pair one with a code, see each, unpair one. */
export function DevicesCard() {
  const [items, setItems] = useState<PairedDevice[] | null>(null);
  const [code, setCode] = useState<{ code: string; until: number } | null>(null);
  const [now, setNow] = useState(Date.now());
  const [msg, setMsg] = useState<string | null>(null);

  const refresh = () => devices.list().then((r) => setItems(r.devices)).catch(() => setMsg("Couldn't load your paired devices. Open this page again in a moment."));
  useEffect(() => { refresh(); }, []);
  useEffect(() => {
    if (!code) return;
    const t = window.setInterval(() => { setNow(Date.now()); refresh(); }, 5000);
    return () => window.clearInterval(t);
  }, [code]);
  const left = code ? Math.max(0, Math.ceil((code.until - now) / 60000)) : 0;

  async function pair() {
    setMsg(null);
    try {
      const r = await devices.pair();
      setCode({ code: r.code, until: Date.now() + r.expires_in * 1000 });
      setNow(Date.now());
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "Couldn't make a code.");
    }
  }
  async function stop() {
    setCode(null);
    await devices.stopPairing().catch(() => undefined);
  }
  async function remove(d: PairedDevice) {
    if (!window.confirm(`Unpair ${d.name}? It's signed out straight away.`)) return;
    setItems((x) => (x ?? []).filter((p) => p.id !== d.id));
    await devices.remove(d.id).catch(() => undefined);
    refresh();
  }

  return (
    <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Paired devices">
      <header className="widget__head"><Watch aria-hidden="true" /><span>iPhone and Watch apps</span></header>
      <p className="muted" style={{ margin: 0, fontSize: 13 }}>The SirisOS app signs in with its own key. Make a code here and type it into the app once; the code lasts ten minutes and works once. Unpairing a device signs it out at once.</p>
      <List className="items">
        {items?.map((d) => (
          <li key={d.id} className="item">
            <span className="item__text">
              <div className="item__title">{d.name}</div>
              <div className="item__subtitle">{d.app_version ? `app ${d.app_version} · ` : ""}paired {new Date(d.created_at).toLocaleDateString()} · {d.last_seen ? `last seen ${new Date(d.last_seen).toLocaleString()}` : "not used yet"}</div>
              {d.app_outdated && <div className="tone-warning" style={{ fontSize: 13 }}>This app is older than this SirisOS needs: update it from TestFlight.</div>}
            </span>
            <button type="button" className="icon-link" onClick={() => remove(d)} aria-label={`Unpair ${d.name}`}><Trash2 size={15} aria-hidden="true" /></button>
          </li>
        ))}
      </List>
      {code && left > 0 ? (
        <div className="stack" style={{ gap: 6 }}>
          <p style={{ margin: 0, fontSize: 28, fontWeight: 700, letterSpacing: "0.12em", fontVariantNumeric: "tabular-nums" }} aria-label="Pairing code">{code.code}</p>
          <p className="muted" style={{ margin: 0, fontSize: 13 }}>Type this into the SirisOS app, with this server's address. It stops in {left} min.</p>
          <div className="row"><button type="button" className="chip chip--button" onClick={stop}>Stop the code</button></div>
        </div>
      ) : (
        <div className="row"><button type="button" className="chip chip--button" onClick={pair}>Pair a device</button></div>
      )}
      {msg && <p className="tone-critical" role="status" style={{ margin: 0, fontSize: 13 }}>{msg}</p>}
    </Glass>
  );
}
