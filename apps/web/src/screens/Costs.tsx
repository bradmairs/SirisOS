import { useEffect, useState } from "react";
import { HelpCircle, House, Pencil, Plus, ReceiptText, Trash2 } from "lucide-react";
import { useResource } from "../api/resource";
import { costs, type BillInput, type CostBill, type CostKind, type Costs } from "../api/pages";
import { DecimalInput } from "../components/DecimalInput";
import { Glass } from "../components/Glass";
import { List } from "../components/List";
import { MonthBars } from "../components/MonthBars";
import { PageHead } from "../components/PageHead";
import { undoable } from "../components/Undo";

/** What the home costs to run (12.66): power, gas, water and internet, month by month against last year. */

export const dollars = (n: number) => `$${Math.round(n).toLocaleString()}`;
const cents = (n: number) => `$${n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const day = (iso: string) => new Date(`${iso.slice(0, 10)}T00:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
export const todayIso = () => new Date().toLocaleDateString("en-CA");
const KINDS: [CostKind, string][] = [["power", "Power"], ["gas", "Gas"], ["water", "Water"], ["internet", "Internet"]];
const FROM = { bank: "from your bank", hand: "added by hand", email: "from email" };

/** "$120 less than by this day last year". */
function against(change: number | null, soFar: boolean): string {
  if (change === null) return "";
  const by = soFar ? "by this day last year" : "the year before";
  return Math.abs(change) < 1 ? `the same as ${by}` : `${dollars(Math.abs(change))} ${change > 0 ? "more" : "less"} than ${by}`;
}

export function CostsScreen() {
  useEffect(() => { document.title = "Running costs · SirisOS"; }, []);
  const [year, setYear] = useState<number | undefined>(undefined);
  const [kind, setKind] = useState<CostKind | "all">("all");
  const res = useResource(`costs:${year ?? "now"}`, () => costs.year(year), { staleMs: 60_000, persist: true });
  const c = res.data;
  const reload = () => void res.reload(true).catch(() => undefined);
  const line = c?.kinds.find((k) => k.kind === kind);
  const total = line ?? c;
  const month = c?.so_far ? Number(c.today.slice(5, 7)) - 1 : 11;
  const of = (m: Costs["months"][number], last: boolean) => (kind === "all" ? (last ? m.last_total : m.total) : (last ? m.last : m.kinds)[kind]);
  const kwh = c && (kind === "all" || kind === "power") ? c.months.filter((m) => m.kwh != null) : [];
  return (
    <>
      <PageHead eyebrow="Power, gas, water and internet" title="Running costs" />
      {res.error && !c && <div className="error-banner" role="alert">{res.error}</div>}
      {!c && !res.error && <div className="skeleton" style={{ height: 260, marginTop: 16 }} />}
      {c && total && (
        <div className="stack" style={{ marginTop: 16 }}>
          {c.years.length > 1 && (
            <div className="row" style={{ gap: 8, flexWrap: "wrap" }} role="group" aria-label="Year">
              {c.years.slice(0, 6).map((y) => <button key={y} type="button" className={`chip chip--button ${y === c.year ? "chip--active" : ""}`} aria-pressed={y === c.year} onClick={() => setYear(y)}>{y}</button>)}
            </div>
          )}
          <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label={`Running costs in ${c.year}`}>
            <header className="widget__head"><House aria-hidden="true" /><span>{c.year}{c.so_far ? " so far" : ""}</span></header>
            <div className="trend__headline"><span className="trend__value">{dollars(total.total)}</span><span className="muted">{against(total.change, c.so_far)}</span></div>
            <div className="row" style={{ gap: 8, flexWrap: "wrap" }} role="group" aria-label="What to show">
              {([["all", "All"], ...KINDS] as [CostKind | "all", string][]).map(([k, l]) => <button key={k} type="button" className={`chip chip--button ${kind === k ? "chip--active" : ""}`} aria-pressed={kind === k} onClick={() => setKind(k)}>{l}</button>)}
            </div>
            <MonthBars key={`${c.year}${kind}`} label={`${line?.label ?? "Everything"} by month`} start={month} show={dollars} values={c.months.map((m) => (m.future ? null : of(m, false)))} before={c.months.map((m) => of(m, true))} />
            {kind === "all" && c.total > 0 && (
              <List className="items items--wrap">
                {c.kinds.filter((k) => k.total || k.last_total).map((k) => (
                  <li key={k.kind} className="item">
                    <span className="item__text"><span className="item__title">{k.label}</span><span className="item__subtitle">{k.change === null ? "Nothing last year to compare with" : against(k.change, c.so_far).replace(/^./, (x) => x.toUpperCase())}</span></span>
                    <span>{dollars(k.total)}</span>
                  </li>
                ))}
              </List>
            )}
            {kwh.length > 0 && <p className="muted" style={{ margin: 0, fontSize: 14 }}>Power used: {Math.round(kwh.reduce((a, m) => a + (m.kwh ?? 0), 0)).toLocaleString()} kWh in {kwh.length} month{kwh.length === 1 ? "" : "s"}{c?.kwh_whole === false ? ", by the devices that measure it" : ", from Home Assistant"}.</p>}
            <p className="muted" style={{ margin: 0, fontSize: 13 }}>Each payment counts in the month it was paid. Add a bill by hand with the days it covers and it's shared between those months.</p>
          </Glass>
          {c.ask.length > 0 && <Ask c={c} onChange={reload} />}
          <Bills c={c} kind={kind} onChange={reload} />
          {c.companies.length > 0 && <Answered c={c} onChange={reload} />}
        </div>
      )}
    </>
  );
}

