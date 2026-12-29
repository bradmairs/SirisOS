import { PhotoReceiptsCard } from "./PhotoReceiptsCard";
import { List } from "../components/List";
import { useEffect, useRef, useState } from "react";
import { fileData, keep, unreachable } from "../api/outbox";
import { FileText, Mail, Plane, Receipt, Trash2, Upload } from "lucide-react";
import { Link } from "react-router-dom";
import { useResource } from "../api/resource";
import { life, type Bill, type Doc, type FromEmail, type Trip } from "../api/life";
import { Glass } from "../components/Glass";
import { categoryOf, LatestThenGrouped } from "../components/Grouped";
import { Priced, noPrice } from "../components/Priced";
import { ReceiptView } from "./ReceiptView";
import { AddReceipt } from "../components/AddReceipt";
import { ReturnsCard } from "../components/ReturnsCard";
import { SaveButton } from "../components/SaveButton";
import { RenewalsCard } from "./RenewalsCard";
import { RowDelete, without } from "../components/RowDelete";
import { Cards } from "../components/WidgetBoundary";
import { NotLoaded } from "../components/NotLoaded";

function day(iso: string) {
  return new Date(iso.length <= 10 ? `${iso}T00:00:00` : iso).toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" });
}

const money = (n: number | null | undefined) => (n == null ? "" : `$${n.toFixed(2)}`);

/** Letters and bills (7.3): add a photo or PDF, and SirisAI reads it, files it in Siris and reminds you of what's due. */
export function DocumentsCard() {
  const [q, setQ] = useState("");
  const { data, error, reload } = useResource(`life:documents:${q}`, () => life.documents(q), { staleMs: 30_000 });
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<{ tone: "good" | "critical"; text: string } | null>(null);
  const [open, setOpen] = useState<Doc | null>(null);
  const [gone, setGone] = useState<Set<string | number>>(new Set());  // 12.60: deleted, waiting on Undo
  const picker = useRef<HTMLInputElement>(null);

  async function add(file: File) {
    setBusy(true);
    setNote(null);
    try {
      let doc: Awaited<ReturnType<typeof life.addDocument>>;
      try { doc = await life.addDocument(file); } catch (e) {
        // No signal (8.9): a photo of a receipt is kept on the phone and filed when SirisOS is back.
        if (unreachable(e) && keep({ kind: "document", name: file.name, type: file.type, data: await fileData(file) })) {
          setNote({ tone: "good", text: `Saved "${file.name}" on this phone: it's filed when SirisOS is back.` });
          return;
        }
        throw e;
      }
      const due = doc.due[0];
      setNote({
        tone: "good",
        text: `Filed "${doc.title}".` + (due ? ` Due ${day(due.date)}${due.amount ? ` (${money(due.amount)})` : ""}; ${doc.reminders ?? 0} reminders set.` : ""),
      });
      await reload(true);
    } catch (e) {
      setNote({ tone: "critical", text: e instanceof Error ? e.message.replace(/^SirisAI: /, "") : String(e) });
    } finally {
      setBusy(false);
      if (picker.current) picker.current.value = "";
    }
  }

  async function remove(doc: Doc) {
    await life.deleteDocument(doc.id);
    setOpen(null);
    await reload(true);
  }

  return (
    <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Letters and bills">
      <header className="widget__head"><FileText aria-hidden="true" /><span>Letters and bills</span>
        <button type="button" className="button button--small" style={{ marginLeft: "auto" }} disabled={busy} onClick={() => picker.current?.click()}>
          <Upload size={14} aria-hidden="true" /> {busy ? "Reading…" : "Add"}
        </button>
        <input ref={picker} type="file" hidden accept="application/pdf,image/*,text/plain" capture="environment" aria-label="Choose a letter or bill"
          onChange={(e) => { const f = e.target.files?.[0]; if (f) add(f); }} />
      </header>
      <p className="muted" style={{ margin: 0, fontSize: 14 }}>A photo or PDF of a letter, bill or form. It's read on your own server, filed in Siris, and you're reminded before anything's due.</p>
      {note && <p className={`tone-${note.tone}`} role={note.tone === "critical" ? "alert" : "status"} style={{ margin: 0 }}>{note.text}</p>}
      <input className="field" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Find a letter" aria-label="Find a letter" />
      <NotLoaded res={{ data, error, reload }} what="your letters" />
      {data && data.length === 0 ? (
        <p className="muted" style={{ margin: 0, fontSize: 14 }}>{q ? "Nothing matches." : "None yet."}</p>
      ) : (
        <List className="items">
          {without(data, gone, (d) => d.id).map((d) => (
            <li key={d.id}>
              <div className="row-with-delete">
                <button type="button" className="item item--button" onClick={async () => setOpen(open?.id === d.id ? null : await life.document(d.id))}>
                  <span className="item__text">
                    <div className="item__title">{d.title}</div>
                    <div className="item__subtitle">
                      {[d.sender, day(d.added_at), d.due[0] ? `due ${day(d.due[0].date)}${d.due[0].amount ? ` ${money(d.due[0].amount)}` : ""}` : ""].filter(Boolean).join(" · ")}
                    </div>
                  </span>
                </button>
                <RowDelete name={d.title} run={async () => { await life.deleteDocument(d.id); await reload(true); }}
                  hide={() => setGone((g) => new Set(g).add(d.id))} restore={() => setGone((g) => { const n = new Set(g); n.delete(d.id); return n; })} />
              </div>
              {open?.id === d.id && (
                <div style={{ padding: "4px 12px 12px" }}>
                  <p style={{ margin: "0 0 8px" }}>{open.summary}</p>
                  {open.note_title && <p className="muted" style={{ margin: "0 0 8px", fontSize: 13 }}>In Siris as "{open.note_title}".</p>}
                  <button type="button" className="button button--small" onClick={() => remove(open)}><Trash2 size={14} aria-hidden="true" /> Remove</button>
                </div>
              )}
            </li>
          ))}
        </List>
      )}
    </Glass>
  );
}

