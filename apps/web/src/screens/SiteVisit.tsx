import { List } from "../components/List";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Camera, HardHat, Mic, NotebookPen, Square } from "lucide-react";
import { siteVisit, type SiteVisit } from "../api/everyday";
import { projects } from "../api/projects";
import { refreshResource, useResource } from "../api/resource";
import { Glass } from "../components/Glass";
import { shrinkPhoto } from "../components/QuickCapture";
import { NotLoaded } from "../components/NotLoaded";

function clock(iso: string): string {
  return new Date(iso).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
}

/** Where the phone is, or nulls (it never holds anything up for more than a few seconds). */
async function here(): Promise<{ lat: number | null; lon: number | null }> {
  if (!("geolocation" in navigator)) return { lat: null, lon: null };
  return new Promise((resolve) => {
    const timer = window.setTimeout(() => resolve({ lat: null, lon: null }), 6000);
    navigator.geolocation.getCurrentPosition(
      (p) => { window.clearTimeout(timer); resolve({ lat: p.coords.latitude, lon: p.coords.longitude }); },
      () => { window.clearTimeout(timer); resolve({ lat: null, lon: null }); },
      { enableHighAccuracy: true, timeout: 5000, maximumAge: 60_000 },
    );
  });
}

function Photo({ visit, id, caption }: { visit: string; id: string; caption: string }) {
  const [src, setSrc] = useState<string | null>(null);
  useEffect(() => {
    let url: string | null = null;
    siteVisit.photoUrl(visit, id).then((u) => { url = u; setSrc(u); }).catch(() => setSrc(null));
    return () => { if (url) URL.revokeObjectURL(url); };
  }, [visit, id]);
  return src ? <img src={src} alt={caption || "Site photo"} /> : <div className="skeleton" style={{ aspectRatio: "1", borderRadius: 10 }} />;
}