function Ask({ c, onChange }: { c: Costs; onChange: () => void }) {
  const [error, setError] = useState<string | null>(null);
  const say = async (company: string, kind: CostKind | "none") => {
    setError(null);
    try { await costs.company(company, kind); onChange(); } catch (e) { setError(e instanceof Error ? e.message : "That didn't save."); }
  };
  return (
    <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="What are these for?">
      <header className="widget__head"><HelpCircle aria-hidden="true" /><span>What are these for?</span></header>
      <p className="muted" style={{ margin: 0, fontSize: 14 }}>These companies sell more than one thing. They're counted as the marked one until you say.</p>
      {error && <p role="alert" className="tone-critical" style={{ margin: 0 }}>{error}</p>}
      <List className="items items--wrap">
        {c.ask.map((a) => (
          <li key={a.company} className="item" style={{ flexWrap: "wrap" }}>
            <span className="item__text"><span className="item__title">{a.name}</span><span className="item__subtitle">{a.count} payment{a.count === 1 ? "" : "s"}, {cents(a.total)} · last {day(a.latest)}</span></span>
            <span className="row" style={{ gap: 6, flexWrap: "wrap" }} role="group" aria-label={`${a.name} is for`}>
              {KINDS.map(([k, l]) => <button key={k} type="button" className={`chip chip--button ${a.guess === k ? "chip--active" : ""}`} onClick={() => void say(a.company, k)}>{l}</button>)}
              <button type="button" className="chip chip--button" onClick={() => void say(a.company, "none")}>None of these</button>
            </span>
          </li>
        ))}
      </List>
    </Glass>
  );
}

function Answered({ c, onChange }: { c: Costs; onChange: () => void }) {
  return (
    <details className="muted" style={{ margin: "0 6px", fontSize: 14 }}>
      <summary>What you've said companies are for ({c.companies.length})</summary>
      <List className="items items--wrap">
        {c.companies.map((x) => (
          <li key={x.company} className="item">
            <span className="item__text"><span className="item__title">{x.company}</span><span className="item__subtitle">{x.kind === "none" ? "Not a running cost" : KINDS.find(([k]) => k === x.kind)?.[1]}</span></span>
            <button type="button" className="button button--small" aria-label={`Forget what ${x.company} is for`} onClick={() => void costs.company(x.company, null).then(onChange, () => undefined)}>Forget</button>
          </li>
        ))}
      </List>
    </details>
  );
}

