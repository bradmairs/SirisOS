import { SirisBrain } from "../../components/SirisBrain";
import { List } from "../../components/List";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Download, FileText, Loader2, NotebookPen, Plus, RotateCcw, Save, Trash2, Upload } from "lucide-react";
import { useResource } from "../../api/resource";
import { projects } from "../../api/engineering";
import { minutesApi, type MeetingMinutes, type MinutesAction, type MinutesBody, type MinutesMeta } from "../../api/minutes";
import { Glass } from "../../components/Glass";
import { PageHead } from "../../components/PageHead";

/** 12.17: a Teams transcript into standard minutes and actions (a Word document), and the technical learning filed in Siris. */

const today = () => new Date().toLocaleDateString("en-CA");
const longDate = (iso: string) => (iso ? new Date(`${iso}T12:00:00`).toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short", year: "numeric" }) : "");
const lines = (text: string) => text.split("\n").map((l) => l.replace(/^[-•*]\s*/, "").trim()).filter(Boolean);

export function MinutesList() {
  const res = useResource("minutes:list", () => minutesApi.list(), { staleMs: 15_000 });
  const list = Array.isArray(res.data) ? res.data : [];
  return (
    <>
      <PageHead eyebrow="Engineering" title="Meeting minutes" back="/engineering" />
      <div className="stack" style={{ marginTop: 16 }}>
        <NewMinutes />
        {list.length > 0 && (
          <Glass as="section" className="widget" aria-label="Past minutes">
            <header className="widget__head"><FileText aria-hidden="true" /><span>Past minutes</span></header>
            <List className="items">
              {list.map((m) => (
                <li key={m.id}>
                  <Link to={m.id} className="item item--button" style={{ textDecoration: "none", color: "inherit" }}>
                    <span className="item__text">
                      <span className="item__title">{m.meta.title}</span>
                      <span className="item__subtitle">{[longDate(m.meta.date), m.meta.project,
                        m.status === "done" ? `${m.actions} action${m.actions === 1 ? "" : "s"}` : m.status === "failed" ? "didn't finish" : "being written…",
                        m.learned ? `${m.learned} learned` : null].filter(Boolean).join(" · ")}</span>
                    </span>
                  </Link>
                </li>
              ))}
            </List>
          </Glass>
        )}
      </div>
    </>
  );
}

function NewMinutes() {
  const nav = useNavigate();
  const projectRes = useResource("engineering:projects", () => projects.list(), { staleMs: 5 * 60_000 });
  const [meta, setMeta] = useState({ title: "", project: "", date: today(), time: "", location: "Microsoft Teams", chair: "", minute_taker: "", attendees: "", apologies: "" });
  const [text, setText] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const picker = useRef<HTMLInputElement>(null);
  const set = (k: keyof typeof meta) => (e: React.ChangeEvent<HTMLInputElement>) => setMeta({ ...meta, [k]: e.target.value });
  async function go(e: React.FormEvent) {
    e.preventDefault();
    if (!file && text.trim().length < 80) { setError("Paste the transcript, or choose the file Teams gave you."); return; }
    setBusy(true); setError(null);
    const form = new FormData();
    for (const [k, v] of Object.entries(meta)) form.append(k, v);
    if (file) form.append("file", file); else form.append("transcript", text);
    try { const made = await minutesApi.create(form); nav(made.id); }
    catch (x) { setError(x instanceof Error ? x.message : "That didn't start."); }
    finally { setBusy(false); }
  }
  const names = (Array.isArray(projectRes.data) ? projectRes.data : []).filter((p) => p.status !== "archived").map((p) => p.name);
  return (
    <Glass as="form" className="widget minutes-new" aria-label="New minutes" onSubmit={go}>
      <header className="widget__head"><NotebookPen aria-hidden="true" /><span>New minutes from a transcript</span></header>
      <div className="minutes-fields">
        <label>Meeting<input className="field" value={meta.title} onChange={set("title")} placeholder="Stage 3 design review" required /></label>
        <label>Project<input className="field" value={meta.project} onChange={set("project")} list="minutes-projects" placeholder="Optional" /></label>
        <datalist id="minutes-projects">{names.map((n) => <option key={n} value={n} />)}</datalist>
        <label>Date<input className="field" type="date" value={meta.date} onChange={set("date")} /></label>
        <label>Time<input className="field" value={meta.time} onChange={set("time")} placeholder="10:00–11:00" /></label>
        <label>Location<input className="field" value={meta.location} onChange={set("location")} /></label>
        <label>Chair<input className="field" value={meta.chair} onChange={set("chair")} placeholder="Optional" /></label>
        <label>Minutes by<input className="field" value={meta.minute_taker} onChange={set("minute_taker")} placeholder="You" /></label>
        <label>Apologies<input className="field" value={meta.apologies} onChange={set("apologies")} placeholder="Names, comma separated" /></label>
        <label className="minutes-fields__wide">Attendees<input className="field" value={meta.attendees} onChange={set("attendees")} placeholder="Leave blank to use the people who spoke" /></label>
      </div>
      <div className="minutes-transcript">
        <input ref={picker} type="file" hidden accept=".vtt,.docx,.txt,text/vtt,text/plain,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
          aria-label="Transcript file" onChange={(e) => { const f = e.target.files?.[0] ?? null; e.target.value = ""; setFile(f); }} />
        {file ? (
          <div className="row" style={{ gap: 8 }}>
            <FileText size={16} aria-hidden="true" /> <span>{file.name}</span>
            <button type="button" className="show-more" onClick={() => setFile(null)}>Paste instead</button>
          </div>
        ) : (
          <>
            <textarea className="field" rows={8} value={text} onChange={(e) => setText(e.target.value)} aria-label="Transcript"
              placeholder="Paste the transcript here (in Teams: the meeting's Recap → Transcript → copy), or choose the file it gives you." />
            <button type="button" className="button button--small" style={{ justifySelf: "start" }} onClick={() => picker.current?.click()}>
              <Upload size={14} aria-hidden="true" /> Choose a transcript file (.vtt, .docx or .txt)
            </button>
          </>
        )}
      </div>
      {error && <p role="alert" style={{ margin: 0 }}>{error}</p>}
      <div className="row" style={{ gap: 10, alignItems: "center", flexWrap: "wrap" }}>
        <button type="submit" className="button button--primary" disabled={busy}>{busy ? "Starting…" : "Write the minutes"}</button>
        <span className="muted" style={{ fontSize: 13 }}>Your own AI model writes them on the server; then SirisAI files what was learned in Siris.</span>
      </div>
    </Glass>
  );
}

export function MinutesScreen() {
  const { id = "" } = useParams();
  const nav = useNavigate();
  const [doc, setDoc] = useState<MeetingMinutes | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [draft, setDraft] = useState<MinutesBody | null>(null);
  const [meta, setMeta] = useState<MinutesMeta | null>(null);
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [link, setLink] = useState<{ url: string; filename: string } | null>(null);

  // checked every few seconds while the minutes are being written or SirisAI is learning (and again after Try again)
  const working = !doc || doc.status === "queued" || doc.status === "writing" || doc.learning?.status === "learning";
  useEffect(() => {
    let live = true, timer = 0;
    const tick = async () => {
      try {
        const d = await minutesApi.get(id);
        if (!live) return;
        setDoc(d);
        setMeta((m) => m ?? d.meta);
        if (d.minutes) setDraft((x) => x ?? d.minutes);
        const busy = d.status === "queued" || d.status === "writing" || d.learning?.status === "learning";
        if (busy) timer = window.setTimeout(tick, 3000);
      } catch (e) { if (live) setError(e instanceof Error ? e.message : "Couldn't load them."); }
    };
    void tick();
    return () => { live = false; window.clearTimeout(timer); };
  }, [id, working]);  // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {  // a download link that works from the home-screen app too (no sign-in header needed)
    if (doc?.status === "done" && !dirty) void minutesApi.link(id).then(setLink).catch(() => setLink(null));
  }, [id, doc?.status, doc?.updated, dirty]);

  async function save() {
    if (!draft || !meta) return;
    setSaving(true);
    const clean = { ...draft, items: draft.items.filter((x) => x.heading.trim()).map((x) => ({ ...x, points: lines(x.points.join("\n")), decisions: lines(x.decisions.join("\n")) })),
      actions: draft.actions.filter((a) => a.action.trim()) };
    try { const d = await minutesApi.change(id, { meta, minutes: clean }); setDoc(d); setDraft(clean); setDirty(false); }
    catch (e) { setError(e instanceof Error ? e.message : "That didn't save."); }
    finally { setSaving(false); }
  }
  const edit = (m: MinutesBody) => { setDraft(m); setDirty(true); };
  const editMeta = (m: MinutesMeta) => { setMeta(m); setDirty(true); };

  if (error && !doc) return <><PageHead title="Meeting minutes" back="/engineering/minutes" /><div className="error-banner" role="alert">{error}</div></>;
  if (!doc || !meta) return <><PageHead title="Meeting minutes" back="/engineering/minutes" /><div className="skeleton" style={{ height: 160 }} /></>;
  const [done, total] = doc.progress ?? [0, 1];
  return (
    <>
      <PageHead eyebrow={[longDate(doc.meta.date), doc.meta.project].filter(Boolean).join(" · ") || "Meeting minutes"} title={doc.meta.title} back="/engineering/minutes" />
      <div className="stack" style={{ marginTop: 16 }}>
        {(doc.status === "queued" || doc.status === "writing") && (
          <Glass as="section" className="widget" aria-live="polite">
            <header className="widget__head"><Loader2 className="spin" aria-hidden="true" /><span>Writing the minutes</span></header>
            <p style={{ margin: 0 }}>{total > 1 ? `Reading the transcript: part ${Math.min(done + 1, total)} of ${total}${done >= total - 1 ? " (putting them together)" : ""}.` : "Reading the transcript."}</p>
            <div className="minutes-progress" aria-hidden="true"><span style={{ width: `${(done / Math.max(1, total)) * 100}%` }} /></div>
            <p className="muted" style={{ margin: 0, fontSize: 13 }}>About half a minute for each 3,000 words. You can leave this page; they'll be here when you come back.</p>
          </Glass>
        )}
        {doc.status === "failed" && (
          <Glass as="section" className="widget" role="alert">
            <header className="widget__head"><span>The minutes didn't finish</span></header>
            <p style={{ margin: 0 }}>{doc.error}</p>
            <button type="button" className="button button--small" style={{ alignSelf: "flex-start" }} onClick={async () => setDoc(await minutesApi.redo(id))}><RotateCcw size={14} aria-hidden="true" /> Try again</button>
          </Glass>
        )}
        {doc.status === "done" && draft && (
          <>
            <Glass as="section" className="widget minutes-bar">
              <div className="row" style={{ gap: 8, flexWrap: "wrap", alignItems: "center" }}>
                {link && !dirty
                  ? <a className="button button--primary" href={link.url} download={link.filename}><Download size={15} aria-hidden="true" /> Download Word document</a>
                  : <button type="button" className="button button--primary" disabled={saving} onClick={() => void save()}><Save size={15} aria-hidden="true" /> {saving ? "Saving…" : "Save changes"}</button>}
                <span className="muted" style={{ fontSize: 13 }}>{dirty ? "Save your changes, then download." : "Edit anything below first if it needs it."}</span>
                <span className="spacer" />
                <button type="button" className="show-more" onClick={async () => { if (window.confirm("Write the minutes again from the transcript? Your edits are replaced.")) { const d = await minutesApi.redo(id); setDraft(null); setDoc(d); } }}><RotateCcw size={13} aria-hidden="true" /> Write again</button>
                <button type="button" className="show-more" onClick={async () => { if (window.confirm("Delete these minutes and their transcript?")) { await minutesApi.remove(id); nav("/engineering/minutes"); } }}><Trash2 size={13} aria-hidden="true" /> Delete</button>
              </div>
            </Glass>
            <Details meta={meta} onChange={editMeta} />
            <Glass as="section" className="widget" aria-label="Summary">
              <header className="widget__head"><span>1 Summary</span></header>
              <textarea className="field" rows={3} value={draft.summary} onChange={(e) => edit({ ...draft, summary: e.target.value })} aria-label="Summary" />
            </Glass>
            <Glass as="section" className="widget" aria-label="Discussion">
              <header className="widget__head"><span>2 Discussion</span></header>
              {draft.items.map((it, i) => (
                <div key={i} className="minutes-item">
                  <div className="row" style={{ gap: 8, alignItems: "center" }}>
                    <b style={{ whiteSpace: "nowrap", flex: "none" }}>2.{i + 1}</b>
                    <input className="field" value={it.heading} aria-label={`Item ${i + 1} heading`} onChange={(e) => edit({ ...draft, items: draft.items.map((x, j) => (j === i ? { ...x, heading: e.target.value } : x)) })} />
                    <button type="button" className="icon-link" aria-label={`Remove item ${i + 1}`} onClick={() => edit({ ...draft, items: draft.items.filter((_, j) => j !== i) })}><Trash2 size={15} /></button>
                  </div>
                  <textarea className="field" rows={Math.min(10, it.points.length + 1)} value={it.points.join("\n")} aria-label={`Item ${i + 1} points, one a line`}
                    onChange={(e) => edit({ ...draft, items: draft.items.map((x, j) => (j === i ? { ...x, points: e.target.value.split("\n") } : x)) })} />
                  <label className="muted" style={{ fontSize: 12 }}>Decisions (one a line)
                    <textarea className="field" rows={Math.max(1, it.decisions.length)} value={it.decisions.join("\n")}
                      onChange={(e) => edit({ ...draft, items: draft.items.map((x, j) => (j === i ? { ...x, decisions: e.target.value.split("\n") } : x)) })} /></label>
                </div>
              ))}
              <button type="button" className="show-more" style={{ alignSelf: "flex-start" }} onClick={() => edit({ ...draft, items: [...draft.items, { heading: "", points: [], decisions: [] }] })}><Plus size={13} aria-hidden="true" /> Add an item</button>
            </Glass>
            <Actions actions={draft.actions} people={[...new Set([...meta.attendees, ...doc.speakers])]} onChange={(actions) => edit({ ...draft, actions })} />
            <Glass as="section" className="widget" aria-label="Next meeting">
              <header className="widget__head"><span>4 Next meeting</span></header>
              <input className="field" value={draft.next_meeting} onChange={(e) => edit({ ...draft, next_meeting: e.target.value })} placeholder="To be confirmed" aria-label="Next meeting" />
            </Glass>
            {dirty && <button type="button" className="button button--primary" style={{ alignSelf: "flex-start" }} disabled={saving} onClick={() => void save()}><Save size={15} aria-hidden="true" /> {saving ? "Saving…" : "Save changes"}</button>}
            <LearnedCard doc={doc} onAgain={async () => setDoc(await minutesApi.learn(id))} />
          </>
        )}
        {error && doc && <div className="error-banner" role="alert">{error}</div>}
      </div>
    </>
  );
}

