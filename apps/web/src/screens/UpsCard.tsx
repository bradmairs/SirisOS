import { useState, type FormEvent } from "react";
import { BatteryCharging, PlugZap } from "lucide-react";
import { ago } from "../api/jobs";
import { useResource } from "../api/resource";
import { ups, type PowerCut, type Ups, type UpsNow } from "../api/ups";
import { Glass } from "../components/Glass";
import { List } from "../components/List";
import { UpsShutdown } from "./UpsShutdown";

const long = (m: number) => (m < 60 ? `${m} min` : `${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60} min` : ""}`);
const day = (iso: string) => new Date(iso).toLocaleString(undefined, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
const fail = (err: unknown) => (err instanceof Error ? err.message : "That didn't work.");

/** The UPS (12.84.0): mains or battery, how long it would last, who shuts down with it, and the last power cuts. */
export function UpsCard() {
  const res = useResource("ups", () => ups.get(), { refreshMs: 30_000, staleMs: 15_000 });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const d = res.data;
  if (!d) return null;
  const run = async (what: () => Promise<Ups>) => {
    setBusy(true);
    setError(null);
    try { await what(); await res.reload(true); } catch (err) { setError(fail(err)); } finally { setBusy(false); }
  };
  const cut = d.cut ?? null;
  const [label, tone] = !d.set_up ? [null, ""] : !d.answering ? [d.error ? "Not answering" : "Checking", d.error ? "down" : "degraded"]
    : cut || d.now?.state === "battery" ? ["On battery", "down"] : d.now?.state === "mains" ? ["On mains", "ok"] : ["Off", "degraded"];
  return (
    <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="UPS">
      <header className="widget__head"><BatteryCharging aria-hidden="true" /><span>UPS</span>
        {label && <span className={`chip status-chip status-chip--${tone}`} style={{ marginLeft: "auto" }}>{label}</span>}</header>
      {d.set_up ? <Watching d={d} now={d.now ?? null} /> : <Connect busy={busy} onConnect={(host) => run(() => ups.connect(host))} />}
      {error && <p className="tone-warning" role="alert" style={{ margin: 0 }}>{error}</p>}
      {d.set_up && <UpsShutdown />}
      <Cuts cuts={d.cuts} watching={d.set_up} />
      {d.set_up && (
        <div className="row" style={{ justifyContent: "flex-end" }}>
          <button type="button" className="button button--small" disabled={busy}
            onClick={() => { if (window.confirm("Stop watching the UPS? You won't be told about power cuts. The ones so far are kept.")) void run(ups.disconnect); }}>Stop watching</button>
        </div>
      )}
    </Glass>
  );
}

function Watching({ d, now }: { d: Ups; now: UpsNow | null }) {
  const others = d.listening?.filter((l) => l !== d.host) ?? [];
  return (
    <>
      {d.cut && <p className="tone-warning" role="status" style={{ margin: 0 }}><PlugZap size={15} aria-hidden="true" /> The power went out {long(d.cut.minutes)} ago.{now?.low ? " The battery is nearly out." : ""}</p>}
      {d.error && <p className="tone-warning" style={{ margin: 0, fontSize: 14 }}>{d.error}{d.at ? ` Last heard from ${ago(d.at)}.` : ""}</p>}
      {now && (
        <>
          <div className="metrics">
            <div><div className="metric__value">{now.charge == null ? "–" : `${now.charge}%`}</div><div className="metric__label">{now.charging ? "Charging" : "Charge"}</div></div>
            <div><div className="metric__value">{now.minutes_left == null ? "–" : long(now.minutes_left)}</div><div className="metric__label">{d.cut ? "Left" : "Would last"}</div></div>
            <div><div className="metric__value">{now.watts != null ? `${now.watts} W` : now.load != null ? `${now.load}%` : "–"}</div><div className="metric__label">{now.watts != null && now.load != null ? `Load, ${now.load}%` : "Load"}</div></div>
          </div>
          {now.replace_battery && <p className="tone-warning" style={{ margin: 0, fontSize: 14 }}>It says its battery needs replacing.</p>}
          {now.overloaded && <p className="tone-warning" style={{ margin: 0, fontSize: 14 }}>There's more plugged into it than it can carry.</p>}
          <p className="muted" style={{ margin: 0, fontSize: 13 }}>{now.model}, plugged into {d.host}{now.volts != null ? `. ${now.volts} volts in` : ""}.</p>
        </>
      )}
      {d.listening && <p className="muted" style={{ margin: 0, fontSize: 13 }}>{others.length ? `Listening for its low battery warning: ${others.join(", ")}.` : `Only ${d.host} is listening to it. Other machines on this UPS won't shut down by themselves until they're set up to.`}</p>}
    </>
  );
}

function Connect({ busy, onConnect }: { busy: boolean; onConnect: (host: string) => void }) {
  const [host, setHost] = useState("");
  const submit = (e: FormEvent) => { e.preventDefault(); if (host.trim()) onConnect(host.trim()); };
  return (
    <form onSubmit={submit} className="stack" style={{ gap: 10 }}>
      <p className="muted" style={{ margin: 0, fontSize: 14 }}>Be told about power cuts, and see how long the battery would last. Type the address of the NAS or computer the UPS is plugged into. It needs to be sharing the UPS on your network.</p>
      <div className="row" style={{ gap: 6 }}>
        <input className="field" aria-label="Address" placeholder="192.0.2.10" autoCapitalize="off" autoCorrect="off" spellCheck={false} maxLength={253} value={host} onChange={(e) => setHost(e.target.value)} />
        <button type="submit" className="button button--primary button--small" disabled={busy || !host.trim()}>{busy ? "Looking…" : "Connect"}</button>
      </div>
    </form>
  );
}

function Cuts({ cuts, watching }: { cuts: PowerCut[]; watching: boolean }) {
  const [all, setAll] = useState(false);
  if (!cuts.length) return watching ? <p className="muted" style={{ margin: 0, fontSize: 13 }}>No power cuts since SirisOS started watching.</p> : null;
  return (
    <>
      <List className="items" aria-label="Power cuts">
        {cuts.slice(0, all ? undefined : 3).map((c) => (
          <li key={c.start} className="item"><span className="item__text"><span className="item__title">{day(c.start)}</span>
            <span className="item__subtitle">Out for {long(c.minutes)}{c.charge != null ? `, battery down to ${c.charge}%` : ""}</span></span></li>
        ))}
      </List>
      {cuts.length > 3 && !all && <button type="button" className="button button--small" onClick={() => setAll(true)}>Show all {cuts.length}</button>}
    </>
  );
}
