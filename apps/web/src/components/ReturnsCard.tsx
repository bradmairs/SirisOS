import { List } from "./List";
import { useEffect, useRef, useState } from "react";
import { Undo2 } from "lucide-react";
import { returnsApi, type ReturnWindow } from "../api/everyday";
import { refreshResource, useResource } from "../api/resource";
import { Glass } from "./Glass";
import { ReceiptSheet } from "./ReceiptSheet";
import { RowDelete, without } from "./RowDelete";

const FROM: Record<ReturnWindow["from"], string> = {
  receipt: "from the receipt", usual: "the shop's usual change-of-mind period: check its terms", yours: "your date",
};

function left(w: ReturnWindow): string {
  if (w.state === "keeping") return "Keeping it";
  if (w.state === "returned") return "Returned";
  if (w.days_left < 0) return "Window closed";
  if (w.days_left === 0) return "Last day today";
  if (w.days_left === 1) return "Last day tomorrow";
  return `${w.days_left} days left`;
}

function niceDate(iso: string): string {
  return new Date(`${iso}T12:00:00`).toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" });
}

/** 12.18: how long you've got to take things back, from kept receipts. */
export function ReturnsCard() {
  const list = useResource("returns", () => returnsApi.list(), { staleMs: 60_000 });
  const [editing, setEditing] = useState<string | null>(null);
  const [by, setBy] = useState("");
  const [seen, setSeen] = useState<ReturnWindow | null>(null);
  const ref = useRef<HTMLElement>(null);
  const [gone, setGone] = useState<Set<string | number>>(new Set());  // 12.60: deleted, waiting on Undo
  const windows = without(list.data?.windows, gone, (w) => w.id);
  useEffect(() => {
    if (new URLSearchParams(window.location.search).get("view") === "returns" && windows.length) ref.current?.scrollIntoView?.({ block: "start" });
  }, [windows.length]);
  if (!windows.length) return null;
  const change = async (id: string, c: { by?: string; state?: "keeping" | "returned" | "" }) => {
    await returnsApi.change(id, c).catch(() => undefined);
    setEditing(null);
    refreshResource("returns");
  };
  return (
    <Glass as="section" ref={ref} className="widget" style={{ minHeight: 0 }} aria-label="Return windows">
      <header className="widget__head"><Undo2 aria-hidden="true" /><span>Return windows</span></header>
      <List className="everyday-list">
        {windows.map((w) => (
          <li key={w.id} className="everyday-row">
            <div className="everyday-row__main">
              <button type="button" className="item__open" aria-haspopup="dialog" onClick={() => setSeen(w)}><strong>{w.shop}</strong>: {w.title}{w.amount ? ` ($${w.amount.toFixed(2)})` : ""}</button>
              <span className="item__subtitle" style={{ display: "block" }}>
                <span className={w.open && w.days_left <= 3 ? "tone-warning" : undefined}>{left(w)}</span>
                {w.open && <> · by {niceDate(w.by)} ({FROM[w.from]})</>}
              </span>
              {editing === w.id && (
                <div className="row" style={{ gap: 6, marginTop: 6 }}>
                  <input className="field" type="date" aria-label={`Return by, ${w.title}`} value={by} onChange={(e) => setBy(e.target.value)} />
                  <button type="button" className="button button--small button--primary" disabled={!by} onClick={() => change(w.id, { by })}>Save</button>
                  <button type="button" className="button button--small" onClick={() => setEditing(null)}>Cancel</button>
                </div>
              )}
            </div>
            <div className="everyday-row__actions">
              {w.state ? <button type="button" className="chip chip--button" onClick={() => change(w.id, { state: "" })}>Undo</button> : (
                <>
                  <button type="button" className="chip chip--button" onClick={() => change(w.id, { state: "keeping" })}>Keeping it</button>
                  <button type="button" className="chip chip--button" onClick={() => change(w.id, { state: "returned" })}>Returned</button>
                  <button type="button" className="chip chip--button" onClick={() => { setEditing(w.id); setBy(w.by); }}>Change date</button>
                </>
              )}
              <RowDelete name={`the return window for ${w.title}`} what={`Deleted the return window for ${w.title} (the receipt stays)`}
                run={async () => { await returnsApi.change(w.id, { state: "removed" }); refreshResource("returns"); }}
                hide={() => setGone((g) => new Set(g).add(w.id))} restore={() => setGone((g) => { const n = new Set(g); n.delete(w.id); return n; })} />
            </div>
          </li>
        ))}
      </List>
      {seen && <ReceiptSheet id={Number(seen.id)} name={seen.title} onClose={() => setSeen(null)} />}
      <p className="muted" style={{ margin: 0, fontSize: 12 }}>A notification three days before a window closes. Usual periods are a guide; the shop's own terms win.</p>
    </Glass>
  );
}
