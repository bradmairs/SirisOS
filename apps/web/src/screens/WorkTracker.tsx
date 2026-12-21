import { List } from "../components/List";
import { useEffect, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { CalendarClock, Coffee, Gauge, Play, Plus, Settings2, Square, Tag, Timer, X } from "lucide-react";
import { refreshResource, useResource } from "../api/resource";
import { work, type Codeword, type TrackerState, type WorkDayView, type WorkSettings } from "../api/work";
import { Glass } from "../components/Glass";

/** 12.38: the Now tracker, Today as a timeline, and hours against the contract. One timer, kept on the server. */

const DAY_KEY = "work:day:now";
const TRACKER_KEY = "work:tracker";

const isTracker = (t: unknown): t is TrackerState => !!t && typeof t === "object" && "today_h" in t && Array.isArray((t as TrackerState).recent);
const isDay = (d: unknown): d is WorkDayView => !!d && typeof d === "object" && Array.isArray((d as WorkDayView).blocks) && Array.isArray((d as WorkDayView).gaps);

/** "1h 05m", "12m". */
export const elapsed = (minutes: number) => {
  const m = Math.max(0, Math.floor(minutes));
  return m >= 60 ? `${Math.floor(m / 60)}h ${String(m % 60).padStart(2, "0")}m` : `${m}m`;
};
const hrs = (h: number) => `${Math.round(h * 100) / 100} h`;
const signed = (h: number) => `${h > 0 ? "+" : h < 0 ? "−" : ""}${Math.abs(Math.round(h * 100) / 100)} h`;

/** A colour per project or code, the same every time. */
export function hue(key: string): number {
  let n = 0;
  for (const c of key.toLowerCase()) n = (n * 31 + c.charCodeAt(0)) % 360;
  return n;
}

/** In the iPhone app, its Lock Screen Live Activity follows the tracker (app 0.14). Elsewhere, nothing. */
function tellApp() {
  try {
    const post = (window as unknown as { webkit?: { messageHandlers?: { sirisos?: { postMessage: (m: unknown) => unknown } } } }).webkit?.messageHandlers?.sirisos?.postMessage;
    if (post) Promise.resolve(post.call((window as unknown as { webkit: { messageHandlers: { sirisos: unknown } } }).webkit.messageHandlers.sirisos, { type: "work" })).catch(() => {});
  } catch { /* not the app */ }
}

function useTracker() {
  return useResource<TrackerState>(TRACKER_KEY, () => work.tracker(), { staleMs: 15_000, refreshMs: 60_000 });
}

/** Item 1: type a codeword or code, press Start; Start again with something else switches. Pause for lunch, Stop at
 * the end. Focus is an option on what's running. */
export function NowCard({ settings, onChange }: { settings?: WorkSettings; onChange?: () => void }) {
  const res = useTracker();
  const t = isTracker(res.data) ? res.data : undefined;
  const [text, setText] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState(false);
  const [, tick] = useState(0);
  const [params] = useSearchParams();
  const r = t?.running ?? null;
  useEffect(() => {
    if (!r) return;
    const id = window.setInterval(() => tick((n) => n + 1), 1000);
    return () => window.clearInterval(id);
  }, [r]);
  const act = async (fn: () => Promise<TrackerState>, done?: (s: TrackerState) => string | null) => {
    setBusy(true); setMsg(null);
    try {
      const s = await fn();
      res.mutate?.(s);
      tellApp();
      setMsg(done?.(s) ?? null);
      refreshResource(DAY_KEY);
      onChange?.();
    } catch (err) { setMsg(err instanceof Error ? err.message : "That didn't work."); }
    finally { setBusy(false); }
  };
  const wrote = (s: TrackerState) => s.closed ? `${s.closed.what}: ${s.closed.start}–${s.closed.end} (${hrs(s.closed.hours)}) written down.` : null;
  const start = (what: string, code?: string) => act(() => work.start(what, code), wrote).then(() => setText(""));
  const submit = (e: FormEvent) => { e.preventDefault(); if (text.trim()) start(text.trim()); };
  const mins = r ? (Date.now() - new Date(r.started).getTime()) / 60000 : 0;
  const focusLeft = r?.focus ? Math.max(0, Math.round((new Date(r.focus.ends).getTime() - Date.now()) / 1000)) : 0;
  const askStill = !!r && !r.kept && params.get("still") === "1";
  const chips: { label: string; what: string; code?: string; title: string }[] = [
    ...(t?.codewords ?? []).map((c) => ({ label: c.word, what: c.word, title: [c.project, c.code].filter(Boolean).join(" · ") || c.word })),
    ...(t?.recent ?? []).filter((x) => !(t?.codewords ?? []).some((c) => c.project === x.what || c.word.toLowerCase() === x.what.toLowerCase()))
      .map((x) => ({ label: x.code ? `${x.what} · ${x.code}` : x.what, what: x.what, code: x.code || undefined, title: x.what })),
  ].filter((c) => !(r && c.what.toLowerCase() === r.what.toLowerCase())).slice(0, 10);
  return (
    <Glass as="section" className="widget work-now" style={{ minHeight: 0 }} aria-label="Now">
      <header className="widget__head"><Timer aria-hidden="true" /><span>Now</span>
        {t && <span className="widget__source">{hrs(Math.round((t.today_h + (r ? (mins - r.elapsed_min) / 60 : 0)) * 100) / 100)} today</span>}
        <button type="button" className="icon-link" aria-label="Tracker settings" aria-expanded={editing} onClick={() => setEditing(!editing)}><Settings2 size={14} aria-hidden="true" /></button>
      </header>
      {!t ? (res.error ? <p className="muted" style={{ margin: 0, fontSize: 13 }}>The tracker isn't available just now.</p> : <div className="skeleton" style={{ height: 80 }} />) : (
        <>
          {editing && <TrackerSettings settings={settings} codewords={t.codewords} onSaved={(cw) => { if (cw) res.mutate?.({ ...t, codewords: cw }); onChange?.(); }} />}
          {askStill && r && (
            <div className="work-now__ask" role="alert">
              <strong>Still on {r.what}?</strong>
              <span className="row" style={{ gap: 6 }}>
                <button type="button" className="button button--small button--primary" disabled={busy} onClick={() => act(() => work.keep(), () => "Keeping it going.")}>Yes, keep going</button>
                <button type="button" className="button button--small" disabled={busy} onClick={() => act(() => work.stop(), wrote)}>Stop it</button>
              </span>
            </div>
          )}
          {r ? (
            <div className="work-now__running" style={{ ["--hue" as string]: hue(r.project || r.code || r.what) }}>
              <span className="work-now__dot" aria-hidden="true" />
              <span className="work-now__what">
                <strong>{r.what}</strong>
                <span className="muted">{[r.code, r.project && r.project !== r.what ? r.project : ""].filter(Boolean).join(" · ") || `since ${r.start}`}</span>
              </span>
              <strong className="work-now__time" role="timer" aria-label={`${elapsed(mins)} on ${r.what}`}>{elapsed(mins)}</strong>
              <span className="row" style={{ gap: 6, flexWrap: "wrap" }}>
                <button type="button" className="button button--small" disabled={busy} onClick={() => act(() => work.pause(), wrote)}><Coffee size={14} aria-hidden="true" /> Pause</button>
                <button type="button" className="button button--small" disabled={busy} onClick={() => act(() => work.stop(), wrote)}><Square size={14} aria-hidden="true" /> Stop</button>
                {r.focus ? (
                  <button type="button" className="chip chip--button" disabled={busy} onClick={() => act(() => work.trackerFocus(null))}
                    aria-label={focusLeft > 0 ? `Focus: ${Math.ceil(focusLeft / 60)} minutes left. End focus` : "End focus"}>
                    {focusLeft > 0 ? `Focus ${Math.floor(focusLeft / 60)}:${String(focusLeft % 60).padStart(2, "0")}` : "Focus done"} <X size={12} aria-hidden="true" />
                  </button>
                ) : (
                  <button type="button" data-tool="focus-timer" className="chip chip--button" disabled={busy} onClick={() => act(() => work.trackerFocus(settings?.focus_min ?? 25))}>
                    Focus {settings?.focus_min ?? 25} min
                  </button>
                )}
              </span>
              {r.focus && focusLeft === 0 && <p className="muted" role="status" style={{ margin: 0, fontSize: 13 }}>Focus block done: take {r.focus.break_min} minutes.</p>}
            </div>
          ) : t.paused ? (
            <div className="work-now__running work-now__running--paused">
              <span className="work-now__what"><strong>Paused: {t.paused.what}</strong>
                <span className="muted">since {new Date(t.paused.since).toLocaleTimeString("en-AU", { hour: "numeric", minute: "2-digit" })}</span></span>
              <button type="button" className="button button--small button--primary" disabled={busy} onClick={() => act(() => work.resume())}><Play size={14} aria-hidden="true" /> Resume</button>
            </div>
          ) : <p className="muted" style={{ margin: 0, fontSize: 13 }}>Nothing running. Type a codeword or a job code and press Start.</p>}
          <form className="row" style={{ gap: 6 }} onSubmit={submit} aria-label="Start something">
            <input className="field" style={{ flex: 1, minWidth: 140 }} placeholder={r ? "Switch to… (codeword, code or task)" : "Codeword, code or task"}
              aria-label="What you're starting" list="tracker-words" value={text} maxLength={200} onChange={(e) => setText(e.target.value)} />
            <datalist id="tracker-words">{t.codewords.map((c) => <option key={c.word} value={c.word}>{c.project}</option>)}</datalist>
            <button type="submit" className="button button--primary" disabled={busy || !text.trim()}><Play size={14} aria-hidden="true" /> {r ? "Switch" : "Start"}</button>
          </form>
          {chips.length > 0 && (
            <div className="row" style={{ gap: 6, flexWrap: "wrap" }} aria-label="Start again">
              {chips.map((c) => (
                <button key={`${c.what}|${c.code ?? ""}`} type="button" className="chip chip--button work-now__chip" title={c.title} disabled={busy}
                  style={{ ["--hue" as string]: hue(c.title) }} onClick={() => start(c.what, c.code)}>{c.label}</button>
              ))}
            </div>
          )}
          {msg && <p className="muted" role="status" style={{ margin: 0, fontSize: 13 }}>{msg}</p>}
        </>
      )}
    </Glass>
  );
}

/** Focus and break lengths, rounding, lunch and the flexi start, and the codewords (item 2). */
function TrackerSettings({ settings, codewords, onSaved }: { settings?: WorkSettings; codewords: Codeword[]; onSaved: (cw?: Codeword[]) => void }) {
  const [form, setForm] = useState({
    focus: String(settings?.focus_min ?? 25), rest: String(settings?.break_min ?? 5), round: String(settings?.round_min ?? 0),
    lunch: String(settings?.lunch_min ?? 30), from: settings?.flexi_from ?? "", opening: String(settings?.flexi_opening ?? 0),
  });
  const [word, setWord] = useState({ word: "", code: "", project: "" });
  const [projects, setProjects] = useState<string[]>([]);
  const [list, setList] = useState<Codeword[]>(codewords);
  const [problem, setProblem] = useState<string | null>(null);
  useEffect(() => { work.codewords().then((c) => { setProjects(c.projects ?? []); if (Array.isArray(c.codewords)) setList(c.codewords); }).catch(() => {}); }, []);
  async function save(e: FormEvent) {
    e.preventDefault();
    const focus = Number(form.focus), rest = Number(form.rest);
    if (!(focus >= 5 && focus <= 180) || !(rest >= 1 && rest <= 60)) { setProblem("Focus 5 to 180 minutes, break 1 to 60."); return; }
    try {
      await work.settings({ focus_min: Math.round(focus), break_min: Math.round(rest), round_min: Number(form.round) as 0 | 6 | 15,
        lunch_min: Math.round(Number(form.lunch) || 0), flexi_from: form.from || null, flexi_opening: Number(form.opening) || 0 });
      setProblem("Saved.");
      onSaved();
    } catch (err) { setProblem(err instanceof Error ? err.message : String(err)); }
  }
  async function addWord(e: FormEvent) {
    e.preventDefault();
    if (!word.word.trim()) return;
    try {
      const out = await work.saveCodeword(word.word.trim(), word.code.trim(), word.project.trim());
      setList(out.codewords); onSaved(out.codewords); setWord({ word: "", code: "", project: "" });
    } catch (err) { setProblem(err instanceof Error ? err.message : String(err)); }
  }
  async function drop(w: string) {
    try { const out = await work.removeCodeword(w); setList(out.codewords); onSaved(out.codewords); } catch { /* shown on reload */ }
  }
  return (
    <div className="work-now__settings stack" style={{ gap: 10 }}>
      <form className="row" style={{ gap: 8, flexWrap: "wrap", alignItems: "center" }} onSubmit={save} aria-label="Tracker settings">
        <label className="row" style={{ gap: 6, alignItems: "center" }}>Focus
          <input className="field" type="number" min={5} max={180} style={{ width: 70 }} aria-label="Focus minutes" value={form.focus} onChange={(e) => setForm({ ...form, focus: e.target.value })} /> min</label>
        <label className="row" style={{ gap: 6, alignItems: "center" }}>Break
          <input className="field" type="number" min={1} max={60} style={{ width: 62 }} aria-label="Break minutes" value={form.rest} onChange={(e) => setForm({ ...form, rest: e.target.value })} /> min</label>
        <label className="row" style={{ gap: 6, alignItems: "center" }}>Round to
          <select className="field" aria-label="Round entries to" value={form.round} onChange={(e) => setForm({ ...form, round: e.target.value })}>
            <option value="0">the minute</option><option value="6">6 minutes</option><option value="15">15 minutes</option></select></label>
        <label className="row" style={{ gap: 6, alignItems: "center" }}>Lunch
          <input className="field" type="number" min={0} max={120} style={{ width: 62 }} aria-label="Lunch minutes" value={form.lunch} onChange={(e) => setForm({ ...form, lunch: e.target.value })} /> min</label>
        <label className="row" style={{ gap: 6, alignItems: "center" }}>Flexi from
          <input className="field" type="date" aria-label="Flexi balance from" value={form.from} onChange={(e) => setForm({ ...form, from: e.target.value })} /></label>
        <label className="row" style={{ gap: 6, alignItems: "center" }}>starting at
          <input className="field" type="number" step={0.25} style={{ width: 76 }} aria-label="Flexi opening balance" value={form.opening} onChange={(e) => setForm({ ...form, opening: e.target.value })} /> h</label>
        <button type="submit" className="button button--small button--primary">Save</button>
      </form>
      <div className="stack" style={{ gap: 6 }}>
        <strong style={{ fontSize: 13 }}><Tag size={12} aria-hidden="true" /> Codewords</strong>
        {list.length > 0 ? (
          <List className="items" aria-label="Codewords">
            {list.map((c) => (
              <li key={c.word} className="item">
                <span className="item__text"><span className="item__title">{c.word}</span><span className="item__subtitle">{[c.code, c.project].filter(Boolean).join(" · ")}</span></span>
                <button type="button" className="icon-link" aria-label={`Remove the codeword ${c.word}`} onClick={() => drop(c.word)}><X size={14} aria-hidden="true" /></button>
              </li>
            ))}
          </List>
        ) : <p className="muted" style={{ margin: 0, fontSize: 13 }}>A codeword is a short word for a job: "pump" for its code and project.</p>}
        <form className="row" style={{ gap: 6, flexWrap: "wrap" }} onSubmit={addWord} aria-label="Add a codeword">
          <input className="field" style={{ width: 100 }} placeholder="Word" aria-label="Codeword" value={word.word} maxLength={40} onChange={(e) => setWord({ ...word, word: e.target.value })} />
          <input className="field" style={{ width: 110 }} placeholder="Job code" aria-label="Codeword's job code" value={word.code} maxLength={40} onChange={(e) => setWord({ ...word, code: e.target.value })} />
          <input className="field" style={{ flex: 1, minWidth: 140 }} placeholder="Project (from Siris)" aria-label="Codeword's project" list="tracker-projects" value={word.project} maxLength={200} onChange={(e) => setWord({ ...word, project: e.target.value })} />
          <datalist id="tracker-projects">{projects.map((p) => <option key={p} value={p} />)}</datalist>
          <button type="submit" className="button button--small"><Plus size={14} aria-hidden="true" /> Add</button>
        </form>
      </div>
      {problem && <p className="muted" role="status" style={{ margin: 0, fontSize: 13 }}>{problem}</p>}
    </div>
  );
}

const toMin = (hhmm: string) => Number(hhmm.slice(0, 2)) * 60 + Number(hhmm.slice(3, 5));

/** Item 3: the day as a timeline: tracked blocks by project, the gaps, the calendar's meetings. Tap to fill or change. */
export function TodayTimelineCard() {
  const res = useResource<WorkDayView>(DAY_KEY, () => work.day(), { staleMs: 30_000, refreshMs: 2 * 60_000 });
  const d = isDay(res.data) ? res.data : undefined;
  const [open, setOpen] = useState<{ kind: "gap" | "block"; id?: string | null; start: string; end: string; what: string; code: string } | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const reload = () => { res.reload?.(true); refreshResource(TRACKER_KEY); };
  const logMeeting = async (m: WorkDayView["meetings"][number]) => {
    try { await work.addTime({ what: m.title, date: d!.date, start: m.start, end: m.end || undefined, hours: m.end ? undefined : 0.5 }); setMsg(`${m.title} logged.`); reload(); }
    catch (err) { setMsg(err instanceof Error ? err.message : "Couldn't log that."); }
  };
  const saveOpen = async (e: FormEvent) => {
    e.preventDefault();
    if (!open || !d) return;
    try {
      if (open.kind === "gap") await work.addTime({ what: open.what.trim() || "Work", code: open.code.trim() || undefined, date: d.date, start: open.start, end: open.end });
      else if (open.id) await work.changeTime(open.id, { what: open.what.trim() || undefined, code: open.code.trim(), start: open.start, end: open.end });
      setOpen(null); setMsg(null); reload();
    } catch (err) { setMsg(err instanceof Error ? err.message : "Couldn't save that."); }
  };
  const remove = async () => {
    if (!open?.id) return;
    try { await work.removeTime(open.id); setOpen(null); reload(); } catch (err) { setMsg(err instanceof Error ? err.message : "Couldn't remove that."); }
  };
  const span = d?.hours ? [toMin(d.hours.start), toMin(d.hours.end)] : null;
  const items = d ? [
    ...d.blocks.map((b) => ({ kind: "block" as const, start: b.start, end: b.end, b })),
    ...d.gaps.map((g) => ({ kind: "gap" as const, start: g.start, end: g.end })),
  ].sort((a, b) => a.start.localeCompare(b.start)) : [];
  return (
    <Glass as="section" className="widget work-today" style={{ minHeight: 0 }} aria-label="Today">
      <header className="widget__head"><CalendarClock aria-hidden="true" /><span>Today</span>
        {d?.hours && <span className="widget__source">{d.hours.start}–{d.hours.end}</span>}</header>
      {!d ? (res.error ? <p className="muted" style={{ margin: 0, fontSize: 13 }}>Today's timeline isn't available just now.</p> : <div className="skeleton" style={{ height: 80 }} />) : (
        <>
          {span && (
            <div className="work-today__bar" aria-hidden="true">
              {d.blocks.map((b, i) => {
                const left = ((toMin(b.start) - span[0]) / (span[1] - span[0])) * 100;
                const width = ((toMin(b.end) - toMin(b.start)) / (span[1] - span[0])) * 100;
                return <span key={i} className={b.running ? "running" : ""} style={{ left: `${Math.max(0, left)}%`, width: `${Math.max(0.6, width)}%`, ["--hue" as string]: hue(b.project || b.code || b.what) }} />;
              })}
              {d.meetings.map((m, i) => {
                const left = ((toMin(m.start) - span[0]) / (span[1] - span[0])) * 100;
                const width = m.end ? ((toMin(m.end) - toMin(m.start)) / (span[1] - span[0])) * 100 : 1;
                return <i key={`m${i}`} style={{ left: `${Math.max(0, left)}%`, width: `${Math.max(0.6, width)}%` }} />;
              })}
            </div>
          )}
          {items.length === 0 && d.meetings.length === 0 && d.untimed.length === 0 && <p className="muted" style={{ margin: 0, fontSize: 13 }}>Nothing tracked yet today.</p>}
          <List className="items work-today__list" aria-label="The day">
            {items.map((it, i) => it.kind === "block" ? (
              <li key={`b${i}`} className="item work-today__block" style={{ ["--hue" as string]: hue(it.b.project || it.b.code || it.b.what) }}>
                <button type="button" className="work-today__row" disabled={!it.b.id}
                  onClick={() => setOpen({ kind: "block", id: it.b.id, start: it.b.start, end: it.b.end, what: it.b.what, code: it.b.code })}
                  aria-label={`${it.b.start} to ${it.b.end}, ${it.b.what}${it.b.running ? ", running" : ""}${it.b.id ? ". Change it" : ""}`}>
                  <span className="work-today__time">{it.b.start}–{it.b.running ? "now" : it.b.end}</span>
                  <span className="item__text"><span className="item__title">{it.b.what}</span>{it.b.code && <span className="item__subtitle">{it.b.code}</span>}</span>
                  <span className="timesheet-hours">{hrs(it.b.hours)}</span>
                </button>
              </li>
            ) : (
              <li key={`g${i}`} className="item work-today__gap">
                <button type="button" className="work-today__row" onClick={() => setOpen({ kind: "gap", start: it.start, end: it.end, what: "", code: "" })}
                  aria-label={`${it.start} to ${it.end}, nothing logged. Fill it`}>
                  <span className="work-today__time">{it.start}–{it.end}</span>
                  <span className="item__text"><span className="item__title muted">Nothing logged</span></span>
                  <Plus size={14} aria-hidden="true" />
                </button>
              </li>
            ))}
          </List>
          {open && (
            <form className="stack work-today__edit" style={{ gap: 6 }} onSubmit={saveOpen} aria-label={open.kind === "gap" ? "Fill the gap" : "Change the block"}>
              <span className="row" style={{ gap: 6, flexWrap: "wrap" }}>
                <input className="field" type="time" aria-label="From" value={open.start} onChange={(e) => setOpen({ ...open, start: e.target.value })} />
                <input className="field" type="time" aria-label="To" value={open.end} onChange={(e) => setOpen({ ...open, end: e.target.value })} />
                <input className="field" style={{ flex: 1, minWidth: 120 }} placeholder="What was it?" aria-label="What it was" value={open.what} maxLength={200} onChange={(e) => setOpen({ ...open, what: e.target.value })} />
                <input className="field" style={{ width: 100 }} placeholder="Code" aria-label="Its job code" value={open.code} maxLength={40} onChange={(e) => setOpen({ ...open, code: e.target.value })} />
              </span>
              <span className="row" style={{ gap: 6 }}>
                <button type="submit" className="button button--small button--primary">Save</button>
                {open.kind === "block" && <button type="button" className="button button--small" onClick={remove}>Remove</button>}
                <button type="button" className="button button--small" onClick={() => setOpen(null)}>Cancel</button>
              </span>
            </form>
          )}
          {d.meetings.length > 0 && (
            <div className="stack" style={{ gap: 4 }} aria-label="Meetings">
              {d.meetings.map((m) => (
                <span key={`${m.start}${m.title}`} className="row work-today__meeting" style={{ gap: 8, alignItems: "center" }}>
                  <span className="work-today__time">{m.start}{m.end ? `–${m.end}` : ""}</span>
                  <span style={{ flex: 1 }}>{m.title}</span>
                  {m.logged ? <span className="muted" style={{ fontSize: 12 }}>Logged</span>
                    : <button type="button" className="chip chip--button" aria-label={`Log ${m.title}`} onClick={() => logMeeting(m)}>Log it</button>}
                </span>
              ))}
            </div>
          )}
          {d.untimed.length > 0 && <p className="muted" style={{ margin: 0, fontSize: 13 }}>Also noted: {d.untimed.map((u) => `${u.what} ${hrs(u.hours)}`).join(" · ")}</p>}
          {msg && <p className="muted" role="status" style={{ margin: 0, fontSize: 13 }}>{msg}</p>}
        </>
      )}
    </Glass>
  );
}

/** Item 5: hours today and this week against the contract, and the flexi balance. */
export function HoursCard() {
  const res = useResource<WorkDayView>(DAY_KEY, () => work.day(), { staleMs: 30_000, refreshMs: 2 * 60_000 });
  const d = isDay(res.data) ? res.data : undefined;
  const today = d?.hours_today;
  const wk = d?.week && Array.isArray(d.week.days) ? d.week : undefined;
  return (
    <Glass as="section" className="widget work-hours" style={{ minHeight: 0 }} aria-label="Hours against your contract">
      <header className="widget__head"><Gauge aria-hidden="true" /><span>Hours</span></header>
      {!d || !wk ? (res.error ? <p className="muted" style={{ margin: 0, fontSize: 13 }}>Hours aren't available just now.</p> : <div className="skeleton" style={{ height: 80 }} />) : (
        <>
          <div className="work-hours__nums">
            {today && <span><strong>{hrs(today.hours)}</strong><span className="muted"> of {hrs(today.expected)} today</span></span>}
            <span><strong>{hrs(wk.hours)}</strong><span className="muted"> of {hrs(wk.expected)} this week</span></span>
            {d.flexi && (
              <span title={`Since ${d.flexi.since}, starting at ${d.flexi.opening} h`}>
                <strong className={d.flexi.hours < 0 ? "tone-critical" : ""}>{signed(d.flexi.hours)}</strong>
                <span className="muted"> flexi to yesterday{today && today.hours > 0 ? `; ${signed(d.flexi.with_today)} with today` : ""}</span>
              </span>
            )}
          </div>
          <div className="work-hours__week" role="list" aria-label="This week's hours">
            {wk.days.map((x) => {
              const max = Math.max(1, ...wk.days.map((y) => Math.max(y.hours, y.expected)));
              return (
                <span key={x.date} role="listitem" aria-label={`${x.weekday}: ${x.hours} of ${x.expected} hours`} className="work-hours__day">
                  <span className="work-hours__col"><span className="work-hours__fill" style={{ height: `${(x.hours / max) * 100}%` }} />
                    {x.expected > 0 && <span className="work-hours__line" style={{ bottom: `${(x.expected / max) * 100}%` }} />}</span>
                  <span className="muted">{x.weekday.slice(0, 1)}</span>
                </span>
              );
            })}
          </div>
          {!d.flexi && <p className="muted" style={{ margin: 0, fontSize: 12 }}>The flexi balance starts the first day you use the tracker, or from a date in the tracker's settings.</p>}
        </>
      )}
    </Glass>
  );
}