/** 12.18: the visit on now: notes, photos and voice memos, then the drafted note on leaving. */
function Active({ v, onChange }: { v: SiteVisit; onChange: () => void }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [rec, setRec] = useState<MediaRecorder | null>(null);
  const [note, setNote] = useState(v.draft?.note ?? "");
  const [actions, setActions] = useState<string>((v.draft?.actions ?? []).join("\n"));
  const [due, setDue] = useState("");
  const file = useRef<HTMLInputElement>(null);
  useEffect(() => { if (v.draft) { setNote(v.draft.note); setActions(v.draft.actions.join("\n")); } }, [v.draft]);
  const run = async (what: string, fn: () => Promise<unknown>) => {
    setBusy(what); setMsg(null);
    try { await fn(); onChange(); } catch (e) { setMsg(e instanceof Error ? e.message : "That didn't work."); } finally { setBusy(null); }
  };
  const addPhoto = async (f: File) => run("photo", async () => {
    const [blob, at] = await Promise.all([shrinkPhoto(f).then((d) => fetch(d)).then((r) => r.blob()), here()]);
    await siteVisit.photo(blob, at);
  });
  const record = async () => {
    if (rec) { rec.stop(); setRec(null); return; }
    if (typeof MediaRecorder === "undefined" || !navigator.mediaDevices?.getUserMedia) { setMsg("This browser can't record here."); return; }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const r = new MediaRecorder(stream);
      const chunks: Blob[] = [];
      r.ondataavailable = (e) => chunks.push(e.data);
      r.onstop = () => {
        stream.getTracks().forEach((t) => t.stop());
        const type = r.mimeType || "audio/webm";
        void run("memo", () => siteVisit.memo(new Blob(chunks, { type }), type.includes("mp4") ? "memo.m4a" : "memo.webm"));
      };
      r.start();
      setRec(r);
    } catch { setMsg("The microphone isn't available."); }
  };
  return (
    <>
      <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Site visit on now">
        <header className="widget__head"><HardHat aria-hidden="true" /><span>{v.project}</span>
          <span className="widget__source">since {clock(v.started)}{v.where ? ` · ${v.where}` : ""}</span></header>
        <textarea className="field" rows={3} value={text} onChange={(e) => setText(e.target.value)} placeholder="What you see, what's agreed, what needs doing" aria-label="Site note" />
        <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
          <button type="button" className="button button--primary button--small" disabled={!text.trim() || !!busy}
            onClick={() => run("note", async () => { await siteVisit.note(text); setText(""); })}><NotebookPen size={14} aria-hidden="true" /> Add note</button>
          <button type="button" className="button button--small" disabled={!!busy} onClick={() => file.current?.click()}><Camera size={14} aria-hidden="true" /> Photo</button>
          <input ref={file} type="file" accept="image/*" capture="environment" hidden aria-label="Take a site photo"
            onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) void addPhoto(f); }} />
          <button type="button" className="button button--small" disabled={busy === "memo"} onClick={record} aria-pressed={!!rec}>
            {rec ? <><Square size={14} aria-hidden="true" /> Stop memo</> : <><Mic size={14} aria-hidden="true" /> Voice memo</>}</button>
        </div>
        {busy && <p className="muted" role="status" style={{ margin: 0, fontSize: 13 }}>{busy === "memo" ? "Transcribing…" : busy === "photo" ? "Saving the photo…" : "Saving…"}</p>}
        {msg && <p className="tone-warning" role="status" style={{ margin: 0, fontSize: 13 }}>{msg}</p>}
        {(v.notes.length > 0 || v.memos.length > 0) && (
          <List className="everyday-list">
            {[...v.notes.map((n) => ({ at: n.at, text: n.text, kind: "Note" })), ...v.memos.map((m) => ({ at: m.at, text: m.text || "(couldn't be transcribed)", kind: "Memo" }))]
              .sort((a, b) => a.at.localeCompare(b.at)).map((r) => (
                <li key={r.at + r.kind} className="everyday-row"><span className="everyday-row__main"><span className="muted">{clock(r.at)} · {r.kind}</span><br />{r.text}</span></li>
              ))}
          </List>
        )}
        {v.photos.length > 0 && <div className="site-photos">{v.photos.map((p) => <Photo key={p.id} visit={v.id} id={p.id} caption={p.caption} />)}</div>}
        {!v.draft && (
          <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
            <button type="button" className="button button--primary" disabled={!!busy || (!v.notes.length && !v.memos.length && !v.photos.length)}
              onClick={() => run("draft", () => siteVisit.finish())}>Leaving: draft the note</button>
            <button type="button" className="button button--small" disabled={!!busy} onClick={() => { if (window.confirm("Throw this visit away, with its photos?")) void run("cancel", () => siteVisit.cancel()); }}>Cancel visit</button>
          </div>
        )}
      </Glass>
      {v.draft && (
        <Glass as="section" className="widget site-actions" style={{ minHeight: 0 }} aria-label="Site visit note">
          <header className="widget__head"><NotebookPen aria-hidden="true" /><span>The site visit note</span></header>
          <textarea className="field" rows={10} value={note} onChange={(e) => setNote(e.target.value)} aria-label="The note" />
          <label className="muted" style={{ fontSize: 13 }}>Actions, one a line: each becomes a task naming {v.project}
            <textarea className="field" rows={4} value={actions} onChange={(e) => setActions(e.target.value)} aria-label="Actions" /></label>
          <label className="row" style={{ gap: 8, fontSize: 13 }}><span className="muted">Due</span>
            <input className="field" type="date" value={due} onChange={(e) => setDue(e.target.value)} aria-label="Actions due" style={{ width: "auto" }} />
            <span className="muted">(a week from today if left empty)</span></label>
          <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
            <button type="button" className="button button--primary" disabled={!note.trim() || !!busy}
              onClick={() => run("save", async () => {
                const out = await siteVisit.save({ note, actions: actions.split("\n").map((a) => a.trim()).filter(Boolean), due: due || null });
                refreshResource("tasks");
                window.alert(out.text);
              })}>Save to Siris and add the tasks</button>
            <button type="button" className="button button--small" disabled={!!busy} onClick={() => run("draft", () => siteVisit.finish())}>Draft again</button>
          </div>
        </Glass>
      )}
    </>
  );
}

