import { useRef, useState } from "react";
import { Paperclip, X } from "lucide-react";
import { life } from "../api/life";
import { car, type CarFill, type CarFillInput } from "../api/pages";
import { DecimalInput } from "./DecimalInput";

/** A fuel receipt already in the logbook with nothing added to it, that a typed fill-up can take as its own. */
export type SpareReceipt = Pick<CarFill, "date" | "amount" | "where"> & { doc_id: number };

const day = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" });

/** One fill-up: its receipt, its litres and km, or both (NEXT_VERSION). To add one, or to change any fuel receipt already here. */
export function FillForm({ fill, start, last, spare = [], onSaved, onCancel }: {
  fill?: Pick<CarFill, "id" | "date" | "amount" | "where" | "litres" | "km" | "full" | "doc_id">; start: string; last?: number | null; spare?: SpareReceipt[]; onSaved: () => void; onCancel: () => void;
}) {
  const [f, setF] = useState<CarFillInput>(() => fill
    ? { date: fill.date, litres: fill.litres, amount: fill.amount, km: fill.km, full: fill.full, where: fill.where, doc_id: fill.doc_id ?? null }
    : { date: start, litres: null, amount: null, km: null, full: true, where: "", doc_id: null });
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const picker = useRef<HTMLInputElement>(null);
  const has = !!f.doc_id || !!file;
  const choose = (id: number) => {
    const r = spare.find((x) => x.doc_id === id);
    // A new one is filled in from its receipt; one you typed keeps what you typed.
    if (r) setF((x) => ({ ...x, doc_id: id, ...(fill ? {} : { date: r.date }), amount: x.amount ?? r.amount, where: x.where || r.where }));
  };
  async function save() {
    setBusy(true); setError(null);
    try {
      let body = f;
      if (file) {   // kept with your other documents; a second try doesn't keep it twice
        const doc = await life.addDocument(file);
        body = { ...f, doc_id: doc.id };
        setF(body); setFile(null);
      }
      if (fill) await car.changeFill(fill.id, body); else await car.fill(body);
      onSaved();
    } catch (e) { setError(e instanceof Error ? e.message : "Couldn't save it."); } finally { setBusy(false); }
  }
  return (
    <form className="stack" style={{ gap: 8 }} aria-label={fill ? "Change the fill-up" : "Add a fill-up"} onSubmit={(e) => { e.preventDefault(); void save(); }}>
      <div className="form-grid">
        <label className="form-field">Date<input className="field" type="date" value={f.date} onChange={(e) => setF({ ...f, date: e.target.value })} /></label>
        <label className="form-field">Odometer (km)<DecimalInput className="field" value={f.km} placeholder={last ? `Last ${last.toLocaleString()}` : ""} onValue={(km) => setF({ ...f, km })} /></label>
        <label className="form-field">Litres<DecimalInput className="field" value={f.litres} onValue={(litres) => setF({ ...f, litres })} /></label>
        <label className="form-field">Cost ($)<DecimalInput className="field" value={f.amount} onValue={(amount) => setF({ ...f, amount })} /></label>
        <label className="form-field">Where<input className="field" value={f.where} maxLength={120} onChange={(e) => setF({ ...f, where: e.target.value })} /></label>
      </div>
      <label className="row" style={{ gap: 8 }}><input type="checkbox" checked={f.full} onChange={(e) => setF({ ...f, full: e.target.checked })} /> Filled to the top</label>
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }} role="group" aria-label="Receipt">
        <input ref={picker} type="file" accept="image/*,application/pdf" hidden aria-label="Fuel receipt file"
          onChange={(e) => { const one = e.target.files?.[0]; if (one) { setFile(one); setF({ ...f, doc_id: null }); } }} />
        {has ? <>
          <span className="chip"><Paperclip size={13} aria-hidden="true" /> {file ? file.name : "Receipt attached"}</span>
          <button type="button" className="button button--small button--quiet" onClick={() => { setFile(null); setF({ ...f, doc_id: null }); if (picker.current) picker.current.value = ""; }}><X size={14} aria-hidden="true" /> Take off</button>
        </> : <>
          <button type="button" className="button button--small" onClick={() => picker.current?.click()}><Paperclip size={14} aria-hidden="true" /> Add a photo or PDF</button>
          {spare.length > 0 && <select className="field" style={{ flex: "1 1 180px" }} aria-label="Or a receipt already here" value="" onChange={(e) => choose(Number(e.target.value))}>
            <option value="">Or a receipt already here…</option>
            {spare.map((r) => <option key={r.doc_id} value={r.doc_id}>{`${day(r.date)} · ${r.where}${r.amount != null ? ` · $${r.amount.toFixed(2)}` : ""}`}</option>)}
          </select>}
        </>}
      </div>
      <p className="muted" style={{ margin: 0, fontSize: 13 }}>Leave out what you don't have: you can add the receipt, litres or km later. It's one cost either way.</p>
      {error && <p role="alert" className="tone-critical" style={{ margin: 0 }}>{error}</p>}
      <div className="row" style={{ gap: 8 }}>
        <button type="submit" className="button button--small button--primary" disabled={busy || !f.date || (!f.amount && !has)}>{busy ? "Saving…" : "Save"}</button>
        <button type="button" className="button button--small" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}
