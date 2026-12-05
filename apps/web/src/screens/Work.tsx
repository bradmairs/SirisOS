import { useEffect, useRef, useState, type FormEvent } from "react";
import { SeenMark, today as seenToday } from "../components/Smart";
import { usePageContext } from "../api/pageContext";
import { Link, useSearchParams } from "react-router-dom";
import { ArrowDown, ArrowUp, Award, BriefcaseBusiness, Settings2, X, GraduationCap, Sunset, Calculator, Check, Clock, ExternalLink, ListTodo, NotebookPen, Pause, Play, RotateCcw, Search, Timer, Pencil } from "lucide-react";
import { brain } from "../api/hub";
import { links, type LinkStatus } from "../api/links";
import { useResource } from "../api/resource";
import { tasks, type TaskItem } from "../api/tasks";
import type { BrainHit } from "../api/types";
import { dayFraction, span, work, type TimesheetWeek, type Chartership, type CpdCategory, type WorkDay, type WorkSettings, type DayHours } from "../api/work";
import { Glass } from "../components/Glass";
import { PageHead } from "../components/PageHead";

type Group = "overdue" | "today" | "week";
const GROUPS: [Group, string][] = [["overdue", "Overdue"], ["today", "Today"], ["week", "This week"]];

export function useWork() {
  return useResource<WorkDay>("work", () => work.get(), { staleMs: 60_000, refreshMs: 5 * 60_000, persist: true });
}

function lead(w: WorkDay): string {
  if (w.hours.on && w.hours.minutes_left != null) return `Home time in ${span(w.hours.minutes_left)} (${w.hours.end})`;
  return w.hours.workday ? `Work hours ${w.hours.start} to ${w.hours.end}` : "Not a work day";
}

/** "1h 15m", "45m": short enough for a tile. */
const short = (minutes: number) => {
  const m = Math.max(0, Math.round(minutes));
  return m >= 60 ? `${Math.floor(m / 60)}h${m % 60 ? ` ${m % 60}m` : ""}` : `${m}m`;
};

const clock = (hhmm: string) => {
  const [h, m] = hhmm.split(":").map(Number);
  return `${h % 12 || 12}${m ? `:${String(m).padStart(2, "0")}` : ""} ${h < 12 ? "am" : "pm"}`;
};

/** Work (7.2; made visual in 7.4): the working day at the engineering job, open from 8:00 to 4:30. */
/** What's on the Work page, in a few lines for "Ask about this page" (7.5). */
export function workSummary(w: WorkDay): string {
  const lines = [`Working hours ${w.hours.start} to ${w.hours.end}${w.hours.minutes_left != null ? `, ${span(w.hours.minutes_left)} to home time` : ""}.`];
  const g = w.tasks.groups;
  const list = (name: string, items?: TaskItem[]) => items?.length ? lines.push(`${name}: ${items.slice(0, 8).map((t) => t.title).join("; ")}.`) : 0;
  list("Overdue work tasks", g.overdue); list("Work tasks due today", g.today); list("Work tasks this week", g.week);
  if (w.todos?.length) lines.push(`To-dos in work notes: ${w.todos.slice(0, 8).map((t) => `${t.task} (${t.note})`).join("; ")}.`);
  if (w.week) lines.push(`Done today: ${w.week.done_today}; focused ${w.week.focus_today} min.`);
  if (w.cpd) lines.push(`CPD: ${Math.round(w.cpd.total)} of ${w.cpd.required} h in three years` + ((w.cpd.minimums ?? []).filter((m) => m.short).map((m) => `, ${m.label} ${m.short} h short`).join("")) + ".");
  if (w.chartership) lines.push(`Chartered application ${w.chartership.now.percent}% ready, ${w.chartership.now.solid} of ${w.chartership.now.elements} elements solid${w.chartership.next ? `; next: ${w.chartership.next}` : ""}.`);
  if (w.engineering.current) lines.push(`Engineering project: ${w.engineering.current.name}.`);
  return lines.join("\n");
}

export function WorkScreen() {
  const res = useWork();
  useEffect(() => { document.title = "Work · SirisOS"; }, []);
  const w = res.data;
  const reload = () => res.reload?.(true);
  usePageContext("Work", w ? workSummary(w) : null);
  const [params] = useSearchParams();
  const asked = params.get("wrapup") === "1";
  const wrap = w?.wrapup;
  const showWrap = !!wrap && (asked || wrap.due || (!!wrap.saved && w!.hours.workday && !w!.hours.on));
  return (
    <>
      <PageHead eyebrow={w ? lead(w) : "Work"} title="Work" />
      {!w && res.error && <div className="error-banner" role="alert">{res.error}</div>}
      {!w && !res.error && <div className="skeleton" style={{ height: 220, marginTop: 16 }} aria-busy="true" />}
      {w && (
        <div className="work-grid">
          {showWrap && <WrapUpCard w={w} onSaved={reload} />}
          <DayCard w={w} onChange={reload} />
          <FocusCard settings={w.settings} onLogged={reload} />
          <WorkTasksCard w={w} onChange={reload} />
          <TimesheetCard />
          <WeekCard w={w} />
          <AppsCard w={w} onChange={reload} />
          <CpdCard w={w} onChange={reload} />
          {w.chartership && <ChartershipCard c={w.chartership} />}
          <TodosCard w={w} onChange={reload} />
          <WorkNotesCard w={w} />
        </div>
      )}
    </>
  );
}

const DAY_LETTERS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

function addDays(iso: string, n: number): string {
  const d = new Date(`${iso}T12:00:00`);
  d.setDate(d.getDate() + n);
  return d.toISOString().slice(0, 10);
}

