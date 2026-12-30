import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { Car, Fuel, Paperclip, Pencil, Receipt, Settings2, Trash2, Wallet, Wrench } from "lucide-react";
import { useResource } from "../api/resource";
import { car, type CarDue, type CarFill, type CarPage, type CarSettings, type CarWorkKind, type DueState } from "../api/pages";
import { renewals } from "../api/renewals";
import { carTax, tax } from "../api/tax";
import { DecimalInput } from "../components/DecimalInput";
import { FillForm } from "../components/FillForm";
import { Glass } from "../components/Glass";
import { List } from "../components/List";
import { PageHead } from "../components/PageHead";
import { ReceiptSheet } from "../components/ReceiptSheet";
import { undoable } from "../components/Undo";
import { dollars, todayIso } from "./Costs";

/** The car (12.66): what's due, fuel use, and what it costs, on top of the logbook in Tax. */

const km = (n: number) => `${Math.round(n).toLocaleString()} km`;
const day = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
const TONE: Record<DueState, string> = { fine: "tone-good", soon: "tone-warning", overdue: "tone-critical", unknown: "muted" };
const WORD: Record<DueState, string> = { fine: "Fine", soon: "Soon", overdue: "Overdue", unknown: "Not set" };

function dueText(d: CarDue): string {
  if (!d.last) return "Add the last one below to know when it's next due";
  const next = [d.on && `about ${day(d.on)}`, d.at_km != null && `at ${km(d.at_km)}`].filter(Boolean).join(" or ");
  return `${next ? `Next ${next}` : "Add its odometer reading to know when it's next due"} · last ${day(d.last)}`;
}

export function CarScreen() {
  useEffect(() => { document.title = "Car · SirisOS"; }, []);
  const res = useResource("car:now", () => car.get(), { staleMs: 60_000, persist: true });
  const c = res.data;
  const reload = () => void res.reload(true).catch(() => undefined);
  // Receipts that have come by email since are put in as this opens, as the logbook does.
  const latest = useRef(reload);
  latest.current = reload;
  useEffect(() => { void carTax.fromEmail().then((r) => { if (r.added) latest.current(); }).catch(() => undefined); }, []);
  return (
    <>
      <PageHead eyebrow={c?.odometer ? `${km(c.odometer.km)} on ${day(c.odometer.date)}` : "Servicing, fuel and costs"} title={c?.settings.name || "Car"} />
      {res.error && !c && <div className="error-banner" role="alert">{res.error}</div>}
      {!c && !res.error && <div className="skeleton" style={{ height: 260, marginTop: 16 }} />}
      {c && (
        <div className="stack" style={{ marginTop: 16 }}>
          <Due c={c} onChange={reload} />
          <FuelCard c={c} onChange={reload} />
          <Work c={c} onChange={reload} />
          <CostCard c={c} />
          <SettingsCard s={c.settings} onChange={reload} />
          <p className="muted" style={{ margin: "0 6px", fontSize: 14 }}>Trips, odometer readings, insurance and other costs are in the <Link to="/tax/car">Car logbook</Link>. What you add here goes in it too.</p>
        </div>
      )}
    </>
  );
}

function Due({ c, onChange }: { c: CarPage; onChange: () => void }) {
  const [rego, setRego] = useState("");
  const [error, setError] = useState<string | null>(null);
  const r = c.rego;
  return (
    <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="What's due">
      <header className="widget__head"><Car aria-hidden="true" /><span>What's due</span></header>
      <ul className="items items--wrap">
        {c.due.map((d) => (
          <li key={d.kind} className="item">
            <span className="item__text"><span className="item__title">{d.label}</span><span className="item__subtitle">{dueText(d)}</span></span>
            <span className={TONE[d.state]}>{WORD[d.state]}</span>
          </li>
        ))}
        <li className="item" style={{ flexWrap: "wrap" }}>
          <span className="item__text"><span className="item__title">Rego</span><span className="item__subtitle">{r ? `${r.days_left < 0 ? "Expired" : "Expires"} ${day(r.expires)}` : "Add when it expires and Renewals reminds you 60, 30 and 7 days before"}</span></span>
          {r ? <span className={TONE[r.state]}>{WORD[r.state]}</span> : (
            <form className="row" style={{ gap: 6, flexBasis: "100%" }} onSubmit={(e) => { e.preventDefault(); setError(null); renewals.add({ name: "Car rego", kind: "rego", expires: rego }).then(onChange, (x: unknown) => setError(x instanceof Error ? x.message : "Couldn't save it.")); }}>
              <input className="field" type="date" aria-label="Rego expires" required value={rego} onChange={(e) => setRego(e.target.value)} />
              <button type="submit" className="button button--small" disabled={!rego}>Add</button>
            </form>
          )}
        </li>
      </ul>
      {error && <p role="alert" className="tone-critical" style={{ margin: 0 }}>{error}</p>}
      {c.km_a_year != null && <p className="muted" style={{ margin: 0, fontSize: 13 }}>You're driving about {km(c.km_a_year)} a year, which is what the dates go by.</p>}
    </Glass>
  );
}

/** Saves, clears and says what went wrong, for the two forms. */
function useSave(onChange: () => void) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const save = async (run: () => Promise<unknown>, after: () => void) => {
    setBusy(true); setError(null);
    try { await run(); after(); onChange(); } catch (e) { setError(e instanceof Error ? e.message : "Couldn't save it."); } finally { setBusy(false); }
  };
  return { busy, error, save };
}

