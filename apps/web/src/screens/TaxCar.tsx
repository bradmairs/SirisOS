import { List, Rows } from "../components/List";
import { useEffect, useRef, useState } from "react";
import { NavLink } from "react-router-dom";
import { CalendarClock, Car, Check, Fuel, Gauge, History, Paperclip, Pencil, Plus, Receipt as ReceiptIcon, Route, Sparkles, Trash2, Upload } from "lucide-react";
import { useResource } from "../api/resource";
import { carTax, carYearOf, type CarReading, type CarTrip, type CarEvery, type CarExpense, type CarExpenseInput, type CarKind, type CarRegular, type CarRegularInput, type CarYear } from "../api/tax";
import { life } from "../api/life";
import { FillForm } from "../components/FillForm";
import { Glass } from "../components/Glass";
import { Priced } from "../components/Priced";
import { ReceiptSheet } from "../components/ReceiptSheet";
import { SaveButton } from "../components/SaveButton";
import { Twice } from "../components/Twice";
import { undoable } from "../components/Undo";
import { TripDays, WorkTripCard } from "./WorkTrip";

/** The car at tax time, by the ATO logbook method (12.33.0). Each work trip (to Shepparton) with its start and end
 * odometer, and the odometer now and then, give the year's work use: work km over all km driven. That share of the
 * car's running costs (fuel, servicing, parts, rego, insurance: from email by themselves, or added with a photo) is the
 * likely deduction. Each financial year is kept to look back on. */