/** 9.8: rough timesheet notes: what you worked on and for how long, a day at a time, to fill the real one in from. */
export function TimesheetCard() {
  const [on, setOn] = useState<string | null>(null);  // a day in the week shown; null, this week
  const res = useResource<TimesheetWeek>(`work:timesheet:${on ?? "now"}`, () => work.timesheet(on ?? undefined), { staleMs: 30_000 });
  const t = Array.isArray(res.data?.days) ? res.data : undefined;  // anything else (an old server) shows nothing rather than breaking Work
  const [day, setDay] = useState<string | null>(null);
  const [what, setWhat] = useState("");
  const [hours, setHours] = useState("");
  const [code, setCode] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const today = t?.today ?? new Date().toISOString().slice(0, 10);
  const picked = day && t?.days.some((d) => d.date === day) ? day : (t?.days.find((d) => d.date === today)?.date ?? t?.days[0]?.date ?? today);
  const shown = t?.days.find((d) => d.date === picked);
  const add = async (e: FormEvent) => {
    e.preventDefault();
    if (!what.trim()) return;
    setMsg(null);
    try {
      const h = hours.trim() ? Number(hours) : null;
      res.mutate?.(await work.addTime({ what: what.trim(), hours: h, date: picked, code: code.trim() || undefined }));
      setWhat(""); setHours("");
    } catch (err) { setMsg(err instanceof Error ? err.message : "Couldn't save that."); }
  };
  const copy = async () => {
    try { await navigator.clipboard.writeText(t?.text ?? ""); setMsg("Copied the week."); } catch { setMsg("Couldn't copy: select the text below instead."); }
  };
  return (
    <Glass as="section" className="widget work-timesheet" style={{ minHeight: 0 }} aria-label="Timesheet notes">
      <header className="widget__head"><Clock aria-hidden="true" /><span>Timesheet notes</span>
        {t && <span className="widget__source">{t.hours ? `${t.hours} h this week` : "Nothing yet"}</span>}</header>
      {!t ? (res.error ? <p className="muted" style={{ margin: 0, fontSize: 13 }}>Timesheet notes aren't available just now.</p> : <div className="skeleton" style={{ height: 80 }} />) : (
        <>
          <div className="row" style={{ gap: 6, alignItems: "center" }}>
            <button type="button" className="chip chip--button" aria-label="The week before" onClick={() => { setOn(addDays(t.week_of, -7)); setDay(null); }}>‹</button>
            <div className="row timesheet-days" role="tablist" aria-label="Day" style={{ gap: 4, flex: 1, flexWrap: "wrap" }}>
              {t.days.map((d, i) => (
                <button key={d.date} type="button" role="tab" aria-selected={d.date === picked} className={`chip chip--button ${d.date === picked ? "chip--active" : ""}`}
                  onClick={() => setDay(d.date)} aria-label={`${DAY_LETTERS[i]} ${d.date}${d.hours ? `, ${d.hours} hours` : ""}`}>
                  {DAY_LETTERS[i]}{d.hours ? <span className="muted" style={{ marginLeft: 4 }}>{d.hours}</span> : null}
                </button>
              ))}
            </div>
            <button type="button" className="chip chip--button" aria-label="The week after" disabled={t.week_of >= addDays(today, -((new Date(`${today}T12:00:00`).getDay() + 6) % 7))}
              onClick={() => { setOn(addDays(t.week_of, 7)); setDay(null); }}>›</button>
          </div>
          {shown && shown.entries.length > 0 ? (
            <ul className="items" aria-label="That day">
              {shown.entries.map((e) => (
                <li key={e.id} className="item">
                  <span className="item__text"><span className="item__title career-wrap">{e.what}</span>{e.code && <span className="item__subtitle">{e.code}</span>}</span>
                  <span className="timesheet-hours">{e.hours} h</span>
                  <button type="button" className="icon-link" aria-label={`Remove ${e.what}`} onClick={async () => { await work.removeTime(e.id); res.reload?.(true); }}><X size={14} aria-hidden="true" /></button>
                </li>
              ))}
            </ul>
          ) : <p className="muted" style={{ margin: 0, fontSize: 13 }}>Nothing noted for this day.</p>}
          <form className="stack" style={{ gap: 6 }} onSubmit={add} aria-label="Add a timesheet note">
            <input className="field" placeholder="What, and how long (e.g. Pump station review 1.5h)" aria-label="What you worked on" value={what} maxLength={200} onChange={(e) => setWhat(e.target.value)} />
            <span className="row" style={{ gap: 6, flexWrap: "wrap" }}>
              <input className="field" style={{ width: 90 }} type="number" min={0.25} max={24} step={0.25} placeholder="Hours" aria-label="Hours" value={hours} onChange={(e) => setHours(e.target.value)} />
              <input className="field" style={{ flex: 1, minWidth: 120 }} placeholder="Job or project code (optional)" aria-label="Job code" list="timesheet-codes" value={code} maxLength={40} onChange={(e) => setCode(e.target.value)} />
              <datalist id="timesheet-codes">{(t.recent_codes ?? []).map((c) => <option key={c} value={c} />)}</datalist>
              <button type="submit" className="button">Add</button>
            </span>
          </form>
          {t.by_code.length > 0 && <p className="muted" style={{ margin: 0, fontSize: 13 }}>This week: {t.by_code.map((c) => `${c.code} ${c.hours} h`).join(" · ")}</p>}
          {t.hours > 0 && <button type="button" className="button button--small" style={{ alignSelf: "flex-start" }} onClick={copy}>Copy the week</button>}
          {msg && <p className="muted" role="status" style={{ margin: 0, fontSize: 13 }}>{msg}</p>}
        </>
      )}
    </Glass>
  );
}

/** A ring that fills from 0 to `value` (0-1), with whatever sits in its middle. */
function Ring({ value, size = 132, stroke = 12, label, children, tone = "accent" }: {
  value: number; size?: number; stroke?: number; label: string; children?: React.ReactNode; tone?: "accent" | "good" | "warning";
}) {
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const v = Math.min(1, Math.max(0, value));
  return (
    <div className="work-ring" style={{ width: size, height: size }} role="img" aria-label={label}>
      <svg viewBox={`0 0 ${size} ${size}`} width={size} height={size} aria-hidden="true">
        <circle cx={size / 2} cy={size / 2} r={r} className="work-ring__track" strokeWidth={stroke} />
        {v > 0 && <circle cx={size / 2} cy={size / 2} r={r} className={`work-ring__fill work-ring__fill--${tone}`} strokeWidth={stroke}
          strokeDasharray={`${c * v} ${c}`} transform={`rotate(-90 ${size / 2} ${size / 2})`} />}
      </svg>
      <div className="work-ring__middle">{children}</div>
    </div>
  );
}