type Seen = { id: number; name: string };

/** A row's words: with a Receipt button when it has one (tapping the words opens it too), plain text when it doesn't. */
function RowText({ doc, name, on, open, children }: { doc?: number; name: string; on: string; open: (s: Seen) => void; children: ReactNode }) {
  if (!doc) return <span className="item__text">{children}</span>;
  const see = () => open({ id: doc, name });
  return (
    <span className="item__text">
      <button type="button" className="item__open" style={{ display: "block" }} aria-haspopup="dialog" onClick={see}>{children}</button>
      <button type="button" className="chip chip--button" style={{ marginTop: 6 }} aria-label={`Receipt for ${name}, ${on}`} onClick={see}><Receipt size={13} aria-hidden="true" /> Receipt</button>
    </span>
  );
}

function FuelCard({ c, onChange }: { c: CarPage; onChange: () => void }) {
  const [open, setOpen] = useState<string | null>(null);   // "new", or the one being changed
  const [gone, setGone] = useState<string[]>([]);
  const [seen, setSeen] = useState<Seen | null>(null);
  const { busy, error, save } = useSave(onChange);
  const fills = c.fuel.fills.filter((x) => !gone.includes(x.id));
  const spare = fills.filter((x) => x.doc_id && x.litres == null && x.km == null).map((x) => ({ doc_id: x.doc_id!, date: x.date, amount: x.amount, where: x.where }));
  const done = () => { setOpen(null); onChange(); };
  const title = (x: CarFill) => [x.litres != null && `${x.litres} L`, x.amount != null && `$${x.amount.toFixed(2)}`].filter(Boolean).join(" · ") || "Fuel receipt";
  return (
    <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Fuel">
      <header className="widget__head"><Fuel aria-hidden="true" /><span>Fuel</span>
        {open !== "new" && <button type="button" className="button button--small" style={{ marginLeft: "auto" }} onClick={() => setOpen("new")}>Add a fill-up</button>}
      </header>
      {c.fuel.per_100 != null
        ? <div className="trend__headline"><span className="trend__value">{c.fuel.recent_per_100} L/100 km</span><span className="muted">{c.fuel.tanks > 5 ? `the last 5 tanks · ${c.fuel.per_100} over all ${c.fuel.tanks}` : `over ${c.fuel.tanks} tank${c.fuel.tanks === 1 ? "" : "s"}`}</span></div>
        : <p className="muted" style={{ margin: 0, fontSize: 14 }}>Two full tanks in a row, each with its litres and odometer, and this shows how much fuel it uses. Fuel receipts from email are here too: add the km to them.</p>}
      {open === "new" && <FillForm start={todayIso()} last={c.odometer?.km} spare={spare} onSaved={done} onCancel={() => setOpen(null)} />}
      {error && <p role="alert" className="tone-critical" style={{ margin: 0 }}>{error}</p>}
      <List className="items items--wrap">
        {fills.map((x) => open === x.id
          ? <li key={x.id} style={{ padding: "8px 0" }}><FillForm fill={x} start={x.date} last={c.odometer?.km} spare={spare.filter((r) => r.doc_id !== x.doc_id)} onSaved={done} onCancel={() => setOpen(null)} /></li>
          : (
          <li key={x.id} className="item">
            <span className="item__text">
              <span className="item__title" style={{ display: "block" }}>{title(x)}</span>
              <span className="item__subtitle">{[day(x.date), x.where, x.price && `$${x.price.toFixed(2)}/L`, x.km && km(x.km), !x.full && "not full"].filter(Boolean).join(" · ")}</span>
              <span className="row" style={{ gap: 6, marginTop: 6, flexWrap: "wrap" }}>
                {x.doc_id && <button type="button" className="chip chip--button" aria-label={`Receipt for ${x.where || "Fuel"}, ${day(x.date)}`} onClick={() => setSeen({ id: x.doc_id!, name: x.where || "Fuel" })}><Receipt size={13} aria-hidden="true" /> Receipt</button>}
                <button type="button" className="chip chip--button" aria-label={`${x.km == null ? "Add km to" : "Change"} the fill-up on ${day(x.date)}`} onClick={() => setOpen(x.id)}><Pencil size={13} aria-hidden="true" /> {x.km == null ? "Add km" : "Change"}</button>
                {x.maybe && <button type="button" className="chip chip--button tone-warning" disabled={busy} aria-label={`Add its receipt: ${x.maybe.vendor}, ${day(x.maybe.date)}`}
                  onClick={() => void save(() => tax.settle(x.id, x.maybe!.id, true), () => undefined)}><Paperclip size={13} aria-hidden="true" /> Its receipt came in: add it</button>}
              </span>
            </span>
            {x.per_100 != null && <span>{x.per_100} L/100</span>}
            <button type="button" className="icon-link" aria-label={`Remove the fill-up on ${day(x.date)}`} onClick={() => { setGone((g) => [...g, x.id]); undoable({ text: "Removed the fill-up", run: async () => { await car.removeFill(x.id); onChange(); }, restore: () => setGone((g) => g.filter((i) => i !== x.id)) }); }}><Trash2 size={16} aria-hidden="true" /></button>
          </li>
        ))}
      </List>
      {seen && <ReceiptSheet id={seen.id} name={seen.name} onClose={() => setSeen(null)} />}
    </Glass>
  );
}

