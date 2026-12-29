import { useState } from "react";
import { Copy } from "lucide-react";
import { tax, type TwiceEntry, type TwicePair } from "../api/tax";
import { Glass } from "./Glass";
import { List } from "./List";
import { ReceiptSheet } from "./ReceiptSheet";

const money = (n: number) => `$${n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const day = (iso: string) => new Date(`${iso.slice(0, 10)}T00:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" });
const PLACE = { car: "Car log", claims: "Claims" };
const name = (e: TwiceEntry) => e.vendor || e.description || "No name";

/** NEXT_VERSION: entries that look like one purchase in twice, on both halves of Tax. One of each pair counts until you say. */
export function Twice({ pairs = [], onChange }: { pairs?: TwicePair[]; onChange: () => void }) {
  const [seen, setSeen] = useState<TwiceEntry | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (!pairs.length) return null;
  const settle = async (keep: string, other: string, same: boolean) => {
    setBusy(true); setError(null);
    try { await tax.settle(keep, other, same); onChange(); } catch (e) { setError(e instanceof Error ? e.message : "Couldn't save it."); } finally { setBusy(false); }
  };
  return (
    <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Might be in twice">
      <header className="widget__head"><Copy aria-hidden="true" /><span>Might be in twice ({pairs.length})</span></header>
      <p className="muted" style={{ margin: 0, fontSize: 14 }}>Each pair counts once until you say. Nothing is removed unless you pick one to keep.</p>
      {error && <p role="alert" className="tone-critical" style={{ margin: 0, fontSize: 14 }}>{error}</p>}
      <List className="items">
        {pairs.map(({ counted: a, held: b, same_receipt }) => (
          <li key={b.id} className="stack" style={{ gap: 6, padding: "8px 0" }} aria-label={`${name(a)} and ${name(b)}`}>
            <strong>{money(a.amount)}{same_receipt ? " · the same receipt" : ""}</strong>
            {[a, b].map((e) => (
              <div key={e.id} className="row" style={{ gap: 8, justifyContent: "space-between" }}>
                <span className="item__subtitle" style={{ whiteSpace: "normal", minWidth: 0 }}>{PLACE[e.where]}: {name(e)}, {day(e.date)}{e.amount !== a.amount ? `, ${money(e.amount)}` : ""} · {e === a ? "counted" : "not counted"}</span>
                {e.doc_id && <button type="button" className="chip chip--button" aria-label={`Receipt for ${name(e)} in ${PLACE[e.where]}`} onClick={() => setSeen(e)}>Receipt</button>}
              </div>
            ))}
            <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
              {a.where === b.where
                ? <button type="button" className="button button--small button--primary" disabled={busy} onClick={() => void settle(a.id, b.id, true)}>One purchase</button>
                : <>
                  <button type="button" className="button button--small button--primary" disabled={busy} onClick={() => void settle(a.id, b.id, true)}>Keep in {PLACE[a.where]}</button>
                  <button type="button" className="button button--small" disabled={busy} onClick={() => void settle(b.id, a.id, true)}>Keep in {PLACE[b.where]}</button>
                </>}
              {!same_receipt && <button type="button" className="button button--small" disabled={busy} onClick={() => void settle(a.id, b.id, false)}>Two purchases</button>}
            </div>
          </li>
        ))}
      </List>
      {seen?.doc_id && <ReceiptSheet id={seen.doc_id} name={name(seen)} onClose={() => setSeen(null)} />}
    </Glass>
  );
}