/** 1. The working day as a ring: how far through 8:00 to 4:30 it is, home time, and what's done. */
function DayCard({ w, onChange }: { w: WorkDay; onChange: () => void }) {
  const [now, setNow] = useState(() => new Date());
  const [params] = useSearchParams();
  const [editing, setEditing] = useState(() => params.get("hours") === "edit");  // 11.10: each day's hours; 12.18: ?hours=edit from Times of day
  useEffect(() => { const t = window.setInterval(() => setNow(new Date()), 30_000); return () => window.clearInterval(t); }, []);
  const f = dayFraction(w.hours.start, w.hours.end, now);
  const left = Math.max(0, Math.round((1 - f) * ((+w.hours.end.slice(0, 2) * 60 + +w.hours.end.slice(3)) - (+w.hours.start.slice(0, 2) * 60 + +w.hours.start.slice(3)))));
  const wk = w.week;
  return (
    <Glass as="section" className="widget work-day" style={{ minHeight: 0 }} aria-label="The working day">
      <Ring value={f} size={148} stroke={14} label={`${Math.round(f * 100)}% of the working day done`}>
        {w.hours.workday && f < 1 ? (f > 0 ? <><strong className="work-ring__big">{span(left)}</strong><span className="muted">to home time</span></>
          : <><strong className="work-ring__big">{clock(w.hours.start)}</strong><span className="muted">start</span></>)
          : <><strong className="work-ring__big">{w.hours.workday ? "Done" : "Off"}</strong><span className="muted">{w.hours.workday ? "for today" : "not a work day"}</span></>}
      </Ring>
      <div className="work-day__side">
        <p className="work-day__hours"><Clock size={14} aria-hidden="true" /> {clock(w.hours.start)} to {clock(w.hours.end)}
          <button type="button" className="icon-link" style={{ marginLeft: 6 }} aria-label="Edit working hours" aria-expanded={editing} onClick={() => setEditing(!editing)}><Pencil size={12} aria-hidden="true" /></button></p>
        <div className="work-stats">
          <div><span className="work-stats__n">{wk?.done_today ?? 0}</span><span className="work-stats__l">done today</span></div>
          <div><span className="work-stats__n">{short(wk?.focus_today ?? 0)}</span><span className="work-stats__l">focused</span></div>
          <div><span className="work-stats__n">{(w.tasks.counts.today ?? 0) + (w.tasks.counts.overdue ?? 0)}</span><span className="work-stats__l">still due</span></div>
        </div>
      </div>
      {editing && <HoursEditor w={w} onClose={() => setEditing(false)} onSaved={() => { setEditing(false); onChange(); }} />}
    </Glass>
  );
}

const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