function Work({ c, onChange }: { c: CarPage; onChange: () => void }) {
  const blank = { date: todayIso(), kind: "service" as CarWorkKind, km: null as number | null, amount: null as number | null, what: "", where: "" };
  const [open, setOpen] = useState(false);
  const [f, setF] = useState(blank);
  const [gone, setGone] = useState<string[]>([]);
  const [seen, setSeen] = useState<Seen | null>(null);
  const { busy, error, save } = useSave(onChange);
  return (
    <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Servicing and tyres">
      <header className="widget__head"><Wrench aria-hidden="true" /><span>Servicing and tyres</span>
        {!open && <button type="button" className="button button--small" style={{ marginLeft: "auto" }} onClick={() => setOpen(true)}>Add work done</button>}
      </header>
      {open && (
        <form className="stack" style={{ gap: 8 }} aria-label="Add work done" onSubmit={(e) => { e.preventDefault(); void save(() => car.work(f), () => { setF(blank); setOpen(false); }); }}>
          <div className="form-grid">
            <label className="form-field">What<select className="field" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value as CarWorkKind })}>{c.kinds.map((k) => <option key={k.id} value={k.id}>{k.label}</option>)}</select></label>
            <label className="form-field">Date<input className="field" type="date" value={f.date} onChange={(e) => setF({ ...f, date: e.target.value })} /></label>
            <label className="form-field">Odometer (km)<DecimalInput className="field" value={f.km} onValue={(v) => setF({ ...f, km: v })} /></label>
            <label className="form-field">Cost ($)<DecimalInput className="field" value={f.amount} onValue={(amount) => setF({ ...f, amount })} /></label>
            <label className="form-field">Who did it<input className="field" value={f.where} maxLength={120} onChange={(e) => setF({ ...f, where: e.target.value })} /></label>
            <label className="form-field">Notes<input className="field" value={f.what} maxLength={300} placeholder="Oil, filters, front pads" onChange={(e) => setF({ ...f, what: e.target.value })} /></label>
          </div>
          <p className="muted" style={{ margin: 0, fontSize: 13 }}>Leave the cost empty if its receipt is already in the logbook.</p>
          {error && <p role="alert" className="tone-critical" style={{ margin: 0 }}>{error}</p>}
          <div className="row" style={{ gap: 8 }}>
            <button type="submit" className="button button--small button--primary" disabled={busy || !f.date}>{busy ? "Saving…" : "Save"}</button>
            <button type="button" className="button button--small" onClick={() => setOpen(false)}>Cancel</button>
          </div>
        </form>
      )}
      {c.work.length === 0 && !open && <p className="muted" style={{ margin: 0, fontSize: 14 }}>Nothing yet. Start with the last service and the last set of tyres.</p>}
      <List className="items items--wrap">
        {c.work.filter((w) => !gone.includes(w.id)).map((w) => (
          <li key={w.id} className="item">
            <RowText doc={w.doc_id} name={w.where || w.label} on={day(w.date)} open={setSeen}><span className="item__title" style={{ display: "block" }}>{w.label}{w.what ? `: ${w.what}` : ""}</span>
              <span className="item__subtitle">{[day(w.date), w.km ? km(w.km) : "", w.where].filter(Boolean).join(" · ")}</span></RowText>
            {w.amount != null && <span>{dollars(w.amount)}</span>}
            <button type="button" className="icon-link" aria-label={`Remove ${w.label} on ${day(w.date)}`} onClick={() => { setGone((g) => [...g, w.id]); undoable({ text: `Removed ${w.label.toLowerCase()}`, run: async () => { await car.removeWork(w.id); onChange(); }, restore: () => setGone((g) => g.filter((i) => i !== w.id)) }); }}><Trash2 size={16} aria-hidden="true" /></button>
          </li>
        ))}
      </List>
      {seen && <ReceiptSheet id={seen.id} name={seen.name} onClose={() => setSeen(null)} />}
    </Glass>
  );
}

