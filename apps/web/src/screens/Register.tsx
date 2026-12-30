import { useDeferredValue, useEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { BookOpen, CalendarX2, FileSpreadsheet, ImagePlus, Images, NotebookPen, Pencil, Plus, Search, Trash2, X } from "lucide-react";
import { context, dayText, find, groups, pictureUrl, register as api, saying, years, type Entry, type Filter, type Kind, type NoteHit, type Picture, type Register, type Report } from "../api/register";
import { refreshResource, useResource } from "../api/resource";
import { Glass } from "../components/Glass";
import { NotLoaded } from "../components/NotLoaded";
import { PageHead } from "../components/PageHead";
import { NOTE_HINT, NoteLink, RegisterDrafts, changed, knownFrom, sayingOf, useDrafts } from "../components/RegisterDrafts";
import { RegisterForm } from "../components/RegisterForm";
import { Sheet } from "../components/Sheet";
import { say, undoable } from "../components/Undo";
import { Cards } from "../components/WidgetBoundary";

/** The work register (12.107.0): decisions, reviews, advice and learnings, to find, read, change and add to. */

const said = (e: unknown, fallback: string) => (e instanceof Error ? e.message : fallback);
const count = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
const START: Filter = { q: "", kind: "", group: "", year: "", check: false, waiting: false };
const PAGE = 60;

/** Room for the entry beside the list. */
function useWide(): boolean {
  const query = "(min-width: 1100px)";
  const [wide, setWide] = useState(() => !!window.matchMedia?.(query).matches);
  useEffect(() => {
    const m = window.matchMedia?.(query);
    const on = () => setWide(!!m?.matches);
    m?.addEventListener?.("change", on);
    return () => m?.removeEventListener?.("change", on);
  }, []);
  return wide;
}

function Pic({ picture, alt, onOpen }: { picture: Picture; alt: string; onOpen?: (url: string) => void }) {
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let live = true;
    setUrl(null); setFailed(false);
    pictureUrl(picture.id).then((u) => live && setUrl(u), () => live && setFailed(true));
    return () => { live = false; };
  }, [picture.id]);
  if (failed) return <span className="muted">This picture couldn't be loaded.</span>;
  if (!url) return <span className="register-pic register-pic--wait" role="img" aria-label="Loading the picture" />;
  if (!picture.shown) return <a className="button button--small" href={url} download={`register-${picture.id}`}>Save this picture (a kind that can't be shown here)</a>;
  const img = <img className="register-pic" src={url} alt={alt} />;
  return onOpen ? <button type="button" className="register-pic__open" aria-label={`Open ${alt.toLowerCase()}`} onClick={() => onOpen(url)}>{img}</button> : img;
}