/** Each day's working hours (11.10): the ring, home time and the countdown follow them; a day that's off says so. */
function HoursEditor({ w, onClose, onSaved }: { w: WorkDay; onClose: () => void; onSaved: () => void }) {
  const own = w.settings?.hours_by_day;
  const [days, setDays] = useState<DayHours[]>(() => own && own.length === 7 ? own
    : WEEKDAYS.map((_, i) => (i < 5 ? { start: w.hours.start, end: w.hours.end } : null)));
  const [msg, setMsg] = useState<string | null>(null);
  const set = (i: number, d: DayHours) => setDays(days.map((x, j) => (j === i ? d : x)));
  const bad = days.some((d) => d && d.end <= d.start);
  const save = async (value: DayHours[] | null) => {
    setMsg(null);
    try { await work.settings({ hours_by_day: value }); onSaved(); } catch (e) { setMsg(e instanceof Error ? e.message : "Couldn't save them."); }
  };
  return (
    <div className="work-hours" role="group" aria-label="Working hours by day">
      {WEEKDAYS.map((name, i) => {
        const d = days[i];
        return (
          <div key={name} className="work-hours__row">
            <label className="row work-hours__day" style={{ gap: 6 }}>
              <input type="checkbox" checked={!!d} aria-label={`Work on ${name}`} onChange={(e) => set(i, e.target.checked ? (days.find(Boolean) ?? { start: "09:00", end: "17:00" }) : null)} />
              {name.slice(0, 3)}</label>
            {d ? (
              <>
                <input className="field" type="time" aria-label={`${name} start`} value={d.start} onChange={(e) => set(i, { ...d, start: e.target.value })} />
                <span className="muted">to</span>
                <input className="field" type="time" aria-label={`${name} finish`} value={d.end} onChange={(e) => set(i, { ...d, end: e.target.value })} />
              </>
            ) : <span className="muted" style={{ gridColumn: "2 / 5" }}>Off</span>}
          </div>
        );
      })}
      {bad && <p className="tone-warning" role="status" style={{ margin: 0, fontSize: 13 }}>A day's finish has to be after its start.</p>}
      {msg && <p className="tone-warning" role="status" style={{ margin: 0, fontSize: 13 }}>{msg}</p>}
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <button type="button" className="button button--primary button--small" disabled={bad} onClick={() => save(days)}>Save hours</button>
        <button type="button" className="button button--small" onClick={onClose}>Cancel</button>
        {own && <button type="button" className="chip chip--button" onClick={() => save(null)}>Use Times of day instead</button>}
      </div>
    </div>
  );
}

/** 2. Work tasks: three tiles (overdue, today, this week) that pick the list, and a box to add one. */
function WorkTasksCard({ w, onChange }: { w: WorkDay; onChange: () => void }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [gone, setGone] = useState<Set<string>>(new Set());
  const counts = Object.fromEntries(GROUPS.map(([g]) => [g, (w.tasks.groups[g] ?? []).filter((t) => !gone.has(t.id)).length])) as Record<Group, number>;
  const [pick, setPick] = useState<Group>(() => (counts.overdue ? "overdue" : counts.today ? "today" : "week"));
  const done = async (t: TaskItem) => {
    setBusy(t.id);
    try { await tasks.done(t); setGone((g) => new Set(g).add(t.id)); onChange(); } finally { setBusy(null); }
  };
  const add = async () => {
    if (!text.trim()) return;
    await tasks.add({ text: text.trim(), area: "work" });
    setText("");
    onChange();
  };
  const items = (w.tasks.groups[pick] ?? []).filter((t) => !gone.has(t.id));
  return (
    <Glass as="section" className="widget work-tasks" style={{ minHeight: 0 }} aria-label="Work tasks">
      <header className="widget__head"><ListTodo aria-hidden="true" /><span>Work tasks</span><Link to="/tasks" className="widget__source">All tasks</Link></header>
      <div className="work-tiles" role="tablist" aria-label="Which tasks">
        {GROUPS.map(([g, label]) => (
          <button key={g} type="button" role="tab" aria-selected={pick === g} onClick={() => setPick(g)}
            className={`work-tile${pick === g ? " work-tile--on" : ""}${g === "overdue" && counts[g] ? " work-tile--late" : ""}`}>
            <span className="work-tile__n">{counts[g]}</span><span className="work-tile__l">{label}</span>
          </button>
        ))}
      </div>
      {items.length ? (
        <ul className="items">
          {items.map((t) => (
            <li key={t.id} className="item">
              <button type="button" className="icon-link" aria-label={`Done: ${t.title}`} disabled={busy === t.id} onClick={() => done(t)}><Check size={16} aria-hidden="true" /></button>
              <span className="item__text"><span className="item__title">{t.title}</span>
                {(t.time || t.detail) && <span className="item__subtitle">{[t.time, t.detail].filter(Boolean).join(" · ")}</span>}</span>
            </li>
          ))}
        </ul>
      ) : <p className="muted" style={{ margin: 0 }}>{pick === "overdue" ? "Nothing overdue." : pick === "today" ? "Nothing due today." : "Nothing else this week."}</p>}
      <form className="row" style={{ gap: 8 }} onSubmit={(e) => { e.preventDefault(); void add(); }}>
        <input className="field" style={{ flex: 1, minWidth: 0 }} placeholder="Add a work task (e.g. send RFI tomorrow)" aria-label="New work task" value={text} onChange={(e) => setText(e.target.value)} />
        <button type="submit" className="button" disabled={!text.trim()}>Add</button>
      </form>
    </Glass>
  );
}

/** 2b. This week: work done each day as bars, Monday to Friday (weekends when there was any). */
function WeekCard({ w }: { w: WorkDay }) {
  const days = (w.week?.days ?? []).filter((d, i) => i < 5 || d.done > 0 || d.focus_min > 0);
  if (!days.length) return null;
  const top = Math.max(1, ...days.map((d) => d.done));
  const today = w.date;
  const total = days.reduce((n, d) => n + d.done, 0);
  const focus = days.reduce((n, d) => n + d.focus_min, 0);
  return (
    <Glass as="section" className="widget work-week" style={{ minHeight: 0 }} aria-label="This week">
      <header className="widget__head"><Check aria-hidden="true" /><span>This week</span><span className="widget__source">{total} done{focus ? ` · ${span(focus)} focused` : ""}</span></header>
      <div className="work-bars" role="list" aria-label="Work done each day">
        {days.map((d) => (
          <div key={d.date} className={`work-bars__day${d.date === today ? " work-bars__day--today" : ""}`} role="listitem" tabIndex={0}
            title={`${d.weekday}: ${d.done} done${d.focus_min ? `, ${span(d.focus_min)} focused` : ""}`} aria-label={`${d.weekday}: ${d.done} done${d.focus_min ? `, ${span(d.focus_min)} focused` : ""}`}>
            <span className="work-bars__n">{d.done || ""}</span>
            <span className="work-bars__track"><span className="work-bars__bar" style={{ height: `${(d.done / top) * 100}%` }} /></span>
            <span className="work-bars__d">{d.weekday}</span>
          </div>
        ))}
      </div>
    </Glass>
  );
}

const FOCUS_KEY = "sirisos.work.focus";
type FocusState = { mode: "focus" | "break"; ends: number | null; left: number; sessions: number; day: string;
  /** 9.9: what the block is for; when it ends it goes on the timesheet notes. */
  label?: string; code?: string };
const todayKey = () => new Date().toISOString().slice(0, 10);
type Lengths = { focus: number; break: number };

function loadFocus(len: Lengths): FocusState {
  try {
    const s = JSON.parse(window.localStorage.getItem(FOCUS_KEY) ?? "null") as FocusState | null;
    if (s && s.day === todayKey()) return s;
  } catch { /* fresh */ }
  return { mode: "focus", ends: null, left: len.focus, sessions: 0, day: todayKey() };
}

/** 3. A focus timer as a ring: 25/5 unless you change it (8.21). A finished focus block adds its minutes to today's focus time. Survives leaving the page. */
function FocusCard({ settings, onLogged }: { settings?: WorkSettings; onLogged: () => void }) {
  const len: Lengths = { focus: (settings?.focus_min ?? 25) * 60, break: (settings?.break_min ?? 5) * 60 };
  const [s, setS] = useState<FocusState>(() => loadFocus(len));
  const [, tick] = useState(0);
  const [editing, setEditing] = useState(false);
  const [form, setForm] = useState({ focus: String(len.focus / 60), break: String(len.break / 60) });
  const [problem, setProblem] = useState<string | null>(null);
  const logged = useRef(false);
  const save = (next: FocusState) => { setS(next); try { window.localStorage.setItem(FOCUS_KEY, JSON.stringify(next)); } catch { /* fine */ } };
  const left = s.ends ? Math.max(0, Math.round((s.ends - Date.now()) / 1000)) : Math.min(s.left, len[s.mode]);
  useEffect(() => {
    if (!s.ends) return;
    const t = window.setInterval(() => tick((n) => n + 1), 500);
    return () => window.clearInterval(t);
  }, [s.ends]);
  useEffect(() => {
    if (!s.ends || left > 0 || logged.current) return;
    logged.current = true;
    if (s.mode === "focus") {
      work.focus(Math.round(len.focus / 60), s.label?.trim() || undefined, s.code?.trim() || undefined).then(onLogged).catch(() => {});
      try { navigator.vibrate?.(200); } catch { /* fine */ }
      save({ ...s, mode: "break", ends: null, left: len.break, sessions: s.sessions + 1 });
    } else {
      save({ ...s, mode: "focus", ends: null, left: len.focus });
    }
  }, [left, s.ends]);  // eslint-disable-line react-hooks/exhaustive-deps
  const start = () => { logged.current = false; save({ ...s, ends: Date.now() + left * 1000 }); };
  const pause = () => save({ ...s, ends: null, left });
  const reset = () => save({ ...s, ends: null, left: len[s.mode] });
  async function saveLengths(e: FormEvent) {
    e.preventDefault();
    const focus = Number(form.focus), rest = Number(form.break);
    if (!(focus >= 5 && focus <= 180) || !(rest >= 1 && rest <= 60)) { setProblem("Focus 5 to 180 minutes, break 1 to 60."); return; }
    try {
      await work.settings({ focus_min: Math.round(focus), break_min: Math.round(rest) });
      setProblem(null);
      setEditing(false);
      if (!s.ends) save({ ...s, left: (s.mode === "focus" ? Math.round(focus) : Math.round(rest)) * 60 });
      onLogged();
    } catch (err) { setProblem(err instanceof Error ? err.message : String(err)); }
  }
  const mm = `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}`;
  return (
    <Glass as="section" className="widget work-focus" style={{ minHeight: 0 }} aria-label="Focus timer">
      <header className="widget__head"><Timer aria-hidden="true" /><span>{s.mode === "focus" ? "Focus" : "Break"}</span>
        <span className="widget__source">{s.sessions} done today</span>
        <button type="button" className="icon-link" aria-label="Change the focus and break times" aria-expanded={editing} onClick={() => setEditing(!editing)}><Settings2 size={14} aria-hidden="true" /></button>
      </header>
      {editing && (
        <form className="row" style={{ gap: 8, flexWrap: "wrap", alignItems: "center" }} onSubmit={saveLengths} aria-label="Focus and break times">
          <label className="row" style={{ gap: 6, alignItems: "center" }}>Focus
            <input className="field" type="number" min={5} max={180} style={{ width: 72 }} aria-label="Focus minutes" value={form.focus} onChange={(e) => setForm({ ...form, focus: e.target.value })} /> min</label>
          <label className="row" style={{ gap: 6, alignItems: "center" }}>Break
            <input className="field" type="number" min={1} max={60} style={{ width: 64 }} aria-label="Break minutes" value={form.break} onChange={(e) => setForm({ ...form, break: e.target.value })} /> min</label>
          <button type="submit" className="button button--small button--primary">Save</button>
          {problem && <span className="tone-critical" role="alert" style={{ fontSize: 13 }}>{problem}</span>}
        </form>
      )}
      {s.mode === "focus" && (
        <span className="row" style={{ gap: 6, flexWrap: "wrap" }}>
          <input className="field" style={{ flex: 1, minWidth: 140 }} placeholder="What's this block for? (goes on your timesheet)" aria-label="What this focus block is for"
            value={s.label ?? ""} maxLength={200} onChange={(e) => save({ ...s, label: e.target.value })} />
          <input className="field" style={{ width: 110 }} placeholder="Code" aria-label="Job code for this block" list="timesheet-codes"
            value={s.code ?? ""} maxLength={40} onChange={(e) => save({ ...s, code: e.target.value })} />
        </span>
      )}
      <div className="work-focus__body">
        <Ring value={1 - left / len[s.mode]} size={120} stroke={10} tone={s.mode === "focus" ? "accent" : "good"} label={`${s.mode}: ${mm} left`}>
          <strong className="work-ring__big" role="timer">{mm}</strong><span className="muted">{s.mode === "focus" ? "focus" : "break"}</span>
        </Ring>
        <div className="work-focus__controls">
          {s.ends ? <button type="button" className="button" onClick={pause}><Pause size={14} aria-hidden="true" /> Pause</button>
            : <button type="button" className="button button--primary" onClick={start}><Play size={14} aria-hidden="true" /> {left === len[s.mode] ? "Start" : "Resume"}</button>}
          <button type="button" className="chip chip--button" onClick={reset} aria-label="Reset the timer"><RotateCcw size={12} aria-hidden="true" /> Reset</button>
          <span className="work-focus__dots" aria-label={`${s.sessions} focus blocks today`}>
            {Array.from({ length: Math.max(4, s.sessions) }, (_, i) => <span key={i} className={i < s.sessions ? "on" : ""} />)}
          </span>
        </div>
      </div>
    </Glass>
  );
}

/** 5. Tiles for the work apps: the ones you pick (8.21), or automatically the links in a group named Work (or named GVW, CMP,
 * Timesheet, SirisPM, Archive…), with whether each answers. */
function AppsCard({ w, onChange }: { w: WorkDay; onChange: () => void }) {
  const apps = w.apps ?? [];
  const set = w.settings;
  const status = useResource<Record<string, LinkStatus>>("links:status", () => links.status(), { staleMs: 60_000, enabled: apps.length > 0 });
  const [editing, setEditing] = useState(false);
  return (
    <Glass as="section" className="widget work-apps" style={{ minHeight: 0 }} aria-label="Work apps">
      <header className="widget__head"><BriefcaseBusiness aria-hidden="true" /><span>Apps and tools</span>
        <button type="button" className="button button--small" style={{ marginLeft: "auto" }} aria-expanded={editing} onClick={() => setEditing(!editing)}>{editing ? "Done" : "Edit"}</button>
      </header>
      {editing ? <AppsEditor w={w} onSaved={() => { setEditing(false); onChange(); }} /> : (
        <>
          <div className="work-app-grid">
            {apps.map((a) => {
              const st = status.data?.[a.id];
              return (
                <a key={a.id} className="work-app" href={a.url} target="_blank" rel="noreferrer" title={a.note || a.url}>
                  {a.icon ? <img src={a.icon} alt="" className="work-app__icon" /> : <span className="work-app__icon work-app__letter" aria-hidden="true">{a.name.slice(0, 1)}</span>}
                  <span className="work-app__name">{a.name}</span>
                  {st && <span className={`work-app__state ${st.up ? "dot-good" : "dot-critical"}`} aria-label={st.up ? "Up" : "Not answering"} />}
                  <ExternalLink size={11} className="work-app__out" aria-hidden="true" />
                </a>
              );
            })}
            {set?.calculators !== false && <Link to="/engineering" className="work-app"><span className="work-app__icon work-app__glyph" aria-hidden="true"><Calculator size={20} /></span><span className="work-app__name">Calculators</span></Link>}
            {set?.career !== false && <Link to="/career" className="work-app"><span className="work-app__icon work-app__glyph" aria-hidden="true"><Award size={20} /></span><span className="work-app__name">Career</span></Link>}
          </div>
          {!apps.length && <p className="muted" style={{ margin: 0, fontSize: 13 }}>{set?.apps ? "No apps picked: tap Edit to choose some." : "Tap Edit to pick apps from your Links, or put them in a Links group called Work (or name them GVW, CMP, Timesheet…)."}</p>}
        </>
      )}
      {w.engineering.current && <p className="muted" style={{ margin: 0, fontSize: 13 }}>Engineering project: <strong>{w.engineering.current.name}</strong></p>}
    </Glass>
  );
}

/** Pick the tiles from your Links, in order; add or take away Calculators and Career; or go back to automatic. */
function AppsEditor({ w, onSaved }: { w: WorkDay; onSaved: () => void }) {
  const all = useResource("links:doc", () => links.get(), { staleMs: 60_000 });
  const [picked, setPicked] = useState<string[]>(() => (w.apps ?? []).map((a) => a.id));
  const [extras, setExtras] = useState({ calculators: w.settings?.calculators !== false, career: w.settings?.career !== false });
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const byId = new Map((all.data?.groups ?? []).flatMap((g) => g.links.map((l) => [l.id, l] as const)));
  const toggle = (id: string) => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]));
  const move = (i: number, by: number) => setPicked((p) => { const n = [...p]; const j = i + by; if (j < 0 || j >= n.length) return p; [n[i], n[j]] = [n[j], n[i]]; return n; });
  async function save(apps: string[] | null) {
    setBusy(true);
    try { await work.settings({ apps, ...extras }); onSaved(); }
    catch (err) { setProblem(err instanceof Error ? err.message : String(err)); }
    finally { setBusy(false); }
  }
  return (
    <div className="stack" style={{ gap: 10 }}>
      {picked.length > 0 && (
        <ol className="items" aria-label="Shown, in order">
          {picked.map((id, i) => (
            <li key={id} className="item">
              <span className="item__text"><span className="item__title">{byId.get(id)?.name ?? id}</span></span>
              <button type="button" className="icon-link" aria-label={`Move ${byId.get(id)?.name ?? id} up`} disabled={i === 0} onClick={() => move(i, -1)}><ArrowUp size={14} aria-hidden="true" /></button>
              <button type="button" className="icon-link" aria-label={`Move ${byId.get(id)?.name ?? id} down`} disabled={i === picked.length - 1} onClick={() => move(i, 1)}><ArrowDown size={14} aria-hidden="true" /></button>
              <button type="button" className="icon-link" aria-label={`Take ${byId.get(id)?.name ?? id} off`} onClick={() => toggle(id)}><X size={14} aria-hidden="true" /></button>
            </li>
          ))}
        </ol>
      )}
      {!all.data && <div className="skeleton" style={{ height: 80 }} aria-busy="true" />}
      {(all.data?.groups ?? []).map((g) => (
        <fieldset key={g.id} className="work-apps__group">
          <legend className="muted">{g.name}</legend>
          {g.links.map((l) => (
            <label key={l.id} className="row" style={{ gap: 8, alignItems: "center" }}>
              <input type="checkbox" checked={picked.includes(l.id)} onChange={() => toggle(l.id)} /> {l.name}
            </label>
          ))}
        </fieldset>
      ))}
      <div className="row" style={{ gap: 12, flexWrap: "wrap" }}>
        <label className="row" style={{ gap: 6, alignItems: "center" }}><input type="checkbox" checked={extras.calculators} onChange={(e) => setExtras({ ...extras, calculators: e.target.checked })} /> Calculators</label>
        <label className="row" style={{ gap: 6, alignItems: "center" }}><input type="checkbox" checked={extras.career} onChange={(e) => setExtras({ ...extras, career: e.target.checked })} /> Career</label>
      </div>
      {problem && <p className="tone-critical" role="alert" style={{ margin: 0 }}>{problem}</p>}
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <button type="button" className="button button--small button--primary" disabled={busy} onClick={() => save(picked)}>Save</button>
        <button type="button" className="chip chip--button" disabled={busy} onClick={() => save(null)}>Back to automatic</button>
      </div>
    </div>
  );
}

