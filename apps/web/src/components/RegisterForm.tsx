import { useId, useState } from "react";
import type { Fields, Kind } from "../api/register";

const ISO = /^\d{4}-\d{2}-\d{2}$/;
/** Ones worth offering what you've written before. */
const REPEATS = new Set(["project", "client", "topic", "area", "sector", "role", "person", "company", "reviewer", "reviewed_by", "stage"]);

/** An entry's fields, to fill in or change. `first` are put at the top (what SirisAI couldn't tell). */
export function RegisterForm({ kind, start, first = [], known = {}, save, label = "Save", onCancel, hint }: {
  kind: Kind; start: Fields; first?: string[]; known?: Record<string, string[]>; save: (fields: Fields) => Promise<void>; label?: string; onCancel?: () => void; hint?: string;
}) {
  const [f, setF] = useState<Fields>(start);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const id = useId();
  const place = (key: string) => (first.includes(key) ? first.indexOf(key) : first.length);
  const order = [...kind.fields].sort((a, b) => place(a.key) - place(b.key));
  async function go() {
    setBusy(true); setError(null);
    try { await save(Object.fromEntries(kind.fields.map((x) => [x.key, (f[x.key] ?? "").trim()]))); }
    catch (e) { setError(e instanceof Error ? e.message : "Couldn't save it."); setBusy(false); }
  }
  return (
    <form className="stack" style={{ gap: 10 }} aria-label={kind.one} onSubmit={(e) => { e.preventDefault(); void go(); }}>
      <div className="form-grid register-form">
        {order.map(({ key, label: name, type }) => {
          const value = f[key] ?? "";
          const set = (v: string) => setF((x) => ({ ...x, [key]: v }));
          const list = REPEATS.has(key) && known[key]?.length ? `${id}-${key}` : undefined;
          return (
            <label key={key} className={`form-field${type === "long" ? " register-form__long" : ""}`}>{name}
              {type === "long" ? <textarea className="field" rows={key === kind.main ? 4 : 2} value={value} maxLength={6000} onChange={(e) => set(e.target.value)} />
                /* A date from the spreadsheet that isn't one stays as the words it was. */
                : <input className="field" type={type === "date" && (!start[key] || ISO.test(start[key])) ? "date" : "text"} value={value} maxLength={6000} list={list} onChange={(e) => set(e.target.value)} />}
              {list && <datalist id={list}>{known[key].map((v) => <option key={v} value={v} />)}</datalist>}
            </label>
          );
        })}
      </div>
      {hint && <p className="muted" style={{ margin: 0, fontSize: 13 }}>{hint}</p>}
      {error && <p role="alert" className="tone-critical" style={{ margin: 0 }}>{error}</p>}
      <div className="row" style={{ gap: 8 }}>
        <button type="submit" className="button button--small button--primary" disabled={busy || (!start[kind.main] && !(f[kind.main] ?? "").trim() && !(kind.id === "review" && f.topic?.trim()))}>{busy ? "Saving…" : label}</button>
        {onCancel && <button type="button" className="button button--small" onClick={onCancel}>Cancel</button>}
      </div>
    </form>
  );
}
