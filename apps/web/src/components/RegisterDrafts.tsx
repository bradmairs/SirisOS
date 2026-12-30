import { useState } from "react";
import { Link } from "react-router-dom";
import { BookOpen, NotebookPen } from "lucide-react";
import { dayText, register, saying, type Draft, type Drafts, type Fields, type Kind, type Register } from "../api/register";
import { refreshResource, useResource } from "../api/resource";
import { Glass } from "./Glass";
import { RegisterForm } from "./RegisterForm";
import { Sheet } from "./Sheet";
import { say } from "./Undo";

const NONE: Drafts = { drafts: [], ask: false };
export const useDrafts = () => useResource<Drafts>("register:drafts", async () => {
  const d = await register.drafts();
  return Array.isArray(d?.drafts) ? d : NONE;
}, { staleMs: 5 * 60_000, refreshMs: 10 * 60_000, persist: false });

export const NOTE_HINT = "Saved as a note in Siris, tagged for work, and filed overnight.";
const WHAT: Record<string, string> = { decision: "A decision", advice: "Some advice", review: "A review" };

/** The note an entry was found in. */
export function NoteLink({ title }: { title: string }) {
  return <Link to={`/brain?q=${encodeURIComponent(title)}`} className="register-note"><BookOpen size={14} aria-hidden="true" /> {title}</Link>;
}

/** Entries SirisAI found, in your notes or a chat, that need more from you (12.107.0, NEXT_VERSION). They're in the register already; saving
 * one finishes it, and "Not this one" takes it out. One at a time, since a first read of your notes can find a lot. On Home it
 * stays away on days off work. */
export function RegisterDrafts({ home = false }: { home?: boolean }) {
  const res = useDrafts();
  const [open, setOpen] = useState<Draft | null>(null);
  const [later, setLater] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const d = res.data;
  const all = home && !d?.ask ? [] : d?.drafts ?? [];
  const left = all.filter((x) => !later.includes(x.id));
  const x = left[0] ?? (home ? undefined : all[0]);   // in the register, round again after the last
  const gone = (id: string) => { res.mutate({ ask: d?.ask ?? false, drafts: (d?.drafts ?? []).filter((y) => y.id !== id) }); refreshResource("register"); };
  async function decline(id: string) {
    setError(null); setBusy(true);
    try { await register.remove(id); gone(id); } catch (e) { setError(e instanceof Error ? e.message : "Couldn't take it out."); } finally { setBusy(false); }
  }
  if (!x && !open) return null;
  return (
    <Glass as="section" className="widget smart-card" style={{ minHeight: 0, ...(home ? { marginTop: 14 } : {}) }} aria-label="For your register">
      <header className="widget__head"><NotebookPen aria-hidden="true" /><span>For your register</span></header>
      {x && <>
        <p className="register-row__said" style={{ margin: 0 }}>{x.fields.description ?? x.fields.advice ?? x.fields.topic}</p>
        <p className="muted" style={{ margin: "2px 0 0", fontSize: 13 }}>{[WHAT[x.kind] ?? x.kind, x.fields.project, x.note ? null : x.where, dayText(x.fields.date ?? x.on)].filter(Boolean).join(" · ")}</p>
        {x.note && <p style={{ margin: "4px 0 0", fontSize: 13 }}><NoteLink title={x.note} /></p>}
        <div className="row" style={{ gap: 8, flexWrap: "wrap", marginTop: 10 }}>
          <button type="button" className="button button--small button--primary" onClick={() => setOpen(x)}>Fill in the rest</button>
          <button type="button" className="button button--small" disabled={busy} onClick={() => void decline(x.id)}>Not this one</button>
          {(home || all.length > 1) && <button type="button" className="button button--small button--quiet" onClick={() => setLater(left.length ? [...later, x.id] : [x.id])}>{home ? "Later" : "Next"}</button>}
        </div>
        {all.length > 1 && <p className="muted" style={{ margin: "8px 0 0", fontSize: 13 }}>{all.length} in your register need details.{home && <> <Link to="/register">See them all</Link></>}</p>}
      </>}
      {error && <p role="alert" className="tone-critical" style={{ margin: "8px 0 0" }}>{error}</p>}
      {open && <DraftSheet draft={open} onClose={() => setOpen(null)} onDone={() => { gone(open.id); setOpen(null); }} />}
    </Glass>
  );
}

function DraftSheet({ draft: x, onClose, onDone }: { draft: Draft; onClose: () => void; onDone: () => void }) {
  const reg = useResource<Register>("register", () => register.get(), { persist: false });
  const kind = reg.data?.kinds.find((k) => k.id === x.kind);
  const start = { ...x.fields, ...(!x.fields.date && x.on ? { date: x.on } : {}) };
  return (
    <Sheet label="Finish the register entry" onClose={onClose}>
      <h2 className="sheet__title">{kind ? kind.one : "For your register"}</h2>
      <p className="muted" style={{ margin: "0 0 12px", fontSize: 14 }}>From: {x.where}{x.on ? `, ${dayText(x.on)}` : ""}{x.quote ? <>: “{x.quote}”</> : "."}</p>
      {kind ? <RegisterForm kind={kind} start={start} first={[x.kind === "review" ? "topic" : kind.main, ...x.missing]} known={knownFrom(reg.data!)} label="Save" hint="Leave out what you don't know." onCancel={onClose}
        save={async (fields) => {
          await register.change(x.id, { fields: changed(fields, x.fields), done: true });
          say("Saved in the register.", true);
          onDone();
        }} /> : <p className="muted">{reg.error ? "Couldn't load the register. Try again in a moment." : "Loading…"}</p>}
    </Sheet>
  );
}

/** Only what you changed, so the rest can still follow a newer copy of the spreadsheet. */
export const changed = (now: Fields, was: Fields): Fields => Object.fromEntries(Object.entries(now).filter(([k, v]) => v !== (was[k] ?? "").trim()));

/** What's been written before in each field, for the form to offer. */
export function knownFrom(reg: Register): Record<string, string[]> {
  const out: Record<string, Set<string>> = {};
  for (const e of reg.entries) for (const [k, v] of Object.entries(e.fields)) if (v && v.length <= 60) (out[k] ??= new Set()).add(v);
  return Object.fromEntries(Object.entries(out).map(([k, v]) => [k, [...v].sort()]));
}
export const sayingOf = (reg: Register, id: string | null, kinds: Kind[] = reg.kinds) => {
  const e = reg.entries.find((x) => x.id === id);
  return e ? saying(e, kinds.find((k) => k.id === e.kind)) : "";
};