function Start({ suggest, onStarted }: { suggest: { project: string; where: string } | null; onStarted: () => void }) {
  const list = useResource("projects", () => projects.list(), { staleMs: 300_000 });
  const [project, setProject] = useState(suggest?.project ?? "");
  const [where, setWhere] = useState(suggest?.where ?? "");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const go = async (p: string, w: string) => {
    setBusy(true); setMsg(null);
    try { await siteVisit.start({ project: p, where: w, ...(await here()) }); onStarted(); }
    catch (e) { setMsg(e instanceof Error ? e.message : "Couldn't start it."); } finally { setBusy(false); }
  };
  return (
    <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Start a site visit">
      <header className="widget__head"><HardHat aria-hidden="true" /><span>Start a site visit</span></header>
      {suggest && (
        <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
          <span>On now: <strong>{suggest.project}</strong>{suggest.where ? ` at ${suggest.where}` : ""}</span>
          <button type="button" className="button button--primary button--small" disabled={busy} onClick={() => go(suggest.project, suggest.where)}>Start it</button>
        </div>
      )}
      <input className="field" list="site-projects" value={project} onChange={(e) => setProject(e.target.value)} placeholder="Project" aria-label="Project" />
      <datalist id="site-projects">{(list.data?.projects ?? []).map((p) => <option key={p.title} value={p.title} />)}</datalist>
      <input className="field" value={where} onChange={(e) => setWhere(e.target.value)} placeholder="Where (optional)" aria-label="Where" />
      <button type="button" className="button button--primary" disabled={!project.trim() || busy} onClick={() => go(project.trim(), where.trim())}>Start</button>
      {msg && <p className="tone-warning" role="status" style={{ margin: 0, fontSize: 13 }}>{msg}</p>}
      <p className="muted" style={{ margin: 0, fontSize: 12 }}>It keeps where you are, your notes, photos and voice memos under the project. On leaving it drafts the note for Siris and turns the actions into tasks.</p>
    </Glass>
  );
}

export function SiteVisitScreen() {
  useEffect(() => { document.title = "Site visit · SirisOS"; }, []);
  const state = useResource("site-visit", () => siteVisit.get(), { staleMs: 10_000 });
  const reload = () => refreshResource("site-visit");
  const s = state.data;
  return (
    <>
      <header className="page-head"><div><p className="page-head__eyebrow">Work</p><h1 className="page-head__title">Site visit</h1></div></header>
      <div className="stack" style={{ marginTop: 16 }}>
        <NotLoaded res={state} what="your site visits" />
        {!s ? !state.error && <div className="skeleton" style={{ height: 160 }} /> : s.active ? <Active v={s.active} onChange={reload} /> : <Start suggest={s.suggest} onStarted={reload} />}
        {s && s.recent.length > 0 && (
          <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Recent site visits">
            <header className="widget__head"><HardHat aria-hidden="true" /><span>Recent visits</span></header>
            <List className="everyday-list">
              {s.recent.map((v) => (
                <li key={v.id} className="everyday-row"><span className="everyday-row__main">
                  <Link to={`/projects/${encodeURIComponent(v.project)}`}>{v.project}</Link>
                  <span className="item__subtitle" style={{ display: "block" }}>{new Date(v.started).toLocaleDateString(undefined, { day: "numeric", month: "short" })}
                    {` · ${v.photos.length} photo${v.photos.length === 1 ? "" : "s"} · ${(v.actions ?? []).length} action${(v.actions ?? []).length === 1 ? "" : "s"}`}{v.filed ? " · in Siris" : ""}</span>
                </span></li>
              ))}
            </List>
          </Glass>
        )}
      </div>
    </>
  );
}

/** Home: the visit on now, or one the calendar says is about to be. */
export function SiteVisitHomeCard() {
  const state = useResource("site-visit", () => siteVisit.get(), { staleMs: 60_000 });
  const s = state.data;
  if (!s || (!s.active && !s.suggest)) return null;
  return (
    <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Site visit">
      <header className="widget__head"><HardHat aria-hidden="true" /><span>Site visit</span></header>
      {s.active ? <p style={{ margin: 0 }}><strong>{s.active.project}</strong> since {clock(s.active.started)}: {s.active.notes.length} note{s.active.notes.length === 1 ? "" : "s"}, {s.active.photos.length} photo{s.active.photos.length === 1 ? "" : "s"}.</p>
        : <p style={{ margin: 0 }}>On now: <strong>{s.suggest!.project}</strong>{s.suggest!.where ? ` at ${s.suggest!.where}` : ""}.</p>}
      <Link to="/site-visit" className="button button--primary button--small" style={{ alignSelf: "flex-start" }}>{s.active ? "Open it" : "Start the visit"}</Link>
    </Glass>
  );
}
