import { useEffect, useRef, useState } from "react";
import { Images } from "lucide-react";
import { useLocation } from "react-router-dom";
import { photoReceipts, type PhotoReceipt } from "../api/life";
import { useResource } from "../api/resource";
import { Glass } from "../components/Glass";
import { List } from "../components/List";
import { NotLoaded } from "../components/NotLoaded";
import { Priced } from "../components/Priced";
import { ReceiptView } from "./ReceiptView";

const day = (iso: string) => new Date(iso.length <= 10 ? `${iso}T00:00:00` : iso).toLocaleDateString(undefined, { day: "numeric", month: "short" });

function Title({ r }: { r: PhotoReceipt }) {
  if (r.shop && r.total != null) return <Priced name={r.shop} price={`$${r.total.toFixed(2)}`} />;
  return <div className="item__title">{r.shop || `Photo from ${day(r.taken)}`}</div>;
}

function line(r: PhotoReceipt) {
  if (r.state === "waiting") return r.problem ? `Waiting to be read: ${r.problem}` : "Waiting to be read";
  if (r.state === "unsure") return `${r.why ?? "Not sure about this one."} The photo stays in Photos.`;
  const photo = r.state === "deleted" ? "photo deleted" : r.state === "kept" ? "photo kept" : r.held ? `the photo stays: ${r.held}` : "photo ready to delete";
  return [r.bought && day(r.bought), r.where, r.things?.length ? r.things.join(", ") : "", photo].filter(Boolean).join(" · ");
}

/** 12.97.0: receipts the iPhone app found in Apple Photos: where each went, and which photos stayed and why. */
export function PhotoReceiptsCard() {
  const list = useResource("photo-receipts", photoReceipts, { staleMs: 30_000 });
  const [open, setOpen] = useState<string | null>(null);
  const here = useLocation().pathname === "/life/photo-receipts";
  const card = useRef<HTMLDivElement>(null);
  const loaded = !!list.data;
  useEffect(() => { if (here && loaded) card.current?.scrollIntoView?.({ block: "start" }); }, [here, loaded]);
  const data = list.data;
  return (
    <div ref={card}>
      <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="From your photos">
        <header className="widget__head"><Images aria-hidden="true" /><span>From your photos</span></header>
        <NotLoaded res={list} what="the receipts from your photos" />
        {data && !data.phone.at && (
          <p className="muted" style={{ margin: 0, fontSize: 14 }}>The SirisOS app on your iPhone can look through your photos each night for receipts, and SirisAI files them. Turn it on in the app: Settings, Receipts from Photos.</p>
        )}
        {data && !data.on && <p className="muted" style={{ margin: 0, fontSize: 14 }}>Turned off on the Jobs page (Receipts from photos).</p>}
        {data?.phone.at && data.items.length === 0 && <p className="muted" style={{ margin: 0, fontSize: 14 }}>No receipts found yet.</p>}
        {data && data.items.length > 0 && (
          <List className="items">{data.items.map((r) => (
            <li key={r.id}>
              {r.doc_id ? (
                <button type="button" className="item item--button" aria-expanded={open === r.id} onClick={() => setOpen(open === r.id ? null : r.id)}>
                  <span className="item__text"><Title r={r} /><span className="item__subtitle" style={{ whiteSpace: "normal" }}>{line(r)}</span></span>
                </button>
              ) : (
                <div className="item"><span className="item__text"><Title r={r} /><span className="item__subtitle" style={{ whiteSpace: "normal" }}>{line(r)}</span></span></div>
              )}
              {open === r.id && r.doc_id && <div style={{ padding: "4px 12px 12px" }}><ReceiptView id={r.doc_id} /></div>}
            </li>
          ))}</List>
        )}
      </Glass>
    </div>
  );
}