function Bills({ c, kind, onChange }: { c: Costs; kind: CostKind | "all"; onChange: () => void }) {
  const [open, setOpen] = useState<string | null>(null);
  const [gone, setGone] = useState<string[]>([]);
  const bills = c.bills.filter((b) => (kind === "all" || b.kind === kind) && !gone.includes(b.id));
  const done = () => { setOpen(null); onChange(); };
  return (
    <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Payments and bills">
      <header className="widget__head"><ReceiptText aria-hidden="true" /><span>Payments and bills</span>
        {open !== "new" && <button type="button" data-tool="bill-by-hand" className="button button--small" style={{ marginLeft: "auto" }} onClick={() => setOpen("new")}><Plus size={14} aria-hidden="true" /> Add a bill</button>}
      </header>
      {open === "new" && <BillForm kind={kind === "all" ? "power" : kind} onSaved={done} onCancel={() => setOpen(null)} />}
      {bills.length === 0 && open !== "new" && <p className="muted" style={{ margin: 0, fontSize: 14 }}>Nothing here yet. Import your bank transactions in Budget and these fill in by themselves, or add a bill.</p>}
      <List className="items items--wrap">
        {bills.map((b) => (
          <li key={b.id} className="item" style={{ flexWrap: "wrap" }}>
            <span className="item__text">
              <span className="item__title">{b.name}</span>
              <span className="item__subtitle">{day(b.date)} · {KINDS.find(([k]) => k === b.kind)?.[1]} · {FROM[b.from]}{b.start && b.end ? ` · covers ${day(b.start)} to ${day(b.end)}` : ""}</span>
            </span>
            <span>{cents(b.amount)}</span>
            {b.from === "hand" && (
              <span className="row" style={{ gap: 4 }}>
                <button type="button" className="icon-link" aria-label={`Change ${b.name}`} onClick={() => setOpen(open === b.id ? null : b.id)}><Pencil size={16} aria-hidden="true" /></button>
                <button type="button" className="icon-link" aria-label={`Remove ${b.name}`} onClick={() => { setGone((g) => [...g, b.id]); undoable({ text: `Removed ${b.name}`, run: async () => { await costs.remove(b.id); onChange(); }, restore: () => setGone((g) => g.filter((x) => x !== b.id)) }); }}><Trash2 size={16} aria-hidden="true" /></button>
              </span>
            )}
            {open === b.id && <BillForm bill={b} kind={b.kind} onSaved={done} onCancel={() => setOpen(null)} />}
          </li>
        ))}
      </List>
    </Glass>
  );
}

function BillForm({ bill, kind, onSaved, onCancel }: { bill?: CostBill; kind: CostKind; onSaved: () => void; onCancel: () => void }) {
  const [f, setF] = useState<BillInput>(() => bill ? { kind: bill.kind, amount: bill.amount, date: bill.date, name: bill.name, start: bill.start, end: bill.end } : { kind, amount: 0, date: todayIso(), name: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const half = !!f.start !== !!f.end;
  async function save() {
    setBusy(true); setError(null);
    try {
      const body = { ...f, start: f.start || null, end: f.end || null };
      await (bill ? costs.change(bill.id, body) : costs.add(body));
      onSaved();
    } catch (e) { setError(e instanceof Error ? e.message : "Couldn't save it."); } finally { setBusy(false); }
  }
  return (
    <form className="stack" style={{ gap: 8, width: "100%" }} aria-label={bill ? `Change ${bill.name}` : "Add a bill"} onSubmit={(e) => { e.preventDefault(); void save(); }}>
      <div className="form-grid">
        <label className="form-field">What for<select className="field" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value as CostKind })}>{KINDS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
        <label className="form-field">Amount ($)<DecimalInput className="field" value={f.amount || null} onValue={(v) => setF({ ...f, amount: v ?? 0 })} /></label>
        <label className="form-field">Paid or due<input className="field" type="date" value={f.date} onChange={(e) => setF({ ...f, date: e.target.value })} /></label>
        <label className="form-field">From (company)<input className="field" value={f.name ?? ""} maxLength={120} onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
        <label className="form-field">Covers from<input className="field" type="date" value={f.start ?? ""} onChange={(e) => setF({ ...f, start: e.target.value })} /></label>
        <label className="form-field">to<input className="field" type="date" value={f.end ?? ""} onChange={(e) => setF({ ...f, end: e.target.value })} /></label>
      </div>
      {half && <p className="muted" style={{ margin: 0, fontSize: 13 }}>Give both days it covers, or neither.</p>}
      {error && <p role="alert" className="tone-critical" style={{ margin: 0 }}>{error}</p>}
      <div className="row" style={{ gap: 8 }}>
        <button type="submit" className="button button--small button--primary" disabled={busy || !f.amount || !f.date || half}>{busy ? "Saving…" : "Save"}</button>
        <button type="button" className="button button--small" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}