/** The meeting's details: they head the Word document. */
function Details({ meta, onChange }: { meta: MinutesMeta; onChange: (m: MinutesMeta) => void }) {
  const text = (k: "title" | "project" | "date" | "time" | "location" | "chair" | "minute_taker", label: string, type = "text") => (
    <label>{label}<input className="field" type={type} value={meta[k]} onChange={(e) => onChange({ ...meta, [k]: e.target.value })} /></label>
  );
  return (
    <Glass as="section" className="widget" aria-label="Details">
      <header className="widget__head"><span>Details</span></header>
      <div className="minutes-fields">
        {text("title", "Meeting")}{text("project", "Project")}{text("date", "Date", "date")}{text("time", "Time")}
        {text("location", "Location")}{text("chair", "Chair")}{text("minute_taker", "Minutes by")}
        <label>Apologies<input className="field" value={meta.apologies.join(", ")} onChange={(e) => onChange({ ...meta, apologies: e.target.value.split(",").map((s) => s.trim()).filter(Boolean) })} /></label>
        <label className="minutes-fields__wide">Attendees<input className="field" value={meta.attendees.join(", ")} onChange={(e) => onChange({ ...meta, attendees: e.target.value.split(",").map((s) => s.trim()).filter(Boolean) })} /></label>
      </div>
    </Glass>
  );
}