function foundText(r: FromEmail): string {
  if (r.skipped) return `Not checked: ${r.skipped}.`;
  const names = (r.things ?? []).map((t) => t.name).join(", ");
  return [
    `Read ${r.read ?? 0} email${r.read === 1 ? "" : "s"}, kept ${r.kept ?? 0} receipt${r.kept === 1 ? "" : "s"}.`,
    r.added ? `Added to Things: ${names}.` : "",
    r.linked ? `Linked ${r.linked} thing${r.linked === 1 ? "" : "s"} already there to ${r.linked === 1 ? "its receipt" : "their receipts"}.` : "",
    r.more ? `${r.more} more to read: check again, or they'll be read over the coming mornings.` : "",
    r.problem ? `Stopped early: ${r.problem}.` : "",
  ].filter(Boolean).join(" ");
}

/** The financial year (July to June) that `day` is in, as [start, end]. */
export function financialYear(day: Date, back = 0): [string, string] {
  const first = (day.getMonth() >= 6 ? day.getFullYear() : day.getFullYear() - 1) - back;
  return [`${first}-07-01`, `${first + 1}-06-30`];
}

/** 11.8.0: receipts as a zip, for tax time or a claim: these ones (a search), or a financial year's. */
function DownloadReceipts({ q, count }: { q: string; count: number }) {
  const [range, setRange] = useState<"shown" | "fy" | "lastfy">("shown");
  const [saved, setSaved] = useState<string | null>(null);
  const [start, end] = range === "shown" ? ["", ""] : financialYear(new Date(), range === "lastfy" ? 1 : 0);
  const fy = (back: number) => { const [a, b] = financialYear(new Date(), back); return `${a.slice(0, 4)}–${b.slice(2, 4)}`; };
  return (
    <div className="row" style={{ gap: 8, flexWrap: "wrap", alignItems: "center" }}>
      <select className="field" style={{ width: "auto", fontSize: 14, padding: "6px 10px" }} value={range} aria-label="Which receipts to download"
        onChange={(e) => { setRange(e.target.value as typeof range); setSaved(null); }}>
        <option value="shown">{q ? `These ${count}` : `All ${count}`}</option>
        <option value="fy">This financial year ({fy(0)})</option>
        <option value="lastfy">Last financial year ({fy(1)})</option>
      </select>
      <SaveButton label="Download" get={() => life.downloadReceipts({ q: range === "shown" ? q : "", start, end })} done={(name) => setSaved(`Saved ${name}`)} />
      {saved && <span className="muted" role="status" style={{ fontSize: 13 }}>{saved}: each receipt, named by date and shop, and a list of them (receipts.csv).</span>}
    </div>
  );
}