const money = (n: number) => `$${n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const km = (n: number) => `${n.toLocaleString(undefined, { maximumFractionDigits: 1 })} km`;
const day = (iso: string) => new Date(`${iso.slice(0, 10)}T00:00:00`).toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short", year: "numeric" });
const today = () => new Date().toLocaleDateString("en-CA");
const num = (s: string) => (s.trim() === "" ? undefined : Number(s.replace(/[$,\s]/g, "")));

/** Claims and Car, the two halves of Tax. */
export function TaxTabs() {
  return (
    <div className="row career-views" role="tablist" aria-label="Tax">
      <NavLink to="/tax" end role="tab" className={({ isActive }) => `chip chip--button ${isActive ? "chip--active" : ""}`}>Claims</NavLink>
      <NavLink to="/tax/car" role="tab" className={({ isActive }) => `chip chip--button ${isActive ? "chip--active" : ""}`}>Car logbook</NavLink>
    </div>
  );
}

export function TaxCarScreen() {
  useEffect(() => { document.title = "Car logbook · SirisOS"; }, []);
  const [fy, setFy] = useState<number | undefined>(undefined);
  const res = useResource(`tax-car:${fy ?? "now"}`, () => carTax.year(fy), { staleMs: 30_000 });
  const y = res.data ? carYearOf(res.data) : undefined;  // 12.34.2: whole even when it's an older SirisOS's copy
  const reload = () => void res.reload(true);
  return (
    <>
      <header className="page-head">
        <div>
          <p className="page-head__eyebrow">Tax</p>
          <h1 className="page-head__title">Car logbook</h1>
        </div>
        {y && (
          <select className="field" style={{ width: "auto" }} aria-label="Financial year" value={y.fy} onChange={(e) => setFy(Number(e.target.value))}>
            {y.years.map((f) => <option key={f} value={f}>{`${f - 1}-${String(f).slice(-2)}`}</option>)}
          </select>
        )}
      </header>
      <TaxTabs />
      {res.error && !y && <p className="muted" role="alert">Couldn't load the car logbook: {res.error}</p>}
      {y && (
        <div className="stack" style={{ marginTop: 16 }}>
          <Summary y={y} onChange={reload} />
          <WorkTripCard always onChange={reload} />
          <LogTrip y={y} onChange={reload} />
          <TripDays />
          <Odometer y={y} onChange={reload} />
          <Twice pairs={y.twice} onChange={reload} />
          <Expenses y={y} onChange={reload} />
          <Regular y={y} onChange={reload} />
          <Trips y={y} onChange={reload} />
          <PastYears y={y} onPick={setFy} />
          <p className="muted" style={{ fontSize: 12, margin: 0 }}>
            The ATO's logbook method: a record-keeper, not tax advice. Keep the logbook, odometer readings and receipts for five years
            from when you lodge, and check anything you're unsure of with the ATO or a registered tax agent.
          </p>
        </div>
      )}
    </>
  );
}

function Summary({ y, onChange }: { y: CarYear; onChange: () => void }) {
  return (
    <Glass as="section" className="widget" aria-label="This year's car use">
      <header className="widget__head"><Car aria-hidden="true" /><span>{y.label}: 1 July to 30 June</span>
        <SaveButton label="Export CSV" get={() => carTax.export(y.fy)} />
      </header>
      <div className="row" style={{ gap: 24, flexWrap: "wrap", alignItems: "baseline" }}>
        <div><div className="muted" style={{ fontSize: 13 }}>Work use</div><div style={{ fontSize: 28, fontWeight: 600 }} aria-label="Work use">{y.work_pct}%</div></div>
        <div>
          <div className="muted" style={{ fontSize: 13 }}>Likely tax back</div>
          <div style={{ fontSize: 28, fontWeight: 600 }} aria-label="Likely tax back">{money(y.tax_back)}</div>
          <TaxRate rate={y.tax_rate} onChange={onChange} />
        </div>
        <div><div className="muted" style={{ fontSize: 13 }}>Deduction</div><div style={{ fontSize: 18, fontWeight: 600 }} aria-label="Deduction">{money(y.deduction)}</div></div>
        <div><div className="muted" style={{ fontSize: 13 }}>Car costs</div><div style={{ fontSize: 18, fontWeight: 600 }}>{money(y.spent)}</div></div>
        {y.year_estimate > y.spent && (
          <div><div className="muted" style={{ fontSize: 13 }}>Tax back by 30 June, about</div><div style={{ fontSize: 18, fontWeight: 600 }} aria-label="Tax back by 30 June">{money(y.tax_back_by_june)}</div></div>
        )}
      </div>
      <p className="muted" style={{ fontSize: 12, margin: 0 }}>
        The deduction ({y.work_pct}% of the car costs) comes off your taxable income, so it's worth about {y.tax_rate}% of itself at tax time:
        your marginal rate, with the 2% Medicare levy. The GST in a receipt isn't claimed separately unless you're registered for GST.
      </p>
      <div className="progress" role="img" aria-label={`${y.work_pct}% of the km driven were for work`}
        style={{ height: 8, borderRadius: 4, background: "color-mix(in srgb, var(--text, #888) 14%, transparent)", overflow: "hidden" }}>
        <div style={{ width: `${Math.min(y.work_pct, 100)}%`, height: "100%", background: "var(--accent)" }} />
      </div>
      <List className="budget-split__lines" aria-label="Kilometres">
        <li><span>Work ({y.trips} trip{y.trips === 1 ? "" : "s"}, {y.work_days} day{y.work_days === 1 ? "" : "s"})</span><span>{km(y.work_km)}</span></li>
        <li><span>Private</span><span>{km(y.private_km)}</span></li>
        <li><span>Driven this year{y.opening_km != null && y.latest_km != null ? ` (${y.opening_km.toLocaleString()} to ${y.latest_km.toLocaleString()})` : ""}</span><span>{km(y.total_km)}</span></li>
      </List>
      {y.by_kind.length > 0 && (
        <List className="budget-split__lines" aria-label="By kind">
          {y.by_kind.map((k) => <li key={k.kind}><span>{k.label} ({k.count}): {money(k.spent)} × {y.work_pct}%</span><span>{money(k.deduction)}</span></li>)}
        </List>
      )}
      {!!y.parking?.count && (
        <List className="budget-split__lines" aria-label="Parking and tolls">
          <li><span>Parking and tolls ({y.parking.count}), not in the deduction</span><span>{money(y.parking.spent)}</span></li>
        </List>
      )}
      {!!y.parking?.count && <p className="muted" style={{ fontSize: 12, margin: 0 }}>Parking and tolls on a work trip are claimed in full: add those in Tax claims. Private ones can't be claimed.</p>}
      {y.email_problem && <p className="muted" style={{ margin: 0, fontSize: 14 }}>Couldn't reach your email receipts just now ({y.email_problem}).</p>}
      {y.checks.map((c, i) => (
        <p key={i} role={c.level === "warn" ? "alert" : undefined} style={{ margin: 0, fontSize: 14, padding: "8px 12px", borderRadius: 12,
          background: `color-mix(in srgb, ${c.level === "warn" ? "var(--warning, #f5a524)" : c.level === "ok" ? "var(--good, #30a46c)" : "var(--accent)"} 14%, transparent)` }}>{c.text}</p>
      ))}
    </Glass>
  );
}

function LogTrip({ y, onChange }: { y: CarYear; onChange: () => void }) {
  const [date, setDate] = useState(today());
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [where, setWhere] = useState(y.defaults.destination);
  const [why, setWhy] = useState(y.defaults.purpose);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { setWhere(y.defaults.destination); setWhy(y.defaults.purpose); }, [y.defaults.destination, y.defaults.purpose]);
  const s = num(start), e = num(end);
  const dist = s != null && e != null && e > s ? e - s : null;

  async function save() {
    setBusy(true); setError(null);
    try {
      await carTax.addTrip({ date, start_km: s, end_km: e, destination: where, purpose: why });
      setStart(""); setEnd(""); onChange();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn't log it.");
    } finally { setBusy(false); }
  }

  return (
    <Glass as="section" className="widget" aria-label="Log a work trip">
      <header className="widget__head"><Route aria-hidden="true" /><span>Log a work trip</span></header>
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <input className="field" style={{ flex: "1 1 140px" }} type="date" aria-label="Trip date" value={date} onChange={(ev) => setDate(ev.target.value)} />
        <input className="field" style={{ flex: "1 1 120px" }} inputMode="decimal" aria-label="Start km" value={start}
          placeholder={y.latest_km != null ? `Start km (last ${y.latest_km.toLocaleString()})` : "Start km"} onChange={(ev) => setStart(ev.target.value)} />
        <input className="field" style={{ flex: "1 1 120px" }} inputMode="decimal" aria-label="End km" placeholder="End km" value={end} onChange={(ev) => setEnd(ev.target.value)} />
      </div>
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <input className="field" style={{ flex: "1 1 140px" }} aria-label="Where" placeholder="Where" value={where} onChange={(ev) => setWhere(ev.target.value)} />
        <input className="field" style={{ flex: "2 1 220px" }} aria-label="Why" placeholder="Why (the work reason)" value={why} onChange={(ev) => setWhy(ev.target.value)} />
      </div>
      {error && <p role="alert" style={{ margin: 0, fontSize: 14 }}>{error}</p>}
      <div className="row" style={{ gap: 8, alignItems: "center" }}>
        <button type="button" className="button button--small button--primary" disabled={busy || dist == null} onClick={() => void save()}>{busy ? "Saving…" : "Log the trip"}</button>
        {dist != null && <span className="muted" style={{ fontSize: 14 }} aria-label="Trip distance">{km(dist)}</span>}
      </div>
    </Glass>
  );
}

function Odometer({ y, onChange }: { y: CarYear; onChange: () => void }) {
  const [opening, setOpening] = useState(y.opening_set != null ? String(y.opening_set) : "");
  const [now, setNow] = useState("");
  const [editing, setEditing] = useState<string | null>(null);
  useEffect(() => { setOpening(y.opening_set != null ? String(y.opening_set) : ""); }, [y.fy, y.opening_set]);
  const fromText = y.opening_from === "last year" ? ` (from last year's last reading, ${y.opening_km?.toLocaleString()} km)`
    : y.opening_from === "first reading" ? " (none yet: counting from your first reading)" : "";
  return (
    <Glass as="section" className="widget" aria-label="Odometer">
      <header className="widget__head"><Gauge aria-hidden="true" /><span>Odometer</span></header>
      <label className="stack" style={{ gap: 4, fontSize: 14 }}>
        <span>On 1 July {y.fy - 1}{y.opening_set == null ? fromText : ""}</span>
        <input className="field" inputMode="decimal" aria-label="Odometer on 1 July" value={opening} placeholder={y.opening_km != null ? String(y.opening_km) : "km"}
          onChange={(e) => setOpening(e.target.value)}
          onBlur={() => { const v = num(opening); if ((v ?? null) !== y.opening_set) void carTax.setOpening(y.fy, v ?? null).then(onChange); }} />
      </label>
      <p className="muted" style={{ margin: 0, fontSize: 13 }}>
        Add the odometer now and then (at a fill-up, or the end of the month) so private driving between work trips counts, and on 30 June.
      </p>
      <div className="row" style={{ gap: 8 }}>
        <input className="field" style={{ flex: 1 }} inputMode="decimal" aria-label="Odometer now" placeholder="Odometer now (km)" value={now} onChange={(e) => setNow(e.target.value)} />
        <button type="button" className="button button--small" disabled={num(now) == null}
          onClick={() => void carTax.addReading({ date: today(), km: num(now)! }).then(() => { setNow(""); onChange(); })}>Add reading</button>
      </div>
      {y.readings.length > 0 && (
        <List className="items" aria-label="Readings">
          {y.readings.map((r) => editing === r.id ? (
            <li key={r.id}><ReadingForm reading={r} onSaved={() => { setEditing(null); onChange(); }} onCancel={() => setEditing(null)} /></li>
          ) : (
            <li key={r.id}><div className="item">
              <span className="item__text"><div className="item__title">{r.km.toLocaleString()} km</div><div className="item__subtitle">{day(r.date)}</div></span>
              <button type="button" className="button button--small" aria-label={`Change the reading of ${r.km} km`} onClick={() => setEditing(r.id)}><Pencil size={14} aria-hidden="true" /></button>
              <button type="button" className="button button--small" aria-label={`Remove the reading of ${r.km} km`}
                onClick={() => undoable({ text: "Removed the reading", run: async () => { await carTax.removeReading(r.id); onChange(); } })}><Trash2 size={14} aria-hidden="true" /></button>
            </div></li>
          ))}
        </List>
      )}
    </Glass>
  );
}