function TodosCard({ w, onChange }: { w: WorkDay; onChange: () => void }) {
  const [gone, setGone] = useState<Set<string>>(new Set());
  const items = (w.todos ?? []).filter((t) => !gone.has(`${t.note}|${t.task}`));
  if (!w.todos?.length) return null;
  const done = async (t: { note: string; task: string }) => {
    await brain.done(t.note, t.task);
    work.todoDone().catch(() => {});
    setGone((g) => new Set(g).add(`${t.note}|${t.task}`));
    onChange();
  };
  return (
    <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="To-dos in work notes">
      <header className="widget__head"><NotebookPen aria-hidden="true" /><span>To-dos in work notes</span></header>
      <ul className="items">
        {items.map((t) => (
          <li key={`${t.note}|${t.task}`} className="item">
            <button type="button" className="icon-link" aria-label={`Done: ${t.task}`} onClick={() => done(t)}><Check size={16} aria-hidden="true" /></button>
            <span className="item__text"><span className="item__title">{t.task}</span>
              <span className="item__subtitle"><Link to={`/brain?q=${encodeURIComponent(t.note)}`}>{t.note}</Link>{t.due ? ` · due ${t.due}` : ""}</span></span>
          </li>
        ))}
      </ul>
    </Glass>
  );
}