export function RegisterScreen() {
  useEffect(() => { document.title = "Register · SirisOS"; }, []);
  const res = useResource<Register>("register", () => api.get(), { staleMs: 60_000, persist: false });
  const reg = res.data && Array.isArray(res.data.entries) ? res.data : null;
  // What SirisAI has just found is put in the register as it's asked for: show it.
  const found = useDrafts().data?.drafts;
  const entries = reg?.entries;
  useEffect(() => { if (entries && found?.some((d) => !entries.some((e) => e.id === d.id))) refreshResource("register"); }, [found]);  // eslint-disable-line react-hooks/exhaustive-deps
  const [params, setParams] = useSearchParams();
  const [f, setF] = useState<Filter>(START);
  const [more, setMore] = useState(PAGE);
  const [adding, setAdding] = useState(false);
  const [importing, setImporting] = useState(false);
  const [gone, setGone] = useState<string[]>([]);
  const wide = useWide();
  const q = useDeferredValue(f.q);
  const set = (change: Partial<Filter>) => { setF((x) => ({ ...x, ...change })); setMore(PAGE); };
  const live = useMemo(() => reg && { ...reg, entries: reg.entries.filter((e) => !gone.includes(e.id)) }, [reg, gone]);
  const known = useMemo(() => (live ? knownFrom(live) : {}), [live]);
  const list = useMemo(() => (live ? find(live, { ...f, q }) : []), [live, f, q]);
  const chosen = params.get("entry");
  const picked = live?.entries.find((e) => e.id === chosen) ?? null;
  const pick = (id: string | null) => setParams((p) => { const n = new URLSearchParams(p); if (id) n.set("entry", id); else n.delete("entry"); return n; }, { replace: true });
  const kindOf = (e: Entry) => live?.kinds.find((k) => k.id === e.kind);
  const odd = live?.entries.filter((e) => e.odd_date).length ?? 0;
  const waiting = live?.entries.filter((e) => e.waiting).length ?? 0;
  const filtered = !!(f.q || f.kind || f.group || f.year || f.check || f.waiting);

  const remove = (e: Entry) => {
    pick(null);
    undoable({ text: "Deleted the entry", hide: () => setGone((x) => [...x, e.id]), restore: () => setGone((x) => x.filter((i) => i !== e.id)), run: async () => { res.mutate(await api.remove(e.id)); if (e.waiting) refreshResource("register:drafts"); } });
  };
  const detail = picked && live && (
    <Detail key={picked.id} entry={picked} kind={kindOf(picked)} known={known} onPage={res.mutate} onDelete={() => remove(picked)} onClose={() => pick(null)} />
  );

  return (
    <>
      <PageHead eyebrow="Work" title="Register" actions={<>
        <button type="button" className="button" disabled={!reg} onClick={() => setImporting(true)}><FileSpreadsheet size={16} aria-hidden="true" /> Import</button>
        <button type="button" className="button button--primary" disabled={!reg} onClick={() => setAdding(true)}><Plus size={16} aria-hidden="true" /> Add</button>
      </>} />
      <div className="stack" style={{ marginTop: 16 }}><Cards>
        <RegisterDrafts />
        {!live && <NotLoaded res={res} what="your register" />}
        {live && live.entries.length === 0 && (
          <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Nothing in the register yet">
            <header className="widget__head"><NotebookPen aria-hidden="true" /><span>Nothing here yet</span></header>
            <p style={{ margin: "0 0 10px" }}>Bring in your spreadsheet: every sheet, column and picture comes with it. You'll see what's in it before anything is saved.</p>
            <button type="button" className="button button--primary button--small" style={{ alignSelf: "flex-start" }} onClick={() => setImporting(true)}>Import the spreadsheet</button>
          </Glass>
        )}
        {live && (live.tray.pictures.length > 0 || live.tray.rows.length > 0) && <Tray reg={live} onPage={res.mutate} />}
        {live && live.entries.length > 0 && (
          <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Find an entry">
            <div className="register-search">
              <Search size={17} aria-hidden="true" />
              <input className="field" type="search" aria-label="Search the register" placeholder="Search everything written in it" value={f.q} onChange={(e) => set({ q: e.target.value })} />
            </div>
            <div className="task-views" role="group" aria-label="Kind of entry" style={{ marginTop: 10 }}>
              {[{ id: "", label: "All" }, ...live.kinds].map((k) => {
                const n = find(live, { ...f, q, kind: k.id }).length;
                return (k.id && !live.entries.some((e) => e.kind === k.id)) ? null
                  : <button key={k.id} type="button" className="chip chip--button" aria-pressed={f.kind === k.id} onClick={() => set({ kind: k.id })}>{k.label} {n}</button>;
              })}
              {waiting > 0 && <button type="button" className="chip chip--button" aria-pressed={f.waiting} onClick={() => set({ waiting: !f.waiting })}>Needs details {waiting}</button>}
              {odd > 0 && <button type="button" className="chip chip--button" aria-pressed={f.check} onClick={() => set({ check: !f.check })}><CalendarX2 size={13} aria-hidden="true" /> Check the date {odd}</button>}
            </div>
            <div className="register-filters">
              <select className="field" aria-label="Project or area" value={f.group} onChange={(e) => set({ group: e.target.value })}>
                <option value="">Any project</option>
                {(["project", "area"] as const).map((key) => groups(live, key).length > 0 && <optgroup key={key} label={key === "project" ? "Projects" : "Areas"}>{groups(live, key).map((g) => <option key={g} value={g}>{g}</option>)}</optgroup>)}
              </select>
              <select className="field" aria-label="Year" value={f.year} onChange={(e) => set({ year: e.target.value })}>
                <option value="">Any year</option>
                {years(live).map((y) => <option key={y} value={y}>{y}</option>)}
              </select>
              {filtered && <button type="button" className="button button--small button--quiet" onClick={() => { setF(START); setMore(PAGE); }}><X size={14} aria-hidden="true" /> Clear</button>}
            </div>
          </Glass>
        )}
        {live && live.entries.length > 0 && (
          <div className={wide ? "register-two" : undefined}>
            <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Entries">
              <p className="muted" role="status" style={{ margin: "0 0 4px", fontSize: 13 }}>{filtered ? `${list.length} of ${count(live.entries.length, "entry", "entries")}` : count(live.entries.length, "entry", "entries")}</p>
              {list.length === 0 && <p className="muted" style={{ margin: 0 }}>Nothing in the register has that.</p>}
              <ul className="items">
                {list.slice(0, more).map((e) => (
                  <li key={e.id} className="register-row">
                    <button type="button" className="register-row__pick" aria-current={wide && chosen === e.id ? "true" : undefined} onClick={() => pick(e.id)}>
                      <span className="register-row__top"><span className={`register-tag register-tag--${e.kind}`}>{kindOf(e)?.one}</span><span className="muted">{context(e)}</span></span>
                      <span className="register-row__said">{saying(e, kindOf(e))}</span>
                      {(e.waiting || e.odd_date || e.pictures.length > 0) && <span className="register-row__more muted">{[e.waiting && "Needs details", e.odd_date && "Check the date", e.pictures.length > 0 && count(e.pictures.length, "picture")].filter(Boolean).join(" · ")}</span>}
                    </button>
                  </li>
                ))}
              </ul>
              {list.length > more && <button type="button" className="show-more" onClick={() => setMore(more + PAGE)}>Show {Math.min(PAGE, list.length - more)} more</button>}
              <Notes q={q} />
            </Glass>
            {wide && <Glass as="section" className="widget register-two__detail" style={{ minHeight: 0 }} aria-label="The entry">
              {detail || <p className="muted" style={{ margin: 0 }}>Choose an entry to read it here.</p>}
            </Glass>}
          </div>
        )}
      </Cards></div>
      {!wide && detail && <Sheet label="The entry" onClose={() => pick(null)}>{detail}</Sheet>}
      {adding && live && <AddSheet reg={live} known={known} start={f.kind} onClose={() => setAdding(false)} onSaved={(page, id) => { res.mutate(page); setAdding(false); if (id) { setF(START); pick(id); } }} />}
      {importing && <ImportSheet onClose={() => setImporting(false)} onDone={res.mutate} />}
    </>
  );
}