/** Receipts kept from email (SirisOS 8.1, SirisAI 5.31), each with the email and attachments as they came.
 * Bills and subscriptions looks ahead at what's due; this looks back at what you bought. */
const dollars = (n: number) => `$${n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

export function ReceiptsCard() {
  const { data } = useResource("life:email", () => life.email(), { staleMs: 60_000 });
  const [q, setQ] = useState("");
  const list = useResource(`life:receipts:${q}`, () => life.receipts(q), { staleMs: 30_000 });
  const [open, setOpen] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const [gone, setGone] = useState<Set<string | number>>(new Set());  // 12.60: deleted, waiting on Undo

  async function check(days: number) {
    setBusy(true);
    setNote(null);
    try {
      setNote(foundText(await life.thingsFromEmail(days)));
      await list.reload(true).catch(() => undefined);  // the check's result still stands
    } catch (e) {
      setNote(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  const receipts = without(list.data, gone, (d) => d.id);
  return (
    <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Receipts">
      <header className="widget__head"><Mail aria-hidden="true" /><span>Receipts{receipts.length ? ` (${receipts.length})` : ""}</span>
        <span className="row" style={{ marginLeft: "auto", gap: 6, flexWrap: "wrap", justifyContent: "flex-end" }}>
          {data?.connected && <button type="button" className="button button--small" disabled={busy} onClick={() => check(30)}>{busy ? "Reading…" : "Check email"}</button>}
        </span>
      </header>
      <div className="add-receipt"><AddReceipt label="Add a receipt" onAdded={() => void list.reload(true).catch(() => undefined)} /></div>
      <p className="muted" style={{ margin: 0, fontSize: 13 }}>Take a photo of a paper receipt or choose a PDF. What you bought goes in <Link to="/things">Things</Link> with its warranty; food and consumables are left out.</p>
      <NotLoaded res={list} what="your receipts" />
      {data && !data.connected && (
        <p className="muted" style={{ margin: 0, fontSize: 14 }}>Email isn't connected yet. Once it is, your receipts are kept here and what you buy shows up in Things, with its warranty. Connecting is done on the server: run scripts/setup_gmail.sh in SirisAI's folder.</p>
      )}
      {data?.connected && (
        <>
          <p className="muted" style={{ margin: 0, fontSize: 14 }}>Looks through all of {data.address} each morning, except Spam and Trash, without changing anything in it. Everything in your {data.label || "Receipts"} folder is kept. What you buy also goes in <Link to="/things">Things</Link>: appliances, electronics, tools and furniture, not food or consumables.</p>
          <button type="button" className="chip chip--button" style={{ alignSelf: "flex-start" }} disabled={busy} onClick={() => check(365)}>Look back a year</button>
        </>
      )}
      {note && <p className="muted" role="status" style={{ margin: 0, fontSize: 14 }}>{note}</p>}
      {!note && data?.last && <p className="muted" style={{ margin: 0, fontSize: 13 }}>Last check: {foundText(data.last)}</p>}
      {(receipts.length > 0 || q) && <input className="field" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Find a receipt" aria-label="Find a receipt" />}
      {q && list.data && receipts.length === 0 && <p className="muted" style={{ margin: 0, fontSize: 14 }}>Nothing matches.</p>}
      {receipts.length > 0 && <DownloadReceipts q={q} count={receipts.length} />}
      {receipts.length > 0 && (
        <LatestThenGrouped items={receipts} label="receipts" latest={q ? Number.MAX_SAFE_INTEGER : 5} newest={(a, b) => b.added_at.localeCompare(a.added_at)}
          category={(d) => categoryOf(d.title, d.sender)} render={(d) => (
            <li key={d.id}>
              <div className="row-with-delete">
                <button type="button" className="item item--button" aria-expanded={open === d.id} onClick={() => setOpen(open === d.id ? null : d.id)}>
                  <span className="item__text">
                    {d.total === undefined ? <div className="item__title">{d.title}</div>
                      : <Priced name={d.title} price={d.total != null ? dollars(d.total) : noPrice(d.no_total)} quiet={d.total == null} />}
                    <div className="item__subtitle">{(d.total_from === "summary" ? d.summary.replace(/, ?\$[\d,.]+$/, "") : d.summary) || d.sender}</div>
                  </span>
                </button>
                <RowDelete name={d.title} what={`Deleted the receipt ${d.title} (it stays in your email)`} run={async () => { await life.deleteDocument(d.id); await list.reload(true); }}
                  hide={() => setGone((g) => new Set(g).add(d.id))} restore={() => setGone((g) => { const n = new Set(g); n.delete(d.id); return n; })} />
              </div>
              {open === d.id && <div style={{ padding: "4px 12px 12px" }}><ReceiptView id={d.id} onRemoved={() => { setOpen(null); void list.reload(true); }} /></div>}
            </li>
          )} />
      )}
    </Glass>
  );
}

const BILL_KIND: Record<Bill["kind"], string> = { renewal: "Renews", trial_ending: "Trial ending", price_rise: "Price rise", bill_due: "Bill due" };

/** Renewals, trials ending, price rises and bills due, found in email (7.3). */
export function BillsCard() {
  const { data, error, reload } = useResource("life:bills", () => life.bills(), { staleMs: 60_000 });
  const [gone, setGone] = useState<Set<string | number>>(new Set());  // 12.60: deleted, waiting on Undo
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);

  async function scan() {
    setBusy(true);
    try {
      const r = await life.scanBills();
      setNote(r.skipped ? `Not checked: ${r.skipped}.` : `Looked at ${r.looked_at} emails, ${r.added} new.`);
      await reload(true);
    } catch (e) {
      setNote(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function mark(bill: Bill, status: "done" | "ignored") {
    await life.setBill(bill.id, status);
    await reload(true);
  }

  return (
    <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Bills and subscriptions">
      <header className="widget__head"><Receipt aria-hidden="true" /><span>Bills and subscriptions</span>
        <button type="button" className="button button--small" style={{ marginLeft: "auto" }} disabled={busy} onClick={scan}>{busy ? "Checking…" : "Check email"}</button>
      </header>
      {note && <p className="muted" role="status" style={{ margin: 0, fontSize: 14 }}>{note}</p>}
      <NotLoaded res={{ data, error, reload }} what="your bills" />
      {data && data.length === 0 ? (
        <p className="muted" style={{ margin: 0, fontSize: 14 }}>Nothing renewing or due in your email.</p>
      ) : (
        <List className="items">
          {without(data, gone, (b) => b.id).map((b) => (
            <li key={b.id} className="item">
              <span className="item__text">
                <div className="item__title">{b.label}</div>
                <div className="item__subtitle">{BILL_KIND[b.kind]} · {b.subject}</div>
              </span>
              <span className="row" style={{ gap: 6 }}>
                <button type="button" className="button button--small" onClick={() => mark(b, "done")}>Done</button>
                <button type="button" className="button button--small" onClick={() => mark(b, "ignored")}>Ignore</button>
                <RowDelete name={b.label} run={async () => { await life.deleteBill(b.id); await reload(true); }}
                  hide={() => setGone((g) => new Set(g).add(b.id))} restore={() => setGone((g) => { const n = new Set(g); n.delete(b.id); return n; })} />
              </span>
            </li>
          ))}
        </List>
      )}
    </Glass>
  );
}

function TripRow({ trip, onAway, remove }: { trip: Trip; onAway: (on: boolean) => Promise<void>; remove: React.ReactNode }) {
  const highs = trip.weather.map((w) => w.high_c).filter((v): v is number => v != null);
  const lows = trip.weather.map((w) => w.low_c).filter((v): v is number => v != null);
  return (
    <li className="item" style={{ display: "block" }}>
      <div className="row-with-delete">
        <div className="item__title" style={{ flex: 1, minWidth: 0 }}>{trip.destination} · {day(trip.start)}{trip.nights ? `, ${trip.nights} night${trip.nights === 1 ? "" : "s"}` : ""}</div>
        {remove}
      </div>
      {highs.length > 0 && <div className="item__subtitle">{Math.round(Math.min(...lows))}–{Math.round(Math.max(...highs))}°C there</div>}
      <p style={{ margin: "6px 0", fontSize: 14 }}><strong>Pack:</strong> {trip.packing.join(", ")}</p>
      <p className="muted" style={{ margin: "0 0 8px", fontSize: 14 }}><strong>House:</strong> {trip.house.join("; ")}</p>
      <label className="row" style={{ gap: 8, fontSize: 14 }}>
        <input type="checkbox" checked={trip.away_mode} onChange={(e) => onAway(e.target.checked)} />
        Away while I'm gone (doors stay locked when you're back)
      </label>
    </li>
  );
}

/** Trips in the calendar, with the weather there and what to pack (7.3). */
export function TravelCard() {
  const { data, error, reload } = useResource("life:travel", () => life.travel(), { staleMs: 10 * 60_000 });
  const [gone, setGone] = useState<Set<string | number>>(new Set());  // 12.60: deleted, waiting on Undo
  async function away(on: boolean) {
    await life.away(on);
    await reload(true);
  }
  return (
    <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Trips">
      <header className="widget__head"><Plane aria-hidden="true" /><span>Trips</span></header>
      <NotLoaded res={{ data, error, reload }} what="your trips" />
      {data && data.length === 0 ? (
        <p className="muted" style={{ margin: 0, fontSize: 14 }}>No trips in the calendar for the next three weeks.</p>
      ) : (
        <List className="items">{without(data, gone, (t) => t.key).map((t) => <TripRow key={t.key} trip={t} onAway={away} remove={
          <RowDelete name={`the trip to ${t.destination}`} what={`Took the trip to ${t.destination} off (it stays in your calendar)`}
            run={async () => { await life.hideTrip(t.key); await reload(true); }} hide={() => setGone((g) => new Set(g).add(t.key))} restore={() => setGone((g) => { const n = new Set(g); n.delete(t.key); return n; })} />} />)}</List>
      )}
    </Glass>
  );
}

export function LifeScreen() {
  useEffect(() => {
    document.title = "Life Admin · SirisOS";
  }, []);
  return (
    <>
      <header className="page-head">
        <div>
          <p className="page-head__eyebrow">From SirisAI</p>
          <h1 className="page-head__title">Life Admin</h1>
        </div>
      </header>
      <div className="stack" style={{ marginTop: 16 }}><Cards>
        <DocumentsCard />
        <BillsCard />
        <RenewalsCard />
        <ReturnsCard />
        <ReceiptsCard />
        <PhotoReceiptsCard />
        <TravelCard />
      </Cards></div>
    </>
  );
}