function Actions({ actions, people, onChange }: { actions: MinutesAction[]; people: string[]; onChange: (a: MinutesAction[]) => void }) {
  const set = (i: number, k: keyof MinutesAction, v: string) => onChange(actions.map((a, j) => (j === i ? { ...a, [k]: v } : a)));
  return (
    <Glass as="section" className="widget" aria-label="Actions">
      <header className="widget__head"><span>3 Actions</span><span className="widget__source">{actions.length}</span></header>
      <datalist id="minutes-people">{people.map((p) => <option key={p} value={p} />)}<option value="TBC" /></datalist>
      <div className="minutes-actions">
        <div className="minutes-actions__head" aria-hidden="true"><span>No.</span><span>Action</span><span>Responsible</span><span>Due</span><span>Status</span><span /></div>
        {actions.map((a, i) => (
          <div key={i} className="minutes-actions__row">
            <span className="muted">{i + 1}</span>
            <textarea className="field" rows={2} value={a.action} aria-label={`Action ${i + 1}`} onChange={(e) => set(i, "action", e.target.value)} />
            <input className="field" value={a.owner} list="minutes-people" aria-label={`Action ${i + 1} responsible`} onChange={(e) => set(i, "owner", e.target.value)} />
            <input className="field" value={a.due} aria-label={`Action ${i + 1} due`} placeholder="—" onChange={(e) => set(i, "due", e.target.value)} />
            <select className="field" value={a.status} aria-label={`Action ${i + 1} status`} onChange={(e) => set(i, "status", e.target.value)}>
              {["Open", "In progress", "Closed"].map((s) => <option key={s}>{s}</option>)}
            </select>
            <button type="button" className="icon-link" aria-label={`Remove action ${i + 1}`} onClick={() => onChange(actions.filter((_, j) => j !== i))}><Trash2 size={15} /></button>
          </div>
        ))}
      </div>
      <button type="button" className="show-more" style={{ alignSelf: "flex-start" }} onClick={() => onChange([...actions, { action: "", owner: "TBC", due: "", status: "Open" }])}><Plus size={13} aria-hidden="true" /> Add an action</button>
    </Glass>
  );
}