/** One entry: read, change, its pictures. */
function Detail({ entry: e, kind, known, onPage, onDelete, onClose }: { entry: Entry; kind?: Kind; known: Record<string, string[]>; onPage: (r: Register) => void; onDelete: () => void; onClose: () => void }) {
  const [editing, setEditing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [big, setBig] = useState<string | null>(null);
  const file = useRef<HTMLInputElement>(null);
  const act = async (work: Promise<Register>) => { setError(null); try { onPage(await work); } catch (x) { setError(said(x, "That didn't work.")); } };
  if (!kind) return null;
  if (editing) return (
    <>
      <h2 className="sheet__title">Change the {kind.one.toLowerCase()}</h2>
      <RegisterForm kind={kind} start={e.fields} known={known} onCancel={() => setEditing(false)} save={async (fields) => {
        const change = changed(fields, e.fields);
        if (e.waiting || Object.keys(change).length) onPage(await api.change(e.id, { fields: change, ...(e.waiting ? { done: true } : {}) }));
        if (e.waiting) refreshResource("register:drafts");
        setEditing(false);
      }} />
    </>
  );
  const rest = kind.fields.filter((x) => x.key !== kind.main && e.fields[x.key]);
  return (
    <>
      <p className="register-row__top" style={{ margin: 0 }}><span className={`register-tag register-tag--${e.kind}`}>{kind.one}{e.number ? ` ${e.number}` : ""}</span><span className="muted">{e.from === "SirisAI" ? "Noticed by SirisAI" : e.from === "Siris" ? "From your notes" : ""}{e.waiting ? " · needs details" : ""}</span></p>
      <p className="register-said">{e.fields[kind.main] || <span className="muted">No {kind.fields.find((x) => x.key === kind.main)?.label.toLowerCase()} written.</span>}</p>
      {e.odd_date && (
        <div className="register-odd">
          <span><CalendarX2 size={15} aria-hidden="true" /> {dayText(e.fields.date)}: is that right? {e.odd_date}</span>
          <span className="row" style={{ gap: 8 }}>
            <button type="button" className="button button--small" onClick={() => setEditing(true)}>Change it</button>
            <button type="button" className="button button--small button--quiet" onClick={() => void act(api.change(e.id, { date_ok: true }))}>It's right</button>
          </span>
        </div>
      )}
      {e.note && <p style={{ margin: "0 0 12px", fontSize: 14 }}><NoteLink title={e.note} /></p>}
      <dl className="register-facts">{rest.map((x) => <div key={x.key} className={x.type === "long" ? "register-facts__long" : undefined}><dt>{x.label}</dt><dd>{x.type === "date" ? dayText(e.fields[x.key]) : e.fields[x.key]}</dd></div>)}</dl>
      {e.pictures.map((p, i) => (
        <figure key={p.id} className="register-fig">
          <Pic picture={p} alt={`Picture ${i + 1}`} onOpen={setBig} />
          <figcaption className="row" style={{ gap: 8 }}>
            <button type="button" className="button button--small button--quiet" onClick={() => void act(api.place(p.id, null).then((r) => { say("It's at the top of the register, to put on another entry.", true); return r; }))}>Move it to another entry</button>
            <button type="button" className="button button--small button--quiet" onClick={() => undoable({ text: "Deleted the picture", run: async () => onPage(await api.removePicture(p.id)) })}>Delete picture</button>
          </figcaption>
        </figure>
      ))}
      {error && <p role="alert" className="tone-critical" style={{ margin: "8px 0" }}>{error}</p>}
      <div className="row" style={{ gap: 8, flexWrap: "wrap", marginTop: 12 }}>
        <button type="button" className="button button--small button--primary" onClick={() => setEditing(true)}><Pencil size={14} aria-hidden="true" /> {e.waiting ? "Fill in the rest" : "Change"}</button>
        <button type="button" className="button button--small" onClick={() => file.current?.click()}><ImagePlus size={14} aria-hidden="true" /> Add a picture</button>
        <button type="button" className="button button--small button--quiet" onClick={onDelete}><Trash2 size={14} aria-hidden="true" /> Delete</button>
        <button type="button" className="button button--small button--quiet" onClick={onClose}>Close</button>
      </div>
      <input ref={file} type="file" accept="image/*" hidden aria-label="Picture file" onChange={(x) => { const one = x.target.files?.[0]; x.target.value = ""; if (one) void act(api.addPicture(e.id, one)); }} />
      {big && <Sheet label="The picture" onClose={() => setBig(null)}><img src={big} alt="" style={{ width: "100%", borderRadius: 12 }} /></Sheet>}
    </>
  );
}

function AddSheet({ reg, known, start, onClose, onSaved }: { reg: Register; known: Record<string, string[]>; start: string; onClose: () => void; onSaved: (r: Register, id?: string) => void }) {
  const [id, setId] = useState(start || reg.kinds[0].id);
  const kind = reg.kinds.find((k) => k.id === id) ?? reg.kinds[0];
  const now = new Date();
  const today = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
  return (
    <Sheet label="Add to the register" onClose={onClose}>
      <h2 className="sheet__title">Add to the register</h2>
      <div className="task-views" role="group" aria-label="What it is" style={{ marginBottom: 12 }}>
        {reg.kinds.map((k) => <button key={k.id} type="button" className="chip chip--button" aria-pressed={kind.id === k.id} onClick={() => setId(k.id)}>{k.one}</button>)}
      </div>
      <RegisterForm key={kind.id} kind={kind} start={{ date: today }} known={known} label={kind.note ? "Save the note" : "Add it"} hint={kind.note ? NOTE_HINT : undefined} onCancel={onClose} save={async (fields) => {
        const r = await api.add(kind.id, fields);
        say(r.note ? `Saved in Siris: ${r.note}` : "Added to the register.", true);
        onSaved(r.page, r.entry);
      }} />
    </Sheet>
  );
}

/** Pictures and rows from the spreadsheet that aren't on an entry yet, one at a time. */
function Tray({ reg, onPage }: { reg: Register; onPage: (r: Register) => void }) {
  const { pictures, rows } = reg.tray;
  const [open, setOpen] = useState(false);
  const [at, setAt] = useState(0);
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const p = pictures[Math.min(at, pictures.length - 1)];
  const act = async (work: () => Promise<Register>) => {
    setBusy(true); setError(null);
    try { onPage(await work()); setQ(""); } catch (e) { setError(said(e, "That didn't work.")); } finally { setBusy(false); }
  };
  const found = q.trim() ? find(reg, { ...START, q }).slice(0, 6) : [];
  const what = [pictures.length > 0 && count(pictures.length, "picture"), rows.length > 0 && count(rows.length, "line")].filter(Boolean).join(" and ");
  return (
    <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="To put in place">
      <header className="widget__head"><Images aria-hidden="true" /><span>{what} to put in place</span></header>
      {!open ? <>
        <p className="muted" style={{ margin: "0 0 10px" }}>The spreadsheet doesn't say for sure where {pictures.length + rows.length === 1 ? "it belongs. It's" : "they belong. They're"} kept here until you say.</p>
        <button type="button" className="button button--small" style={{ alignSelf: "flex-start" }} onClick={() => setOpen(true)}>Go through them</button>
      </> : <>
        {p && <div className="register-tray">
          <div><Pic picture={p} alt="Picture to match" /></div>
          <div className="stack" style={{ gap: 10, minWidth: 0 }}>
            <p className="muted" style={{ margin: 0, fontSize: 13 }}>{p.sheet ? `From ${p.sheet}${p.row ? `, near row ${p.row}` : ""}.` : "The file doesn't say where it was."}</p>
            {p.near && <div className="stack" style={{ gap: 6 }}>
              <p style={{ margin: 0 }}>Closest entry: {sayingOf(reg, p.near)}</p>
              <button type="button" className="button button--small button--primary" style={{ alignSelf: "flex-start" }} disabled={busy} onClick={() => void act(() => api.place(p.id, p.near))}>Yes, put it there</button>
            </div>}
            <input className="field" type="search" aria-label="Find the entry it belongs to" placeholder={p.near ? "Or find another entry" : "Find its entry"} value={q} onChange={(e) => setQ(e.target.value)} />
            {found.length > 0 && <ul className="items">{found.map((e) => <li key={e.id}><button type="button" className="register-row__pick" disabled={busy} onClick={() => void act(() => api.place(p.id, e.id))}><span className="muted" style={{ fontSize: 13 }}>{context(e)}</span><span className="register-row__said">{saying(e, reg.kinds.find((k) => k.id === e.kind))}</span></button></li>)}</ul>}
            {q.trim() && found.length === 0 && <p className="muted" style={{ margin: 0 }}>No entry has that.</p>}
            <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
              {pictures.length > 1 && <button type="button" className="button button--small" onClick={() => { setAt((Math.min(at, pictures.length - 1) + 1) % pictures.length); setQ(""); }}>Next picture</button>}
              <button type="button" className="button button--small button--quiet" disabled={busy} onClick={() => undoable({ text: "Deleted the picture", run: async () => onPage(await api.removePicture(p.id)) })}>Delete it</button>
            </div>
          </div>
        </div>}
        {rows.length > 0 && <ul className="items" style={{ marginTop: p ? 12 : 0 }}>{rows.map((r) => (
          <li key={r.id} className="register-draft">
            <p style={{ margin: 0, overflowWrap: "anywhere", whiteSpace: "pre-line" }}>{r.text}</p>
            <p className="muted" style={{ margin: "2px 0 8px", fontSize: 13 }}>From {r.sheet}, row {r.row}: not a numbered entry</p>
            <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
              <select className="field" style={{ flex: "0 1 200px" }} aria-label={`Make "${r.text.slice(0, 40)}" an entry`} value="" disabled={busy} onChange={(e) => void act(() => api.row(r.id, e.target.value))}>
                <option value="">Make it an entry…</option>
                {reg.kinds.map((k) => <option key={k.id} value={k.id}>{k.one}</option>)}
              </select>
              <button type="button" className="button button--small button--quiet" disabled={busy} onClick={() => void act(() => api.row(r.id, null))}>Not needed</button>
            </div>
          </li>
        ))}</ul>}
        {error && <p role="alert" className="tone-critical" style={{ margin: "8px 0 0" }}>{error}</p>}
        <button type="button" className="button button--small button--quiet" style={{ alignSelf: "flex-start", marginTop: 10 }} onClick={() => setOpen(false)}>Leave the rest for later</button>
      </>}
    </Glass>
  );
}

/** Your own notes on the same thing, since new learnings and advice go there. */
function Notes({ q }: { q: string }) {
  const [got, setGot] = useState<{ q: string; notes: NoteHit[]; reached: boolean } | null>(null);
  const text = q.trim();
  useEffect(() => {
    if (text.length < 3) { setGot(null); return; }
    let live = true;
    const timer = window.setTimeout(() => { api.notes(text).then((r) => live && setGot({ q: text, notes: r.notes ?? [], reached: r.reached }), () => live && setGot({ q: text, notes: [], reached: false })); }, 450);
    return () => { live = false; window.clearTimeout(timer); };
  }, [text]);
  if (!got || got.q !== text || (got.reached && got.notes.length === 0)) return null;
  return (
    <section aria-label="In your notes" style={{ marginTop: 14 }}>
      <header className="widget__head"><BookOpen aria-hidden="true" /><span>In your notes</span></header>
      {!got.reached && <p className="muted" style={{ margin: 0 }}>Your notes can't be reached right now.</p>}
      <ul className="items">{[...got.notes].sort((a, b) => Number(b.work) - Number(a.work)).map((n) => (
        <li key={n.title}><Link className="register-row__pick" to={`/brain?q=${encodeURIComponent(n.title)}`}><span className="register-row__said">{n.title}</span>{n.snippet && <span className="muted" style={{ fontSize: 13, overflowWrap: "anywhere" }}>{n.snippet}</span>}</Link></li>
      ))}</ul>
    </section>
  );
}

function ImportSheet({ onClose, onDone }: { onClose: () => void; onDone: (r: Register) => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [report, setReport] = useState<Report | null>(null);
  const [done, setDone] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const picker = useRef<HTMLInputElement>(null);
  async function look(one: File) {
    setFile(one); setReport(null); setDone(false); setError(null); setBusy(true);
    try { setReport((await api.look(one)).report); } catch (e) { setError(said(e, "That file couldn't be read.")); } finally { setBusy(false); }
  }
  async function save() {
    if (!file) return;
    setBusy(true); setError(null);
    try { const r = await api.bringIn(file); setReport(r.report); setDone(true); onDone(r.page); } catch (e) { setError(said(e, "It wasn't brought in.")); } finally { setBusy(false); }
  }
  const total = (key: "new" | "changed" | "kept_yours") => report?.sheets.reduce((n, s) => n + s[key], 0) ?? 0;
  const anything = !!report && total("new") + total("changed") + report.pictures + report.rows > 0;
  return (
    <Sheet label="Import the spreadsheet" onClose={onClose}>
      <h2 className="sheet__title">Import the spreadsheet</h2>
      {!report && <p className="muted" style={{ margin: "0 0 12px" }}>Choose the Excel file (.xlsx). On your iPhone, OneDrive is under Browse once its app is installed. You'll see what's in it first. A newer copy later adds what's new and leaves your own changes alone.</p>}
      <input ref={picker} type="file" accept=".xlsx,.xlsm,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" hidden aria-label="Spreadsheet file" onChange={(e) => { const one = e.target.files?.[0]; e.target.value = ""; if (one) void look(one); }} />
      {report && <>
        <p role="status" style={{ margin: "0 0 8px" }}>{done ? "It's in." : anything ? "Here's what would come in:" : "Everything in this file is already here."}</p>
        <ul className="items">{report.sheets.map((s) => (
          <li key={s.title} className="register-draft">
            <strong>{s.title}</strong>
            <p className="muted" style={{ margin: "2px 0 0", fontSize: 14 }}>{[
              s.kind === null ? "no entries, so nothing to bring in" : count(s.new, "new entry", "new entries"), s.changed > 0 && `${s.changed} changed in the file`, s.same > 0 && `${s.same} already here`,
              s.kept_yours > 0 && `${s.kept_yours} where your own changes stay`, s.deleted > 0 && `${s.deleted} you deleted, left out`, s.pictures > 0 && count(s.pictures, "picture"), s.empty > 0 && `${count(s.empty, "numbered row")} with nothing in ${s.empty === 1 ? "it" : "them"}, skipped`,
              s.headings.length > 0 && `extra ${s.headings.length === 1 ? "column" : "columns"} kept: ${s.headings.join(", ")}`].filter(Boolean).join(" · ")}</p>
          </li>
        ))}</ul>
        {report.pictures + report.rows > 0 && <p style={{ margin: "10px 0 0", fontSize: 14 }}>{[report.pictures > 0 && count(report.pictures, "picture"), report.rows > 0 && `${count(report.rows, "line")} that ${report.rows === 1 ? "isn't an entry" : "aren't entries"}`].filter(Boolean).join(" and ")} {done ? "wait" : "will wait"} at the top of the register for you to put in place.</p>}
        {report.warnings.map((w) => <p key={w} className="tone-warning" style={{ margin: "8px 0 0", fontSize: 14 }}>{w}</p>)}
      </>}
      {error && <p role="alert" className="tone-critical" style={{ margin: "8px 0 0" }}>{error}</p>}
      <div className="row" style={{ gap: 8, marginTop: 14, flexWrap: "wrap" }}>
        {done ? <button type="button" className="button button--primary" onClick={onClose}>Done</button> : <>
          {report && anything && <button type="button" className="button button--primary" disabled={busy} onClick={() => void save()}>{busy ? "Bringing it in…" : "Bring it in"}</button>}
          <button type="button" className={`button${report ? "" : " button--primary"}`} disabled={busy} onClick={() => picker.current?.click()}>{busy && !report ? "Reading it…" : report ? "Choose another file" : "Choose the file"}</button>
          <button type="button" className="button button--quiet" onClick={onClose}>Cancel</button>
        </>}
      </div>
    </Sheet>
  );
}