function CostCard({ c }: { c: CarPage }) {
  const l = c.costs.last_12;
  return (
    <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="What it costs">
      <header className="widget__head"><Wallet aria-hidden="true" /><span>What it costs</span></header>
      <div className="trend__headline"><span className="trend__value">{dollars(l.total)}</span><span className="muted">in the last 12 months{l.cents_km != null ? ` · ${l.cents_km}c a km` : ""}</span></div>
      {l.by_kind.length > 0 && <List className="budget-split__lines" aria-label="By kind">{l.by_kind.map((k) => <li key={k.kind}><span>{k.label}</span><span>{dollars(k.amount)}</span></li>)}</List>}
      {c.costs.years.some((y) => y.total) && (
        <List className="items items--wrap" aria-label="Each year">
          {c.costs.years.filter((y) => y.total || y.km).map((y) => (
            <li key={y.year} className="item"><span className="item__text"><span className="item__title">{y.year}{String(y.year) === c.today.slice(0, 4) ? " so far" : ""}</span><span className="item__subtitle">{y.km ? km(y.km) : "No odometer readings"}{y.cents_km != null ? ` · ${y.cents_km}c a km` : ""}</span></span><span>{dollars(y.total)}</span></li>
          ))}
        </List>
      )}
      <p className="muted" style={{ margin: 0, fontSize: 13 }}>From the receipts and regular costs in the Car logbook. It leaves out what the car has lost in value.</p>
    </Glass>
  );
}

function SettingsCard({ s, onChange }: { s: CarSettings; onChange: () => void }) {
  const [f, setF] = useState(s);
  useEffect(() => setF(s), [s]);
  const { busy, error, save } = useSave(onChange);
  const number = (key: "service_km" | "service_months" | "rotate_km" | "tyre_km", label: string) => (
    <label className="form-field">{label}<DecimalInput className="field" value={f[key]} onValue={(v) => setF({ ...f, [key]: v ?? 0 })} /></label>
  );
  return (
    <details className="widget glass" style={{ minHeight: 0 }}>
      <summary className="row" style={{ gap: 8 }}><Settings2 size={16} aria-hidden="true" /> Your car and how often things are due</summary>
      <form className="stack" style={{ gap: 8, marginTop: 10 }} aria-label="Car settings" onSubmit={(e) => { e.preventDefault(); void save(() => car.settings({ ...f, service_km: Math.round(f.service_km), service_months: Math.round(f.service_months), rotate_km: Math.round(f.rotate_km), tyre_km: Math.round(f.tyre_km) }), () => undefined); }}>
        <div className="form-grid">
          <label className="form-field">Name<input className="field" value={f.name} maxLength={80} placeholder="Make and model" onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
          {number("service_km", "Service every (km)")}
          {number("service_months", "or every (months)")}
          {number("rotate_km", "Rotate tyres every (km)")}
          {number("tyre_km", "New tyres every (km)")}
        </div>
        <p className="muted" style={{ margin: 0, fontSize: 13 }}>Your logbook or handbook says how often it needs servicing. The tyre figures are only a rough guide: check the tread.</p>
        {error && <p role="alert" className="tone-critical" style={{ margin: 0 }}>{error}</p>}
        <button type="submit" className="button button--small button--primary" style={{ alignSelf: "flex-start" }} disabled={busy}>{busy ? "Saving…" : "Save"}</button>
      </form>
    </details>
  );
}