const CATS: { id: CpdCategory; label: string }[] = [{ id: "area", label: "Area of practice" }, { id: "risk", label: "Risk" }, { id: "business", label: "Business" }, { id: "other", label: "Other" }];

/** 4. CPD as rings: the 150 hours over three years, and Engineers Australia's three minimums, with what's short; and log an activity. */
function CpdCard({ w, onChange }: { w: WorkDay; onChange: () => void }) {
  const [c, setC] = useState(w.cpd);
  useEffect(() => setC(w.cpd), [w.cpd]);
  const [open, setOpen] = useState(false);
  const [title, setTitle] = useState("");
  const [hours, setHours] = useState("1");
  const [cat, setCat] = useState<CpdCategory>("area");
  const [msg, setMsg] = useState<string | null>(null);
  if (!c) return null;
  const log = async () => {
    const h = Number(hours);
    if (!title.trim() || !(h > 0)) return;
    const r = await work.logCpd({ title: title.trim(), hours: h, category: cat });
    if (r.cpd) setC(r.cpd);
    setMsg(`Logged ${h} h of ${CATS.find((x) => x.id === cat)!.label.toLowerCase()}. Add it in Engineers Australia too, so it counts there.`);
    setTitle(""); setHours("1"); setOpen(false);
    onChange();
  };
  return (
    <Glass as="section" className="widget work-cpd" style={{ minHeight: 0 }} aria-label="CPD">
      <header className="widget__head"><Award aria-hidden="true" /><span>CPD</span><Link to="/career" className="widget__source">Career</Link></header>
      <div className="work-cpd__rings">
        <Ring value={c.total / Math.max(1, c.required)} size={116} stroke={11} tone={c.short ? "accent" : "good"} label={`CPD: ${c.total} of ${c.required} hours in three years`}>
          <strong className="work-ring__big">{Math.round(c.total)}</strong><span className="muted">of {c.required} h</span>
        </Ring>
        <div className="work-cpd__mins">
          {(c.minimums ?? []).map((m) => (
            <div key={m.category} className="work-cpd__min">
              <Ring value={m.hours / Math.max(1, m.minimum)} size={58} stroke={6} tone={m.short ? "warning" : "good"} label={`${m.label}: ${m.hours} of ${m.minimum} hours`}>
                <span className="work-cpd__pct">{Math.round(m.hours)}</span>
              </Ring>
              <span className="work-cpd__label">{m.label.replace(" & management", "")}<span className="muted">{m.short ? `${m.short} h short` : `${m.minimum} h met`}</span></span>
            </div>
          ))}
        </div>
      </div>
      {msg && <p className="tone-good" role="status" style={{ margin: 0, fontSize: 13 }}>{msg}</p>}
      {open ? (
        <form className="stack" style={{ gap: 8 }} onSubmit={(e) => { e.preventDefault(); void log(); }}>
          <input className="field" placeholder="What (e.g. IPWEA webinar on stormwater)" aria-label="CPD activity" value={title} onChange={(e) => setTitle(e.target.value)} />
          <div className="row gym-chips" role="radiogroup" aria-label="Category">
            {CATS.map((x) => <button key={x.id} type="button" role="radio" aria-checked={cat === x.id} className={`chip chip--button ${cat === x.id ? "chip--active" : ""}`} onClick={() => setCat(x.id)}>{x.label}</button>)}
          </div>
          <div className="row" style={{ gap: 8 }}>
            <label className="row" style={{ gap: 6 }}>Hours <input className="field" style={{ width: 80 }} type="number" min={0.25} step={0.25} aria-label="Hours" value={hours} onChange={(e) => setHours(e.target.value)} /></label>
            <button type="submit" className="button button--primary" disabled={!title.trim() || !(Number(hours) > 0)}>Log it</button>
            <button type="button" className="button" onClick={() => setOpen(false)}>Cancel</button>
          </div>
        </form>
      ) : <button type="button" className="chip chip--button" style={{ alignSelf: "flex-start" }} onClick={() => { setMsg(null); setOpen(true); }}>Log CPD</button>}
    </Glass>
  );
}

