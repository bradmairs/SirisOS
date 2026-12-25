import { useEffect, useState, type FormEvent } from "react";
import { Footprints, Plus, Route, Trash2 } from "lucide-react";
import { shoes as api, type Shoe, type ShoeFields, type Shoes, type WornFor } from "../api/shoes";
import { useResource } from "../api/resource";
import { Glass } from "../components/Glass";
import { NotLoaded } from "../components/NotLoaded";
import { PageHead } from "../components/PageHead";
import { Sheet } from "../components/Sheet";
import { useShowMore } from "../components/ShowMore";
import { Cards } from "../components/WidgetBoundary";

/** Shoes and boots: how far each pair has gone, and when it's worn out. */

const KIND: Record<WornFor, string> = { run: "Running", walk: "Walking", hike: "Hiking" };
const KINDS = Object.keys(KIND) as WornFor[];
const DOT: Record<Shoe["state"], string> = { ok: "dot-good", nearly: "dot-warning", worn: "dot-critical" };
const said = (e: unknown) => (e instanceof Error ? e.message : "Couldn't save.");
const day = (iso: string) => new Date(`${iso}T12:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" });
const km = (n: number) => `${Math.round(n).toLocaleString()} km`;

function Row({ shoe: s, onEdit }: { shoe: Shoe; onEdit: () => void }) {
  const now = s.retired_on ? `Retired ${day(s.retired_on)}` : s.worn_for.length ? s.worn_for.map((k) => KIND[k]).join(", ") : "Not in use";
  const left = s.state === "worn" ? "worn out" : `${km(s.left_km)} left`;
  return (
    <li className="item plant">
      <span className={`item__dot ${s.retired_on ? "" : DOT[s.state]}`} aria-hidden="true" />
      <button type="button" className="item__text house__pick" aria-label={`Edit ${s.name}`} onClick={onEdit}>
        <span className="item__title career-wrap">{s.name}</span>
        <span className="item__subtitle career-wrap">{[now, `${km(s.km)} of ${km(s.limit_km)}`, ...(s.retired_on ? [] : [left])].join(" · ")}</span>
        <span className="career-bar" style={{ marginTop: 6 }} role="img" aria-label={`${Math.round(s.share * 100)}% worn`}>
          <span className="career-bar__fill" style={{ width: `${Math.min(100, s.share * 100)}%`, ...(s.state === "ok" ? {} : { background: s.state === "worn" ? "var(--critical)" : "var(--warning)" }) }} /></span>
      </button>
    </li>
  );
}

export function ShoesScreen() {
  useEffect(() => { document.title = "Shoes · SirisOS"; }, []);
  const res = useResource<Shoes>("shoes", () => api.get(), { staleMs: 5 * 60_000, persist: true });
  const [open, setOpen] = useState<Shoe | "new" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const d = res.data && Array.isArray(res.data.shoes) ? res.data : null;
  const active = d?.shoes.filter((s) => !s.retired_on) ?? [];
  const old = useShowMore(d?.shoes.filter((s) => s.retired_on) ?? [], 3);
  const recent = useShowMore(d?.recent ?? [], 5);
  const wore = async (key: string, shoe: string | null) => { try { res.mutate(await api.wore(key, shoe)); setError(null); } catch (e) { setError(said(e)); } };
  return (
    <>
      <PageHead eyebrow="How far each pair has gone" title="Shoes and boots"
        actions={<button type="button" className="button button--primary" disabled={!d} onClick={() => setOpen("new")}><Plus size={16} aria-hidden="true" /> Add a pair</button>} />
      <div className="stack" style={{ marginTop: 16 }}><Cards>
        {error && <p className="tone-critical" role="alert" style={{ margin: 0 }}>{error}</p>}
        {!d && <NotLoaded res={res} what="your shoes" />}
        {d && d.shoes.length === 0 && (
          <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="No shoes yet">
            <header className="widget__head"><Footprints aria-hidden="true" /><span>No shoes yet</span></header>
            <p className="muted" style={{ margin: 0 }}>Add the pair you run in, or your boots. Each one adds up your runs, walks and hikes from Apple Health, and you're told when it's worn out.</p>
          </Glass>
        )}
        {active.length > 0 && (
          <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Your shoes">
            <header className="widget__head"><Footprints aria-hidden="true" /><span>Your shoes</span></header>
            <ul className="items">{active.map((s) => <Row key={s.id} shoe={s} onEdit={() => setOpen(s)} />)}</ul>
          </Glass>
        )}
        {d && d.shoes.length > 0 && d.recent.length > 0 && (
          <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Which pair did you wear?">
            <header className="widget__head"><Route aria-hidden="true" /><span>Which pair did you wear?</span></header>
            <ul className="items">
              {recent.shown.map((w) => (
                <li key={w.key} className="item plant">
                  <span className="item__text"><span className="item__title career-wrap">{w.name}</span><span className="item__subtitle">{day(w.date)} · {w.km} km</span></span>
                  <select className="field" style={{ width: "auto", maxWidth: "50%" }} aria-label={`Shoes for ${w.name}, ${day(w.date)}`} value={w.shoe ?? ""} onChange={(e) => void wore(w.key, e.target.value || null)}>
                    <option value="">None of them</option>
                    {d.shoes.filter((s) => !s.retired_on || s.id === w.shoe).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
                  </select>
                </li>
              ))}
            </ul>
            {recent.toggle}
          </Glass>
        )}
        {old.shown.length > 0 && (
          <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Retired">
            <header className="widget__head"><Footprints aria-hidden="true" /><span>Retired</span></header>
            <ul className="items">{old.shown.map((s) => <Row key={s.id} shoe={s} onEdit={() => setOpen(s)} />)}</ul>
            {old.toggle}
          </Glass>
        )}
      </Cards></div>
      {open && d && <ShoeSheet shoe={open === "new" ? null : open} worn={d.worn_km} onClose={() => setOpen(null)} onSaved={res.mutate} />}
    </>
  );
}

function ShoeSheet({ shoe, worn, onClose, onSaved }: { shoe: Shoe | null; worn: Shoes["worn_km"]; onClose: () => void; onSaved: (d: Shoes) => void }) {
  const today = new Date().toLocaleDateString("en-CA");
  const [f, setF] = useState<ShoeFields>(() => (shoe
    ? { name: shoe.name, worn_for: shoe.worn_for, since: shoe.since, start_km: shoe.start_km, limit_km: shoe.limit_km }
    : { name: "", worn_for: ["run"], since: today, start_km: 0, limit_km: worn.run }));
  const [ownLimit, setOwnLimit] = useState(Boolean(shoe));
  const [busy, setBusy] = useState(false);
  const [sure, setSure] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const set = (more: Partial<ShoeFields>) => setF((was) => ({ ...was, ...more }));
  const pick = (k: WornFor, on: boolean) => {
    const worn_for = KINDS.filter((x) => (x === k ? on : f.worn_for.includes(x)));
    set({ worn_for, ...(ownLimit || !worn_for.length ? {} : { limit_km: Math.max(...worn_for.map((x) => worn[x])) }) });
  };
  const run = async (what: () => Promise<Shoes>) => {
    setBusy(true); setError(null);
    try { onSaved(await what()); onClose(); } catch (e) { setError(said(e)); setBusy(false); }
  };
  const save = (e: FormEvent) => { e.preventDefault(); const fields = { ...f, name: f.name.trim() }; void run(() => (shoe ? api.change(shoe.id, fields) : api.add(fields))); };
  return (
    <Sheet label={shoe ? `Edit ${shoe.name}` : "Add a pair"} onClose={onClose}>
      <form className="stack maint__form" onSubmit={save}>
        <h2 className="app-sheet__name">{shoe ? shoe.name : "Add a pair"}</h2>
        {error && <p className="tone-critical" role="alert" style={{ margin: 0, fontSize: 14 }}>{error}</p>}
        <label className="career-app__field"><span className="career-app__label">Name</span>
          <input className="field" value={f.name} maxLength={80} required placeholder="e.g. Blue Pegasus" onChange={(e) => set({ name: e.target.value })} /></label>
        {!shoe?.retired_on && (
          <fieldset className="career-app__field" style={{ border: 0, margin: 0, padding: 0 }}><legend className="career-app__label">You're wearing them for</legend>
            <div className="row" style={{ gap: 14, flexWrap: "wrap" }}>
              {KINDS.map((k) => <label key={k} className="row" style={{ gap: 6, fontSize: 14 }}><input type="checkbox" checked={f.worn_for.includes(k)} onChange={(e) => pick(k, e.target.checked)} /> {KIND[k]}</label>)}</div>
            <span className="muted" style={{ fontSize: 13 }}>New ones go to this pair. Any other pair you wore for the same keeps what it's done.</span></fieldset>
        )}
        <label className="career-app__field"><span className="career-app__label">In use since</span>
          <input className="field" type="date" max={today} required value={f.since} onChange={(e) => set({ since: e.target.value })} /></label>
        <label className="career-app__field"><span className="career-app__label">Already on them (km)</span>
          <input className="field" type="number" inputMode="decimal" min={0} max={20000} step="any" value={f.start_km || ""} placeholder="0" onChange={(e) => set({ start_km: Number(e.target.value) })} /></label>
        <label className="career-app__field"><span className="career-app__label">Worn out at (km)</span>
          <input className="field" type="number" inputMode="numeric" min={1} max={20000} step="any" required value={f.limit_km || ""} onChange={(e) => { setOwnLimit(true); set({ limit_km: Number(e.target.value) }); }} /></label>
        <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
          <button type="submit" className="button button--primary" disabled={busy || !f.name.trim() || !f.limit_km}>{busy ? "Saving…" : "Save"}</button>
          {shoe && <button type="button" className="button" disabled={busy} onClick={() => void run(() => api.change(shoe.id, { retired: !shoe.retired_on }))}>{shoe.retired_on ? "Use them again" : "Retire them"}</button>}
          {shoe && <button type="button" className="button button--small" style={{ marginLeft: "auto" }} disabled={busy} onClick={() => (sure ? void run(() => api.remove(shoe.id)) : setSure(true))}><Trash2 size={14} aria-hidden="true" /> {sure ? "Tap again to remove" : "Remove"}</button>}
        </div>
      </form>
    </Sheet>
  );
}