/** 12.42.0: change a trip in the logbook: its date, readings (or km alone), where and why. */
function TripForm({ trip, onSaved, onCancel }: { trip: CarTrip; onSaved: () => void; onCancel: () => void }) {
  const [date, setDate] = useState(trip.date);
  const byKm = trip.start_km == null || trip.end_km == null;
  const [start, setStart] = useState(byKm ? "" : String(trip.start_km));
  const [end, setEnd] = useState(byKm ? "" : String(trip.end_km));
  const [dist, setDist] = useState(byKm ? String(trip.km) : "");
  const [where, setWhere] = useState(trip.destination ?? "");
  const [why, setWhy] = useState(trip.purpose ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const s = num(start), e = num(end), d = num(dist);
  const readings = s != null || e != null;
  const ready = readings ? s != null && e != null && e > s : d != null && d > 0;
  async function save() {
    setBusy(true); setError(null);
    try {
      await carTax.changeTrip(trip.id, readings
        ? { date, start_km: s, end_km: e, destination: where, purpose: why }
        : { date, start_km: null, end_km: null, km: d, destination: where, purpose: why });
      onSaved();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn't save it.");
    } finally { setBusy(false); }
  }
  return (
    <form className="stack" style={{ gap: 8, width: "100%" }} aria-label={`Change the trip on ${trip.date}`} onSubmit={(ev) => { ev.preventDefault(); if (ready) void save(); }}>
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <input className="field" style={{ flex: "1 1 140px" }} type="date" aria-label="Trip date" value={date} onChange={(ev) => setDate(ev.target.value)} />
        <input className="field" style={{ flex: "1 1 110px" }} inputMode="decimal" aria-label="Start km" placeholder="Start km" value={start} onChange={(ev) => setStart(ev.target.value)} />
        <input className="field" style={{ flex: "1 1 110px" }} inputMode="decimal" aria-label="End km" placeholder="End km" value={end} onChange={(ev) => setEnd(ev.target.value)} />
        {!readings && <input className="field" style={{ flex: "1 1 90px" }} inputMode="decimal" aria-label="Km" placeholder="Or the km" value={dist} onChange={(ev) => setDist(ev.target.value)} />}
      </div>
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <input className="field" style={{ flex: "1 1 140px" }} aria-label="Where" placeholder="Where" value={where} onChange={(ev) => setWhere(ev.target.value)} />
        <input className="field" style={{ flex: "2 1 220px" }} aria-label="Why" placeholder="Why (the work reason)" value={why} onChange={(ev) => setWhy(ev.target.value)} />
      </div>
      {error && <p role="alert" style={{ margin: 0, fontSize: 14 }}>{error}</p>}
      <div className="row" style={{ gap: 8, alignItems: "center" }}>
        <button type="submit" className="button button--small button--primary" disabled={busy || !ready}>{busy ? "Saving…" : "Save"}</button>
        <button type="button" className="button button--small" onClick={onCancel}>Cancel</button>
        {readings && s != null && e != null && e > s && <span className="muted" style={{ fontSize: 14 }}>{km(e - s)}</span>}
      </div>
    </form>
  );
}

/** 12.42.0: change an odometer reading's date or km. */
function ReadingForm({ reading, onSaved, onCancel }: { reading: CarReading; onSaved: () => void; onCancel: () => void }) {
  const [date, setDate] = useState(reading.date);
  const [value, setValue] = useState(String(reading.km));
  const [error, setError] = useState<string | null>(null);
  const v = num(value);
  return (
    <form className="row" style={{ gap: 8, flexWrap: "wrap", width: "100%" }} aria-label="Change the reading" onSubmit={(ev) => {
      ev.preventDefault();
      if (v == null || Number.isNaN(v)) return;
      setError(null);
      carTax.changeReading(reading.id, { date, km: v }).then(onSaved, (err) => setError(err instanceof Error ? err.message : "Couldn't save it."));
    }}>
      <input className="field" type="date" aria-label="Reading date" value={date} onChange={(ev) => setDate(ev.target.value)} />
      <input className="field" style={{ flex: 1 }} inputMode="decimal" aria-label="Reading km" value={value} onChange={(ev) => setValue(ev.target.value)} />
      <button type="submit" className="button button--small button--primary" disabled={v == null || Number.isNaN(v)}>Save</button>
      <button type="button" className="button button--small" onClick={onCancel}>Cancel</button>
      {error && <p role="alert" style={{ margin: 0, fontSize: 14, width: "100%" }}>{error}</p>}
    </form>
  );
}

function Expenses({ y, onChange }: { y: CarYear; onChange: () => void }) {
  const [adding, setAdding] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const [seen, setSeen] = useState<CarExpense | null>(null);
  const [filling, setFilling] = useState<string | null>(null);
  const [gone, setGone] = useState<Set<string>>(new Set());
  const list = y.expenses.filter((e) => !gone.has(e.id));
  const held = new Set(y.twice?.map((p) => p.held.id));
  const doc = (e: CarExpense) => e.doc_id ?? e.receipt_like;
  const label = (k: CarKind) => y.kinds.find((x) => x.id === k)?.label ?? k;
  const hide = (id: string) => setGone((g) => new Set(g).add(id));
  const restore = (id: string) => setGone((g) => { const n = new Set(g); n.delete(id); return n; });
  return (
    <Glass as="section" className="widget" aria-label="Car receipts">
      <header className="widget__head" style={{ flexWrap: "wrap" }}><Fuel aria-hidden="true" /><span>Car receipts ({list.length})</span>
        <UploadReceipts onChange={onChange} />
        {!adding && <button type="button" className="button button--small" onClick={() => setAdding(true)}><Plus size={14} aria-hidden="true" /> Add by hand</button>}
        {list.some((e) => e.doc_id) && (
          <SaveButton label="Receipts (zip)" get={() => life.downloadReceipts({ ids: list.map((e) => e.doc_id).filter((d): d is number => !!d) })} />
        )}
      </header>
      <p className="muted" style={{ margin: 0, fontSize: 14 }}>
        Fuel, servicing, parts, tyres, rego, insurance, parking and toll receipts from email and your photos come in here by themselves. Upload photos or PDFs of others (several at
        once): SirisAI reads each one and fills it in for you to check. Tap one to see its receipt.
      </p>
      {adding && <ExpenseForm y={y} onSaved={() => { setAdding(false); onChange(); }} onCancel={() => setAdding(false)} />}
      {!list.length && !adding && <p className="muted" style={{ margin: 0, fontSize: 14 }}>No car receipts for {y.label} yet.</p>}
      <List className="items">
        {list.map((e) => (
          <li key={e.id}>
            <button type="button" className="item item--button" aria-expanded={open === e.id}
              onClick={() => (open === e.id ? setOpen(null) : doc(e) ? setSeen(e) : setOpen(e.id))}>
              <span className="item__text">
                <Priced name={e.vendor || e.description} price={e.amount == null ? "No price" : e.kind === "parking" ? money(e.amount) : `${money(e.amount)} → ${money(e.amount * y.work_pct / 100)}`} quiet={e.amount == null} />
                <div className="item__subtitle">
                  {day(e.date)} · {label(e.kind)}{e.source === "auto" ? " · from email" : e.source === "upload" ? " · read by SirisAI" : e.source === "photo" ? " · from your photos" : ""}
                  {e.fill?.litres ? ` · ${e.fill.litres} L` : ""}{e.fill?.km ? ` · ${e.fill.km.toLocaleString()} km` : ""}{!e.has_receipt ? " · no receipt" : ""}{e.note ? ` · ${e.note}` : ""}
                </div>
                {held.has(e.id) && <div className="item__subtitle tone-warning">Not counted: may be in twice</div>}
              </span>
              {e.check && <span className="chip" style={{ fontSize: 12 }}>Check</span>}
            </button>
            {(e.check || doc(e) || e.kind === "fuel") && open !== e.id && filling !== e.id && (
              <div className="row" style={{ gap: 6, padding: "0 0 8px", flexWrap: "wrap" }}>
                {doc(e) && <button type="button" className="button button--small" aria-label={`Receipt for ${e.vendor || e.description}, ${day(e.date)}`} onClick={() => setSeen(e)}>
                  <ReceiptIcon size={14} aria-hidden="true" /> {e.doc_id ? "Receipt" : "Receipt that looks like it"}</button>}
                {e.kind === "fuel" && <button type="button" className="button button--small" aria-label={`${e.fill?.km ? "Change" : "Add"} litres and km: ${e.vendor || e.description}, ${day(e.date)}`} onClick={() => setFilling(e.id)}>
                  <Fuel size={14} aria-hidden="true" /> {e.fill?.km ? "Litres and km" : "Add km"}</button>}
                {e.check && <>
                <button type="button" className="button button--small" aria-label={`${e.vendor || e.description} looks right`}
                  onClick={() => void carTax.changeExpense(e.id, { check: false }).then(onChange)}><Check size={14} aria-hidden="true" /> Looks right</button>
                <button type="button" className="button button--small" onClick={() => setOpen(e.id)}>Fix it</button></>}
              </div>
            )}
            {filling === e.id && open !== e.id && (
              <div style={{ padding: "4px 0 12px" }}>
                <FillForm start={e.date} last={y.latest_km} fill={{ id: e.id, date: e.date, amount: e.amount, where: e.vendor || "", litres: e.fill?.litres ?? null, km: e.fill?.km ?? null, full: e.fill?.full ?? true, doc_id: e.doc_id ?? undefined }}
                  onSaved={() => { setFilling(null); onChange(); }} onCancel={() => setFilling(null)} />
              </div>
            )}
            {open === e.id && (
              <div style={{ padding: "0 12px 12px" }}>
                <ExpenseForm y={y} expense={e} onSaved={() => { setOpen(null); onChange(); }} onCancel={() => setOpen(null)} />
                <button type="button" className="button button--small" aria-label={`Remove ${e.vendor || e.description}`}
                  onClick={() => { setOpen(null); undoable({ text: e.doc_id ? `${e.vendor || "It"} isn't the car's` : `Removed ${e.vendor || "it"}`,
                    run: async () => { await carTax.removeExpense(e.id, !!e.doc_id); onChange(); }, hide: () => hide(e.id), restore: () => restore(e.id) }); }}>
                  <Trash2 size={14} aria-hidden="true" /> {e.doc_id ? "Not the car's" : "Remove"}
                </button>
              </div>
            )}
          </li>
        ))}
      </List>
      {seen && doc(seen) && <ReceiptSheet id={doc(seen)!} name={seen.vendor || seen.description} onClose={() => setSeen(null)} onEdit={() => { setOpen(seen.id); setSeen(null); }} />}
    </Glass>
  );
}

/** Receipts as photos or PDFs, one or many: each goes to SirisAI to be read, one after another, and is added filled in. */
function UploadReceipts({ onChange }: { onChange: () => void }) {
  const picker = useRef<HTMLInputElement>(null);
  const [progress, setProgress] = useState<string | null>(null);
  const [lines, setLines] = useState<string[]>([]);
  async function upload(files: File[]) {
    const out: string[] = [];
    let added = 0;
    for (const [i, file] of files.entries()) {
      setProgress(`SirisAI is reading ${files.length > 1 ? `${i + 1} of ${files.length}` : "it"}…`);
      try {
        const r = await carTax.readReceipt(file);
        added += 1;
        const e = r.expense;
        out.push(`${file.name}: ${e.vendor}, ${e.amount != null ? money(e.amount) : "no total found"}, ${e.date}`
          + (r.read.missing.length ? ` (couldn't find the ${r.read.missing.join(" or ")}: fix it below)` : "")
          + (r.same_as ? ` (looks like ${r.same_as.vendor} on the same day for the same amount: is it twice?)` : ""));
      } catch (err) {
        out.push(`${file.name}: ${err instanceof Error ? err.message : "couldn't be read"}`);
      }
      setLines([...out]);
    }
    setProgress(files.length > 1 ? `Read ${added} of ${files.length}. Check each one below.` : added ? "Read it. Check it below." : null);
    if (added) onChange();
  }
  return (
    <>
      <input ref={picker} type="file" accept="image/*,application/pdf" multiple hidden aria-label="Receipt photos or PDFs"
        onChange={(e) => { const files = Array.from(e.target.files ?? []); if (picker.current) picker.current.value = ""; if (files.length) void upload(files); }} />
      <button type="button" className="button button--small button--primary" disabled={!!progress?.endsWith("…")} onClick={() => picker.current?.click()}>
        <Sparkles size={14} aria-hidden="true" /> Upload receipts
      </button>
      {progress && <p role="status" style={{ margin: 0, fontSize: 14, flexBasis: "100%" }}>{progress}</p>}
      {lines.length > 0 && <List className="muted" style={{ margin: 0, fontSize: 13, flexBasis: "100%" }} aria-label="What was read">{lines.map((l, i) => <li key={i}>{l}</li>)}</List>}
    </>
  );
}

function Regular({ y, onChange }: { y: CarYear; onChange: () => void }) {
  const [open, setOpen] = useState<string | null>(null);
  const label = (k: CarKind) => y.kinds.find((x) => x.id === k)?.label ?? k;
  const every = (e: CarEvery) => y.every.find((x) => x.id === e)?.label.toLowerCase() ?? e;
  const thisYear = new Map(y.regular.map((r) => [r.id, r]));
  return (
    <Glass as="section" className="widget" aria-label="Regular costs">
      <header className="widget__head"><CalendarClock aria-hidden="true" /><span>Regular costs</span>
        {open !== "new" && <button type="button" className="button button--small" onClick={() => setOpen("new")}><Plus size={14} aria-hidden="true" /> Add</button>}
      </header>
      <p className="muted" style={{ margin: 0, fontSize: 14 }}>
        Insurance by the month, rego, roadside assistance, a loan: put each in once and it counts on its own dates. Keep the policy or renewal notice as the receipt.
      </p>
      {open === "new" && <RegularForm y={y} onSaved={() => { setOpen(null); onChange(); }} onCancel={() => setOpen(null)} />}
      <List className="items">
        {y.all_regular.map((r) => {
          const t = thisYear.get(r.id);
          return (
            <li key={r.id}>
              <button type="button" className="item item--button" aria-expanded={open === r.id} onClick={() => setOpen(open === r.id ? null : r.id)}>
                <span className="item__text">
                  <Priced name={r.name} price={`${money(r.amount)} ${every(r.every)}`} />
                  <div className="item__subtitle">
                    {label(r.kind)}
                    {t ? ` · ${money(t.so_far)} so far (${t.times}×)${t.to_come ? `, ${money(t.year_total)} by 30 June` : ""}` : ` · none in ${y.label}`}
                    {r.end ? ` · ended ${day(r.end)}` : ""}
                  </div>
                </span>
              </button>
              {open === r.id && (
                <div style={{ padding: "0 12px 12px" }}>
                  <RegularForm y={y} regular={r} onSaved={() => { setOpen(null); onChange(); }} onCancel={() => setOpen(null)} />
                  <button type="button" className="button button--small" aria-label={`Remove ${r.name}`}
                    onClick={() => { setOpen(null); undoable({ text: `Removed ${r.name}`, run: async () => { await carTax.removeRegular(r.id); onChange(); } }); }}>
                    <Trash2 size={14} aria-hidden="true" /> Remove
                  </button>
                </div>
              )}
            </li>
          );
        })}
      </List>
    </Glass>
  );
}

function RegularForm({ y, regular, onSaved, onCancel }: { y: CarYear; regular?: CarRegular; onSaved: () => void; onCancel: () => void }) {
  const [f, setF] = useState<CarRegularInput>(() => regular ? { ...regular } : { name: "", kind: "insurance", every: "month", start: today(), end: null });
  const [amount, setAmount] = useState(regular ? String(regular.amount) : "");
  const [error, setError] = useState<string | null>(null);
  const set = (patch: CarRegularInput) => setF((x) => ({ ...x, ...patch }));
  async function save() {
    setError(null);
    try {
      const body = { name: f.name, kind: f.kind, every: f.every, start: f.start, end: f.end || null, amount: num(amount) };
      if (regular) await carTax.changeRegular(regular.id, body); else await carTax.addRegular(body);
      onSaved();
    } catch (e) { setError(e instanceof Error ? e.message : "Couldn't save it."); }
  }
  return (
    <div className="stack" style={{ gap: 8, padding: "8px 0" }} role="form" aria-label={regular ? "Change the regular cost" : "A regular cost"}>
      <input className="field" aria-label="Name" placeholder="Name (e.g. RACV car insurance)" value={f.name ?? ""} onChange={(e) => set({ name: e.target.value })} />
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <select className="field" style={{ flex: "1 1 160px" }} aria-label="Kind" value={f.kind} onChange={(e) => set({ kind: e.target.value as CarKind })}>
          {y.kinds.map((k) => <option key={k.id} value={k.id}>{k.label}</option>)}
        </select>
        <input className="field" style={{ flex: "1 1 110px" }} inputMode="decimal" aria-label="Each time" placeholder="Each time $" value={amount} onChange={(e) => setAmount(e.target.value)} />
        <select className="field" style={{ flex: "1 1 150px" }} aria-label="How often" value={f.every} onChange={(e) => set({ every: e.target.value as CarEvery })}>
          {y.every.map((x) => <option key={x.id} value={x.id}>{x.label}</option>)}
        </select>
      </div>
      <div className="row" style={{ gap: 8, flexWrap: "wrap", fontSize: 14 }}>
        <label className="stack" style={{ gap: 2, flex: "1 1 150px" }}><span>First paid</span>
          <input className="field" type="date" aria-label="First paid" value={f.start ?? ""} onChange={(e) => set({ start: e.target.value })} /></label>
        <label className="stack" style={{ gap: 2, flex: "1 1 150px" }}><span>Ends (if it has)</span>
          <input className="field" type="date" aria-label="Ends" value={f.end ?? ""} onChange={(e) => set({ end: e.target.value || null })} /></label>
      </div>
      {error && <p role="alert" style={{ margin: 0, fontSize: 14 }}>{error}</p>}
      <div className="row" style={{ gap: 8 }}>
        <button type="button" className="button button--small button--primary" disabled={!num(amount) || !f.start} onClick={() => void save()}>{regular ? "Save" : "Add it"}</button>
        <button type="button" className="button button--small" onClick={onCancel}>Cancel</button>
      </div>
    </div>
  );
}

function ExpenseForm({ y, expense, onSaved, onCancel }: { y: CarYear; expense?: CarExpense; onSaved: () => void; onCancel: () => void }) {
  const [f, setF] = useState<CarExpenseInput>(() => expense ? { ...expense } : { date: today(), kind: "fuel", vendor: "", description: "", has_receipt: true });
  const [amount, setAmount] = useState(expense?.amount != null ? String(expense.amount) : "");
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const picker = useRef<HTMLInputElement>(null);
  const set = (patch: CarExpenseInput) => setF((x) => ({ ...x, ...patch }));
  const hint = y.kinds.find((k) => k.id === f.kind)?.hint;

  async function save() {
    setBusy(true); setError(null);
    try {
      let body: CarExpenseInput = { ...f, amount: num(amount) ?? null };
      if (file) {
        const doc = await life.addDocument(file);   // kept with your other documents, and linked to the expense
        body = { ...body, doc_id: doc.id, has_receipt: true };
      }
      if (expense) await carTax.changeExpense(expense.id, { ...body, check: false }); else await carTax.addExpense(body);
      onSaved();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't save it.");
    } finally { setBusy(false); }
  }

  return (
    <div className="stack" style={{ gap: 8, padding: "8px 0" }} role="form" aria-label={expense ? "Change the car receipt" : "A car receipt"}>
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <input className="field" style={{ flex: "1 1 140px" }} type="date" aria-label="Date" value={f.date ?? ""} onChange={(e) => set({ date: e.target.value })} />
        <input className="field" style={{ flex: "1 1 120px" }} inputMode="decimal" aria-label="Amount" placeholder="Amount $" value={amount} onChange={(e) => setAmount(e.target.value)} />
      </div>
      <input className="field" aria-label="From" placeholder="Who it's from (the servo, the mechanic)" value={f.vendor ?? ""} onChange={(e) => set({ vendor: e.target.value })} />
      <input className="field" aria-label="What it was" placeholder="What it was" value={f.description ?? ""} onChange={(e) => set({ description: e.target.value })} />
      <select className="field" aria-label="Kind" value={f.kind} onChange={(e) => set({ kind: e.target.value as CarKind })}>
        {y.kinds.map((k) => <option key={k.id} value={k.id}>{k.label}</option>)}
      </select>
      {hint && <p className="muted" style={{ margin: 0, fontSize: 13 }}>{hint}</p>}
      <label className="row" style={{ gap: 6, fontSize: 14 }}><input type="checkbox" checked={!!f.has_receipt} onChange={(e) => set({ has_receipt: e.target.checked })} />I have the receipt</label>
      {!f.doc_id && (
        <div className="row" style={{ gap: 8 }}>
          <input ref={picker} type="file" accept="image/*,application/pdf" hidden aria-label={`Car receipt file ${expense?.id ?? "new"}`} onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          <button type="button" className="button button--small" onClick={() => picker.current?.click()}><Paperclip size={14} aria-hidden="true" /> {file ? file.name : "Upload a photo or PDF"}</button>
        </div>
      )}
      {error && <p role="alert" style={{ margin: 0, fontSize: 14 }}>{error}</p>}
      <div className="row" style={{ gap: 8 }}>
        <button type="button" className="button button--small button--primary" disabled={busy || !num(amount) || !(f.vendor || f.description)} onClick={() => void save()}>
          {busy ? "Saving…" : expense ? "Save" : "Add the receipt"}
        </button>
        <button type="button" className="button button--small" onClick={onCancel}>Cancel</button>
      </div>
    </div>
  );
}

/** A file's text (FileReader: works in every browser the app runs in). */
const readText = (file: File) => new Promise<string>((resolve, reject) => {
  const reader = new FileReader();
  reader.onload = () => resolve(String(reader.result ?? ""));
  reader.onerror = () => reject(new Error("Couldn't read that file."));
  reader.readAsText(file);
});

function ImportTrips({ onChange }: { onChange: () => void }) {
  const picker = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<string | null>(null);
  const [problems, setProblems] = useState<string[]>([]);
  async function load(file: File) {
    setBusy(true); setResult(null); setProblems([]);
    try {
      const r = await carTax.importTrips(await readText(file));
      setResult(`Added ${r.added} trip${r.added === 1 ? "" : "s"}${r.skipped ? `, ${r.skipped} already here` : ""}${r.problems.length ? `, ${r.problems.length} couldn't be read` : ""}.`);
      setProblems(r.problems);
      if (r.added) onChange();
    } catch (e) {
      setResult(e instanceof Error ? e.message : "Couldn't import it.");
    } finally { setBusy(false); if (picker.current) picker.current.value = ""; }
  }
  return (
    <>
      <input ref={picker} type="file" accept=".csv,text/csv" hidden aria-label="Logbook CSV" onChange={(e) => { const f = e.target.files?.[0]; if (f) void load(f); }} />
      <button type="button" className="button button--small" disabled={busy} onClick={() => picker.current?.click()}>
        <Upload size={14} aria-hidden="true" /> {busy ? "Importing…" : "Import trips"}
      </button>
      {result && <p role="status" style={{ margin: 0, fontSize: 14, flexBasis: "100%" }}>{result}</p>}
      {problems.length > 0 && <List className="muted" style={{ margin: 0, fontSize: 13, flexBasis: "100%" }}>{problems.map((p) => <li key={p}>{p}</li>)}</List>}
    </>
  );
}

function Trips({ y, onChange }: { y: CarYear; onChange: () => void }) {
  const [gone, setGone] = useState<Set<string>>(new Set());
  const [editing, setEditing] = useState<string | null>(null);
  const list = y.trip_list.filter((t) => !gone.has(t.id));
  return (
    <Glass as="section" className="widget" aria-label="Work trips">
      <header className="widget__head" style={{ flexWrap: "wrap" }}><Route aria-hidden="true" /><span>Work trips ({list.length})</span><ImportTrips onChange={onChange} /></header>
      {!list.length && (
        <p className="muted" style={{ margin: 0, fontSize: 14 }}>
          Kept a logbook somewhere else (the ATO's myDeductions, a spreadsheet)? Import it as a CSV: a Date column, then the start and end odometer or the km, and why.
        </p>
      )}
      <List className="items">
        {list.map((t) => editing === t.id ? (
          <li key={t.id}><TripForm trip={t} onSaved={() => { setEditing(null); onChange(); }} onCancel={() => setEditing(null)} /></li>
        ) : (
          <li key={t.id}><div className="item">
            <span className="item__text">
              <div className="item__title">{day(t.date)} · {km(t.km)}{t.destination ? ` · ${t.destination}` : ""}</div>
              <div className="item__subtitle">
                {t.start_km != null && t.end_km != null ? `${t.start_km.toLocaleString()} to ${t.end_km.toLocaleString()}` : t.source === "import" ? "Imported" : "By km"}
                {t.purpose ? ` · ${t.purpose}` : ""}
              </div>
            </span>
            <button type="button" className="button button--small" aria-label={`Change the trip on ${t.date}`} onClick={() => setEditing(t.id)}>
              <Pencil size={14} aria-hidden="true" />
            </button>
            <button type="button" className="button button--small" aria-label={`Remove the trip on ${t.date}`}
              onClick={() => undoable({ text: "Removed the trip", run: async () => { await carTax.removeTrip(t.id); onChange(); },
                hide: () => setGone((g) => new Set(g).add(t.id)), restore: () => setGone((g) => { const n = new Set(g); n.delete(t.id); return n; }) })}>
              <Trash2 size={14} aria-hidden="true" />
            </button>
          </div></li>
        ))}
      </List>
    </Glass>
  );
}

/** 12.34.1: "at 32%", tap to change it. */
function TaxRate({ rate, onChange }: { rate: number; onChange: () => void }) {
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(String(rate));
  const [error, setError] = useState("");
  if (!editing) {
    return (
      <button type="button" className="link-button" style={{ fontSize: 12 }} onClick={() => { setText(String(rate)); setEditing(true); }}
        aria-label={`Marginal tax rate ${rate}%, change it`}>at {rate}% · change</button>
    );
  }
  const save = async () => {
    const value = Number(text);
    if (!Number.isFinite(value)) { setError("A number, like 32."); return; }
    try {
      await carTax.setRate(value);
      setEditing(false);
      setError("");
      onChange();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't save it.");
    }
  };
  return (
    <form className="row" style={{ gap: 6, alignItems: "center" }} onSubmit={(e) => { e.preventDefault(); void save(); }}>
      <input className="field" style={{ width: 70 }} inputMode="decimal" aria-label="Marginal tax rate (%)" value={text} onChange={(e) => setText(e.target.value)} />
      <span className="muted" style={{ fontSize: 12 }}>%</span>
      <button type="submit" className="chip chip--button">Save</button>
      {error && <span role="alert" className="muted" style={{ fontSize: 12 }}>{error}</span>}
    </form>
  );
}

function PastYears({ y, onPick }: { y: CarYear; onPick: (fy: number) => void }) {
  if (!y.history.length) return null;
  return (
    <Glass as="section" className="widget" aria-label="Each year">
      <header className="widget__head"><History aria-hidden="true" /><span>Each year</span></header>
      <table style={{ width: "100%", fontSize: 14 }}>
        <thead><tr><th style={{ textAlign: "left" }}>Year</th><th>Work use</th><th>Work km</th><th>Car costs</th><th>Deduction</th><th>Tax back</th></tr></thead>
        <Rows columns={6}>
          {y.history.map((h) => (
            <tr key={h.fy} aria-current={h.fy === y.fy ? "true" : undefined}>
              <td><button type="button" className="link-button" onClick={() => onPick(h.fy)}>{h.label}</button></td>
              <td style={{ textAlign: "right" }}>{h.work_pct}%</td>
              <td style={{ textAlign: "right" }}>{h.work_km.toLocaleString()}</td>
              <td style={{ textAlign: "right" }}>{money(h.spent)}</td>
              <td style={{ textAlign: "right" }}>{money(h.deduction)}</td>
              <td style={{ textAlign: "right" }}>{h.tax_back != null ? money(h.tax_back) : "–"}</td>
            </tr>
          ))}
        </Rows>
      </table>
    </Glass>
  );
}