const dayName = (iso: string) => new Date(`${iso}T12:00:00`).toLocaleDateString("en-AU", { weekday: "long" });
const shortDate = (iso: string) => new Date(`${iso}T12:00:00`).toLocaleDateString("en-AU", { day: "numeric", month: "short" });

/** 7.5: the end-of-work wrap-up. What got done (to Siris), open work tasks carried to the next workday, the first thing then, any CPD. */
function WrapUpCard({ w, onSaved }: { w: WorkDay; onSaved: () => void }) {
  const open = [...(w.tasks.groups.overdue ?? []), ...(w.tasks.groups.today ?? [])];
  const [done, setDone] = useState("");
  const [carry, setCarry] = useState<Set<string>>(() => new Set(open.map((t) => t.id)));
  const [first, setFirst] = useState("");
  const [cpdTitle, setCpdTitle] = useState("");
  const [cpdHours, setCpdHours] = useState("1");
  const [cpdCat, setCpdCat] = useState<CpdCategory>("area");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const saved = w.wrapup?.saved;
  const next = dayName(w.wrapup?.next_workday ?? w.date);
  if (saved) {
    return (
      <Glass as="section" className="widget work-wrap" style={{ minHeight: 0 }} aria-label="Work wrap-up">
        <header className="widget__head"><Sunset aria-hidden="true" /><span>Work wrapped up</span><span className="widget__source">{saved.at.slice(11, 16)}</span></header>
        <p style={{ margin: 0 }}>{saved.done || "Wrapped up."}</p>
        <p className="muted" style={{ margin: 0, fontSize: 13 }}>
          {[saved.carried ? `${saved.carried} task${saved.carried === 1 ? "" : "s"} moved to ${dayName(saved.next_workday)}` : "",
            saved.first ? `first thing: ${saved.first}` : "", saved.cpd ? "CPD logged" : "", saved.saved_as ? "sent to Siris" : ""].filter(Boolean).join(" · ")}
        </p>
      </Glass>
    );
  }
  const toggle = (id: string) => setCarry((c) => { const n = new Set(c); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const save = async () => {
    setBusy(true); setError(null);
    try {
      const h = Number(cpdHours);
      await work.wrapUp({ done, carry: [...carry], first, note: "", cpd: cpdTitle.trim() && h > 0 ? { title: cpdTitle.trim(), hours: h, category: cpdCat } : null });
      onSaved();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't save the wrap-up");
    } finally { setBusy(false); }
  };
  return (
    <Glass as="section" className="widget work-wrap" style={{ minHeight: 0 }} aria-label="Work wrap-up">
      <header className="widget__head"><Sunset aria-hidden="true" /><span>Wrap up work</span><SeenMark k={`work-wrapup:${seenToday()}`} /><span className="widget__source">two minutes</span></header>
      <form className="work-wrap__form" onSubmit={(e) => { e.preventDefault(); void save(); }}>
        <label className="work-wrap__step">
          <span className="work-wrap__n">1</span>
          <span className="work-wrap__body"><span className="work-wrap__q">What got done?</span>
            <textarea className="field" rows={2} placeholder="Finished the RFI response. Site visit at the pump station." value={done} onChange={(e) => setDone(e.target.value)} />
            <span className="muted work-wrap__hint">Goes to Siris, filed on the note it's about.</span></span>
        </label>
        <div className="work-wrap__step">
          <span className="work-wrap__n">2</span>
          <span className="work-wrap__body"><span className="work-wrap__q">Carry over to {next}</span>
            {open.length ? (
              <span className="work-wrap__carry">
                {open.map((t) => (
                  <label key={t.id} className="career-app__check"><input type="checkbox" checked={carry.has(t.id)} onChange={() => toggle(t.id)} /><span>{t.title}</span></label>
                ))}
              </span>
            ) : <span className="muted">Nothing left open today.</span>}</span>
        </div>
        <label className="work-wrap__step">
          <span className="work-wrap__n">3</span>
          <span className="work-wrap__body"><span className="work-wrap__q">First thing {next}</span>
            <input className="field" placeholder="Call the contractor about the valve pit" value={first} onChange={(e) => setFirst(e.target.value)} /></span>
        </label>
        <div className="work-wrap__step">
          <span className="work-wrap__n">4</span>
          <span className="work-wrap__body"><span className="work-wrap__q">Anything worth logging as CPD?</span>
            <input className="field" placeholder="Toolbox talk: confined spaces (optional)" aria-label="CPD activity" value={cpdTitle} onChange={(e) => setCpdTitle(e.target.value)} />
            {cpdTitle.trim() && (
              <span className="row" style={{ gap: 8, flexWrap: "wrap" }}>
                <span className="row gym-chips" role="radiogroup" aria-label="Category">
                  {CATS.map((x) => <button key={x.id} type="button" role="radio" aria-checked={cpdCat === x.id} className={`chip chip--button ${cpdCat === x.id ? "chip--active" : ""}`} onClick={() => setCpdCat(x.id)}>{x.label}</button>)}
                </span>
                <label className="row" style={{ gap: 6 }}>Hours <input className="field" style={{ width: 80 }} type="number" min={0.25} step={0.25} aria-label="CPD hours" value={cpdHours} onChange={(e) => setCpdHours(e.target.value)} /></label>
              </span>
            )}</span>
        </div>
        {error && <p className="tone-critical" role="alert" style={{ margin: 0 }}>{error}</p>}
        <button type="submit" className="button button--primary" disabled={busy} style={{ alignSelf: "flex-start" }}>{busy ? "Saving…" : "Done for the day"}</button>
      </form>
    </Glass>
  );
}

/** 7.5: the chartered application: how ready it is, how that's moved week by week, and the weakest elements. */
function ChartershipCard({ c }: { c: Chartership }) {
  const up = c.change.percent;
  const max = 100;
  return (
    <Glass as="section" className="widget work-chartership" style={{ minHeight: 0 }} aria-label="Chartership">
      <header className="widget__head"><GraduationCap aria-hidden="true" /><span>Chartership</span><Link to="/career?view=application" className="widget__source">Application</Link></header>
      <div className="work-chartership__top">
        <Ring value={c.now.percent / 100} size={96} stroke={9} tone={c.now.percent === 100 ? "good" : "accent"} label={`Application ${c.now.percent}% ready`}>
          <strong className="work-ring__big">{c.now.percent}%</strong><span className="muted">ready</span>
        </Ring>
        <div className="work-chartership__side">
          <span><strong>{c.now.solid}</strong> of {c.now.elements} elements solid</span>
          <span className={up > 0 ? "tone-good" : "muted"}>{up > 0 ? `+${up}%` : up < 0 ? `${up}%` : "No change"} since {shortDate(c.change.since)}</span>
        </div>
      </div>
      {c.trend.length > 1 && (
        <div className="work-spark" role="img" aria-label={`Readiness by week: ${c.trend.map((p) => `${shortDate(p.week)} ${p.percent}%`).join(", ")}`}>
          {c.trend.map((p) => (
            <span key={p.week} className="work-spark__bar" title={`Week of ${shortDate(p.week)}: ${p.percent}% ready, ${p.solid} solid`}
              style={{ height: `${Math.max(4, (p.percent / max) * 100)}%` }} />
          ))}
        </div>
      )}
      {c.weakest.length > 0 && (
        <ul className="work-chartership__weak">
          {c.weakest.map((e) => <li key={e.id}><span className={`chip ${e.strength === "none" ? "tone-critical" : "tone-warning"}`}>{e.strength}</span> E{e.id} {e.title}</li>)}
        </ul>
      )}
      {c.next && <p className="muted" style={{ margin: 0, fontSize: 13 }}>Next: {c.next}</p>}
    </Glass>
  );
}

const ago = (iso: string) => {
  const days = Math.round((Date.now() - new Date(`${iso}T12:00:00`).getTime()) / 86_400_000);
  return days <= 0 ? "today" : days === 1 ? "yesterday" : days < 7 ? `${days} days ago` : new Date(`${iso}T12:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" });
};

/** 6. Work notes: search them, see the ones changed lately as cards, or jot one down (tagged #work, filed under Work/ tonight). */
function WorkNotesCard({ w }: { w: WorkDay }) {
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<BrainHit[] | null>(null);
  const [note, setNote] = useState("");
  const [saved, setSaved] = useState<string | null>(null);
  useEffect(() => {
    const query = q.trim();
    if (!query) { setHits(null); return; }
    const t = window.setTimeout(() => {
      brain.search(query, 20).then((all) => setHits(all.filter((h) => (h.path ?? "").startsWith("Work/")).slice(0, 8))).catch(() => setHits([]));
    }, 300);
    return () => window.clearTimeout(t);
  }, [q]);
  const save = async () => {
    const r = await brain.capture({ text: note.trim(), tags: ["work"] });
    setSaved(`Saved to Siris as “${r.title}”.`);
    setNote("");
  };
  const folder = (p: string) => p.split("/").slice(1, -1).join(" › ") || "Work";
  return (
    <Glass as="section" className="widget work-notes" style={{ minHeight: 0 }} aria-label="Work notes">
      <header className="widget__head"><Search aria-hidden="true" /><span>Work notes</span></header>
      <label className="mini-search">
        <Search size={14} aria-hidden="true" />
        <input placeholder="Search work notes (GVW, processes, contacts…)" aria-label="Search work notes" value={q} onChange={(e) => setQ(e.target.value)} />
      </label>
      {hits ? (hits.length ? (
        <ul className="items">
          {hits.map((h) => (
            <li key={h.title} className="item"><span className="item__text"><Link className="item__title" to={`/brain?q=${encodeURIComponent(h.title)}`}>{h.title}</Link>
              {h.excerpts?.[0] && <span className="item__subtitle">{h.excerpts[0]}</span>}</span></li>
          ))}
        </ul>
      ) : <p className="muted" style={{ margin: 0 }}>No work notes match.</p>) : (w.notes?.length ? (
        <div className="work-note-cards" aria-label="Changed lately">
          {w.notes.map((n) => (
            <Link key={n.path} to={`/brain?q=${encodeURIComponent(n.title)}`} className="work-note-card">
              <span className="work-note-card__folder">{folder(n.path)}</span>
              <strong className="work-note-card__title">{n.title}</strong>
              {n.excerpt && <span className="work-note-card__text">{n.excerpt}</span>}
              {n.as_of && <span className="work-note-card__when">{ago(n.as_of)}</span>}
            </Link>
          ))}
        </div>
      ) : null)}
      <textarea className="field" rows={2} placeholder="Jot something down for work (filed under Work/ tonight)" aria-label="Work note" value={note} onChange={(e) => { setNote(e.target.value); setSaved(null); }} />
      <button type="button" className="button" style={{ alignSelf: "flex-start" }} disabled={!note.trim()} onClick={save}>Save to Siris</button>
      {saved && <p className="tone-good" role="status" style={{ margin: 0, fontSize: 13 }}>{saved}</p>}
    </Glass>
  );
}

/** On Home in work hours (7.2): what's due and the way into Work (no calendar or projects: 7.31). */
export function WorkHomeCard() {
  const res = useWork();
  const w = res.data;
  if (!w || !w.hours.on) return null;
  const due = (w.tasks.counts.overdue ?? 0) + (w.tasks.counts.today ?? 0);
  return (
    <Glass as="section" className="widget" style={{ minHeight: 0, marginTop: 14 }} aria-label="At work">
      <header className="widget__head"><BriefcaseBusiness aria-hidden="true" /><span>At work</span>
        {w.hours.minutes_left != null && <span className="widget__source">home in {span(w.hours.minutes_left)}</span>}</header>
      <p className="muted" style={{ margin: 0, fontSize: 13 }}>
        {due ? `${due} work task${due === 1 ? "" : "s"} due` : "No work tasks due today"}{w.todos?.length ? ` · ${w.todos.length} to-do${w.todos.length === 1 ? "" : "s"} in work notes` : ""}
      </p>
      <Link to="/work" className="button button--primary" style={{ alignSelf: "flex-start" }}>Open Work</Link>
    </Glass>
  );
}