/** What SirisAI learned from the meeting, and where in Siris it went. */
function LearnedCard({ doc, onAgain }: { doc: MeetingMinutes; onAgain: () => void }) {
  const l = doc.learning;
  return (
    <Glass as="section" className="widget" aria-label="Learned for Siris">
      <header className="widget__head"><SirisBrain aria-hidden="true" /><span>Technical learning, in Siris</span></header>
      {!l && <p className="muted" style={{ margin: 0 }}>Not sent to SirisAI yet.</p>}
      {l?.status === "learning" && <p style={{ margin: 0 }}><Loader2 size={14} className="spin" aria-hidden="true" /> SirisAI is reading the meeting for anything worth keeping…</p>}
      {l?.status === "failed" && <p role="alert" style={{ margin: 0 }}>{l.error}</p>}
      {l?.status === "done" && l.filed.length === 0 && <p className="muted" style={{ margin: 0 }}>Nothing technical worth keeping in this one.</p>}
      {l && l.filed.length > 0 && (
        <List className="items">
          {l.filed.map((f, i) => (
            <li key={i}>
              <Link to={`/brain?q=${encodeURIComponent(f.note)}`} className="item item--button" style={{ textDecoration: "none", color: "inherit" }}>
                <span className="item__text">
                  <span className="item__title">{f.topic}</span>
                  <span className="item__subtitle">{f.action === "updated" ? "Added to" : "New note:"} {f.note} · {f.learning}</span>
                </span>
              </Link>
            </li>
          ))}
        </List>
      )}
      {l?.status !== "learning" && <button type="button" className="show-more" style={{ alignSelf: "flex-start" }} onClick={onAgain}>{l ? "Ask SirisAI again" : "Send to SirisAI"}</button>}
    </Glass>
  );
}
