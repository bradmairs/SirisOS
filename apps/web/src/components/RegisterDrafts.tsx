import { useState } from "react";
import { NotebookPen } from "lucide-react";
import { dayText, register, saying, type Draft, type Drafts, type Kind, type Register } from "../api/register";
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

/** What SirisAI noticed for the register (NEXT_VERSION): you fill in the rest, or turn it down. On Home it stays away on days off. */
export function RegisterDrafts({ home = false }: { home?: boolean }) {
  const res = useDrafts();
  const [open, setOpen] = useState<Draft | null>(null);
  const [later, setLater] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const d = res.data;
  const list = home ? (d?.ask ? d.drafts.filter((x) => !later.includes(x.id)) : []) : d?.drafts ?? [];
  const gone = (id: string) => res.mutate({ ask: d?.ask ?? false, drafts: (d?.drafts ?? []).filter((x) => x.id !== id) });
  async function decline(x: Draft) {
    setError(null);
    try { await register.decline(x.id); gone(x.id); } catch (e) { setError(e instanceof Error ? e.message : "Couldn't turn it down."); }
  }
  if (!list.length && !open) return null;
  const shown = home ? list.slice(0, 1) : list;
  return (
    <Glass as="section" className="widget smart-card" style={{ minHeight: 0, ...(home ? { marginTop: 14 } : {}) }} aria-label="For your register">
      <header className="widget__head"><NotebookPen aria-hidden="true" /><span>For your register</span></header>
      <ul className="items">
        {shown.map((x) => (
          <li key={x.id} className="register-draft">
            <p style={{ margin: 0, overflowWrap: "anywhere" }}>{x.fields.description ?? x.fields.learning ?? x.fields.advice}</p>
            <p className="muted" style={{ margin: "2px 0 8px", fontSize: 13 }}>{[{ decision: "A decision", learning: "Something you learned", advice: "Some advice" }[x.kind] ?? x.kind, x.where, dayText(x.on)].filter(Boolean).join(" · ")}</p>
            <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
              <button type="button" className="button button--small button--primary" onClick={() => setOpen(x)}>Fill in the rest</button>
              <button type="button" className="button button--small" onClick={() => void decline(x)}>Not this one</button>
              {home && <button type="button" className="button button--small button--quiet" onClick={() => setLater([...later, x.id])}>Later</button>}
            </div>
          </li>
        ))}
      </ul>
      {home && list.length > 1 && <p className="muted" style={{ margin: "8px 0 0", fontSize: 13 }}>{list.length - 1} more after this.</p>}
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
      {kind ? <RegisterForm kind={kind} start={start} first={[kind.main, ...x.missing]} known={knownFrom(reg.data!)} label={kind.note ? "Save the note" : "Add to the register"} hint={kind.note ? NOTE_HINT : undefined} onCancel={onClose}
        save={async (fields) => {
          const r = await register.finish(x.id, x.kind, fields);
          refreshResource("register");
          say(r.note ? `Saved in Siris: ${r.note}` : "Added to the register.", true);
          onDone();
        }} /> : <p className="muted">{reg.error ? "Couldn't load the register. Try again in a moment." : "Loading…"}</p>}
    </Sheet>
  );
}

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
