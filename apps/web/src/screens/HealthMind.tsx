import { List } from "../components/List";
import { useEffect, useRef, useState } from "react";
import { undoable } from "../components/Undo";
import { ArrowDown, ArrowUp, BookHeart, Brain, Check, ChevronDown, Flower2, LifeBuoy, Lightbulb, Lock, Pencil, Repeat, Shield, Smile, Trash2, Trophy, Wind } from "lucide-react";
import { lockNow, mind, useUnlocked, type Clarity, type HabitList, type JournalEntry, type Mind, type MindDay } from "../api/mind";
import { useResource } from "../api/resource";
import { Glass } from "../components/Glass";
import { Cards } from "../components/WidgetBoundary";

/** Health's Mental health tab (9.1): mood and mindful minutes from Apple Health, what goes with a better mood, calming
 * tools, a journal, and Clarity, a private streak that stays closed until you open it. */
export function MindView() {
  const res = useResource<Mind>("mind", () => mind.get(), { staleMs: 60_000, persist: true });
  const m = res.data;
  const reload = () => res.reload?.(true);
  return (
    <Cards>
      {!m && res.error && <div className="error-banner" role="alert">{res.error}</div>}
      {!m && !res.error && <div className="skeleton" style={{ height: 220 }} aria-busy="true" />}
      {m && <MoodCard m={m} />}
      {m && <MindfulCard m={m} />}
      {m && m.patterns.length > 0 && <PatternsCard m={m} />}
      <ToolsCard onDone={reload} />
      {m && <JournalCard m={m} onChange={reload} />}
      <ClarityCard locking={m?.locking ?? true} />
      <SupportCard />
    </Cards>
  );
}

const shortDay = (iso: string) => new Date(`${iso}T12:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" });
const signed = (v: number) => `${v > 0 ? "+" : ""}${v.toFixed(2)}`;

/** Each day's mood as a bar up (pleasant) or down (unpleasant) from neutral. */
function MoodChart({ days }: { days: MindDay[] }) {
  const W = 300, H = 90, mid = H / 2, bw = W / Math.max(days.length, 1);
  return (
    <svg className="mind-chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Mood over the last ${days.length} days`} preserveAspectRatio="none">
      <line x1={0} x2={W} y1={mid} y2={mid} className="mind-chart__axis" />
      {days.map((d, i) => d.valence == null ? null : (
        <rect key={d.date} x={i * bw + bw * 0.2} width={Math.max(1.5, bw * 0.45)} rx={1.5}
          y={d.valence >= 0 ? mid - Math.max(1.5, d.valence * (mid - 4)) : mid} height={Math.max(1.5, Math.abs(d.valence) * (mid - 4))}
          className={d.valence >= 0 ? "mind-chart__up" : "mind-chart__down"}>
          <title>{`${shortDay(d.date)}: ${d.word ?? ""} (${signed(d.valence)})`}</title>
        </rect>
      ))}
    </svg>
  );
}

function MinutesChart({ days }: { days: MindDay[] }) {
  const W = 300, H = 60, bw = W / Math.max(days.length, 1);
  const total = (d: MindDay) => (d.mindful_minutes ?? 0) + (d.here_minutes ?? 0);
  const top = Math.max(10, ...days.map(total));
  return (
    <svg className="mind-chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Mindful minutes over the last ${days.length} days`} preserveAspectRatio="none">
      <line x1={0} x2={W} y1={H - 0.5} y2={H - 0.5} className="mind-chart__axis" />
      {days.map((d, i) => total(d) > 0 && (
        <rect key={d.date} x={i * bw + bw * 0.2} width={Math.max(1.5, bw * 0.45)} rx={1.5} y={H - (total(d) / top) * (H - 4)} height={(total(d) / top) * (H - 4)} className="mind-chart__up">
          <title>{`${shortDay(d.date)}: ${Math.round(total(d))} min`}</title>
        </rect>
      ))}
    </svg>
  );
}

/** Mood comes from Apple Health (9.2: logged there, not here): State of Mind, from the Health app or the Watch's Mindfulness app. */
function MoodCard({ m }: { m: Mind }) {
  const t = m.today, w = m.week;
  const change = w.valence != null && w.before != null ? w.valence - w.before : null;
  const hasMood = m.days.some((d) => d.valence != null);
  return (
    <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Mood">
      <header className="widget__head"><Smile aria-hidden="true" /><span>Mood</span></header>
      <div className="metrics metrics--compact">
        <div><div className="metric__value mind-word">{t?.word ?? "–"}</div><div className="metric__label">Today</div></div>
        <div><div className="metric__value mind-word">{w.word ?? "–"}</div><div className="metric__label">This week ({w.mood_days} days)</div></div>
        <div><div className="metric__value mind-word">{change == null ? "–" : Math.abs(change) < 0.05 ? "Steady" : change > 0 ? "Up" : "Down"}</div><div className="metric__label">On last week</div></div>
      </div>
      {hasMood ? <MoodChart days={m.days} /> : (
        <p className="muted" style={{ margin: 0, fontSize: 13 }}>{m.available
          ? "No mood from Apple Health yet. Log it there (Health, State of Mind, or the Watch's Mindfulness app), and add State of Mind to a Health Auto Export automation sending to SirisAI."
          : "SirisAI isn't answering, so Apple Health's mood can't be shown. The tools below still work."}</p>
      )}
    </Glass>
  );
}

function MindfulCard({ m }: { m: Mind }) {
  const w = m.week;
  return (
    <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Mindful minutes">
      <header className="widget__head"><Flower2 aria-hidden="true" /><span>Mindful minutes</span></header>
      <div className="metrics metrics--compact">
        <div><div className="metric__value">{Math.round((m.today?.mindful_minutes ?? 0) + (m.today?.here_minutes ?? 0))}</div><div className="metric__label">Today</div></div>
        <div><div className="metric__value">{Math.round(w.mindful_minutes)}</div><div className="metric__label">This week</div></div>
        <div><div className="metric__value">{Math.round(w.mindful_before)}</div><div className="metric__label">Last week</div></div>
      </div>
      <MinutesChart days={m.days} />
      <p className="muted" style={{ margin: 0, fontSize: 12 }}>From Apple Health (the Mindfulness app, or any app that writes mindful minutes), plus time on the tools below ({m.tools_minutes_week} min this week).</p>
    </Glass>
  );
}

function PatternsCard({ m }: { m: Mind }) {
  return (
    <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="What helps your mood">
      <header className="widget__head"><Lightbulb aria-hidden="true" /><span>What helps</span></header>
      <List className="items">
        {m.patterns.map((p) => (
          <li key={p.key} className="item"><span className="item__text"><span className="item__title career-wrap">{p.text}</span>
            <span className="item__subtitle">{signed(p.with)} against {signed(p.without)}, over {p.days} days</span></span></li>
        ))}
      </List>
    </Glass>
  );
}

/* -- tools ------------------------------------------------------------------------------------------------------- */

const PATTERNS = {
  box: { name: "Box breathing", steps: [["In", 4], ["Hold", 4], ["Out", 4], ["Hold", 4]] },
  relax: { name: "4-7-8", steps: [["In", 4], ["Hold", 7], ["Out", 8]] },
  sigh: { name: "Long sigh", steps: [["In", 2], ["In again", 1], ["Out slowly", 6]] },
} as const;
type Pattern = keyof typeof PATTERNS;

function ToolsCard({ onDone }: { onDone: () => void }) {
  const [tool, setTool] = useState<"breathe" | "ground" | "reframe" | "gratitude">("breathe");
  return (
    <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Tools">
      <header className="widget__head"><Brain aria-hidden="true" /><span>Tools</span></header>
      <div className="row career-views" role="tablist" aria-label="Tools">
        {([["breathe", "Breathe"], ["ground", "Ground"], ["reframe", "Reframe"], ["gratitude", "Three good things"]] as const).map(([id, label]) => (
          <button key={id} type="button" role="tab" aria-selected={tool === id} className={`chip chip--button ${tool === id ? "chip--active" : ""}`} onClick={() => setTool(id)}>{label}</button>
        ))}
      </div>
      {tool === "breathe" && <Breathe onDone={onDone} />}
      {tool === "ground" && <Ground onDone={onDone} />}
      {tool === "reframe" && <Reframe onDone={onDone} />}
      {tool === "gratitude" && <Gratitude onDone={onDone} />}
    </Glass>
  );
}

/** Paced breathing: the circle grows as you breathe in and shrinks as you breathe out. The time counts as mindful minutes here. */
export function Breathe({ onDone, minutes: start = 2, tool = "breathing" }: { onDone?: () => void; minutes?: number; tool?: "breathing" | "urge" }) {
  const [pattern, setPattern] = useState<Pattern>("box");
  const [minutes, setMinutes] = useState(start);
  const [run, setRun] = useState<{ began: number } | null>(null);
  const [, tick] = useState(0);
  const saved = useRef(false);
  useEffect(() => { if (!run) return; const t = window.setInterval(() => tick((n) => n + 1), 250); return () => window.clearInterval(t); }, [run]);
  const steps = PATTERNS[pattern].steps;
  const cycle = steps.reduce((n, [, s]) => n + s, 0);
  const elapsed = run ? (Date.now() - run.began) / 1000 : 0;
  const left = Math.max(0, minutes * 60 - elapsed);
  let at = elapsed % cycle, step = 0;
  while (run && at >= steps[step][1]) { at -= steps[step][1]; step = (step + 1) % steps.length; }
  const [label, secs] = steps[step];
  const phase = label.startsWith("In") ? at / secs : label.startsWith("Out") ? 1 - at / secs : (steps[(step + steps.length - 1) % steps.length][0].startsWith("In") ? 1 : 0);
  const finish = (done: boolean) => {
    const seconds = Math.round(Math.min(elapsed, minutes * 60));
    setRun(null);
    if (!saved.current && seconds >= 10) { saved.current = true; mind.session(tool, seconds).then(() => onDone?.()).catch(() => {}); }
    if (done) try { navigator.vibrate?.(200); } catch { /* no */ }
  };
  useEffect(() => { if (run && left <= 0) finish(true); });
  return (
    <div className="stack" style={{ gap: 10, alignItems: "center" }}>
      {!run && (
        <div className="row" style={{ gap: 6, flexWrap: "wrap", justifyContent: "center" }}>
          {(Object.keys(PATTERNS) as Pattern[]).map((p) => <button key={p} type="button" className={`chip chip--button ${pattern === p ? "chip--active" : ""}`} aria-pressed={pattern === p} onClick={() => setPattern(p)}>{PATTERNS[p].name}</button>)}
          <select className="field field--small" aria-label="How long" value={minutes} onChange={(e) => setMinutes(Number(e.target.value))}>
            {[1, 2, 3, 5, 10].map((n) => <option key={n} value={n}>{n} min</option>)}
          </select>
        </div>
      )}
      <div className="mind-breath" aria-hidden="true"><span style={{ transform: `scale(${0.45 + 0.55 * (run ? phase : 0.3)})` }} /></div>
      <p role="status" style={{ margin: 0, fontSize: 18, fontWeight: 600 }}>{run ? `${label} · ${Math.ceil(secs - at)}` : PATTERNS[pattern].name}</p>
      {run && <p className="muted" style={{ margin: 0, fontSize: 13 }}>{Math.floor(left / 60)}:{String(Math.floor(left % 60)).padStart(2, "0")} left</p>}
      {run ? <button type="button" className="button" onClick={() => finish(false)}>Stop</button>
        : <button type="button" className="button button--primary" onClick={() => { saved.current = false; setRun({ began: Date.now() }); }}>Start</button>}
    </div>
  );
}

const SENSES = [["5", "things you can see"], ["4", "things you can touch"], ["3", "things you can hear"], ["2", "things you can smell"], ["1", "thing you can taste"]] as const;

/** 5-4-3-2-1 grounding: one sense at a time, back to the room you're in. */
function Ground({ onDone }: { onDone: () => void }) {
  const [step, setStep] = useState(-1);
  const began = useRef(0);
  if (step < 0) return (
    <div className="stack" style={{ gap: 8 }}>
      <p style={{ margin: 0 }}>When your head's racing: name what's around you, one sense at a time.</p>
      <button type="button" className="button button--primary" style={{ alignSelf: "flex-start" }} onClick={() => { began.current = Date.now(); setStep(0); }}>Start</button>
    </div>
  );
  if (step >= SENSES.length) return (
    <div className="stack" style={{ gap: 8 }}>
      <p style={{ margin: 0 }}>Done. Take one slow breath out.</p>
      <button type="button" className="button" style={{ alignSelf: "flex-start" }} onClick={() => setStep(-1)}>Again</button>
    </div>
  );
  const [n, what] = SENSES[step];
  return (
    <div className="stack" style={{ gap: 8 }}>
      <p role="status" style={{ margin: 0, fontSize: 18 }}><strong>{n}</strong> {what}</p>
      <button type="button" className="button button--primary" style={{ alignSelf: "flex-start" }} onClick={() => {
        if (step === SENSES.length - 1) mind.session("grounding", Math.max(10, Math.round((Date.now() - began.current) / 1000))).then(onDone).catch(() => {});
        setStep(step + 1);
      }}>{step === SENSES.length - 1 ? "Done" : "Next"}</button>
    </div>
  );
}

/** A thought, looked at again: what happened, what you told yourself, the evidence, and a fairer way to see it. */
function Reframe({ onDone }: { onDone: () => void }) {
  const [f, setF] = useState({ situation: "", thought: "", evidence: "", balanced: "" });
  const [msg, setMsg] = useState<string | null>(null);
  const fields: [keyof typeof f, string, string][] = [
    ["situation", "What happened?", "The meeting ran over and I missed the gym"],
    ["thought", "What did you tell yourself?", "I always let things slip"],
    ["evidence", "What's the evidence for and against it?", "I've trained 3 times this week"],
    ["balanced", "A fairer way to see it", "One missed session doesn't undo the week"],
  ];
  return (
    <form className="stack" style={{ gap: 8 }} onSubmit={async (e) => {
      e.preventDefault();
      if (!f.thought.trim() || !f.balanced.trim()) { setMsg("Fill in the thought and a fairer way to see it."); return; }
      try { await mind.journal("reframe", f.balanced.trim(), { situation: f.situation, thought: f.thought, evidence: f.evidence }); setF({ situation: "", thought: "", evidence: "", balanced: "" }); setMsg("Saved to your journal."); onDone(); }
      catch (err) { setMsg(err instanceof Error ? err.message : "Couldn't save it."); }
    }}>
      {fields.map(([k, label, ph]) => (
        <label key={k} className="stack" style={{ gap: 4, fontSize: 13 }}>{label}
          <textarea className="field" rows={2} placeholder={ph} value={f[k]} maxLength={500} onChange={(e) => setF({ ...f, [k]: e.target.value })} /></label>
      ))}
      <button type="submit" className="button button--primary" style={{ alignSelf: "flex-start" }}>Save</button>
      {msg && <p className="muted" role="status" style={{ margin: 0, fontSize: 13 }}>{msg}</p>}
    </form>
  );
}

function Gratitude({ onDone }: { onDone: () => void }) {
  const [items, setItems] = useState(["", "", ""]);
  const [msg, setMsg] = useState<string | null>(null);
  return (
    <form className="stack" style={{ gap: 8 }} onSubmit={async (e) => {
      e.preventDefault();
      const said = items.map((x) => x.trim()).filter(Boolean);
      if (!said.length) return;
      try { await mind.journal("gratitude", said.join("\n")); setItems(["", "", ""]); setMsg("Saved."); onDone(); }
      catch (err) { setMsg(err instanceof Error ? err.message : "Couldn't save it."); }
    }}>
      <p className="muted" style={{ margin: 0, fontSize: 13 }}>Three things that went well today, however small, and why.</p>
      {items.map((v, i) => <input key={i} className="field" aria-label={`Good thing ${i + 1}`} value={v} maxLength={300} onChange={(e) => setItems(items.map((x, j) => (j === i ? e.target.value : x)))} />)}
      <button type="submit" className="button button--primary" style={{ alignSelf: "flex-start" }}>Save</button>
      {msg && <p className="muted" role="status" style={{ margin: 0, fontSize: 13 }}>{msg}</p>}
    </form>
  );
}

/** What's behind the lock (9.2): fetched only once unlocked, and dropped (not cached) the moment it locks again. */
function useLockedData<T>(load: () => Promise<T>, enabled: boolean, bump = 0): { data: T | null; error: string | null; set: (v: T) => void } {
  const open = useUnlocked();
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!enabled) { setData(null); return; }
    let live = true;
    setData(null); setError(null);
    load().then((v) => { if (live) setData(v); }).catch((e) => { if (live) setError(e instanceof Error ? e.message : String(e)); });
    return () => { live = false; };
  }, [open, enabled, bump]);  // eslint-disable-line react-hooks/exhaustive-deps
  return { data, error, set: setData };
}

/** The lock's front: Face ID opens it. With no passkey set up, it says how to lock it. */
function Locked({ what }: { what: string }) {
  const [msg, setMsg] = useState<string | null>(null);
  return (
    <div className="stack" style={{ gap: 8 }}>
      <p className="muted" style={{ margin: 0, fontSize: 13 }}><Lock size={12} aria-hidden="true" /> {what} is locked.</p>
      <button type="button" className="button button--primary" style={{ alignSelf: "flex-start" }}
        onClick={async () => { setMsg(null); try { await mind.unlock(); } catch (e) { setMsg(e instanceof Error ? e.message : "Couldn't unlock."); } }}>Unlock with Face ID</button>
      {msg && <p className="tone-warning" role="status" style={{ margin: 0, fontSize: 13 }}>{msg}</p>}
    </div>
  );
}

function JournalCard({ m, onChange }: { m: Mind; onChange: () => void }) {
  const [text, setText] = useState("");
  const open = useUnlocked() || !m.locking;
  const [bump, setBump] = useState(0);
  const list = useLockedData(() => mind.journalList(), open, bump + m.journal_count);
  const entries: JournalEntry[] = list.data?.journal ?? [];
  const changed = () => { setBump((n) => n + 1); onChange(); };
  return (
    <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Journal">
      <header className="widget__head"><BookHeart aria-hidden="true" /><span>Journal</span></header>
      <form className="row" style={{ gap: 8 }} onSubmit={async (e) => { e.preventDefault(); if (!text.trim()) return; await mind.journal("note", text.trim()); setText(""); changed(); }}>
        <input className="field" style={{ flex: 1, minWidth: 0 }} placeholder="What's on your mind?" aria-label="Journal entry" value={text} maxLength={2000} onChange={(e) => setText(e.target.value)} />
        <button type="submit" className="button">Add</button>
      </form>
      {!open && m.journal_count > 0 && <Locked what={`Your journal (${m.journal_count} entr${m.journal_count === 1 ? "y" : "ies"})`} />}
      {open && list.error && <p className="tone-warning" style={{ margin: 0, fontSize: 13 }}>{list.error}</p>}
      {open && entries.length > 0 && (
        <List className="items">
          {entries.map((j) => (
            <li key={j.id} className="item">
              <span className="item__text">
                <span className="item__title career-wrap">{j.kind === "reframe" && j.thought ? `“${j.thought}” → ${j.text}` : j.text.split("\n").join(" · ")}</span>
                <span className="item__subtitle">{shortDay(j.at.slice(0, 10))} · {j.kind === "gratitude" ? "good things" : j.kind === "reframe" ? "reframe" : "note"}</span>
              </span>
              <button type="button" className="icon-link" aria-label="Delete the entry" onClick={async () => { if (window.confirm("Delete this entry?")) { await mind.unjournal(j.id); changed(); } }}><Trash2 size={14} aria-hidden="true" /></button>
            </li>
          ))}
        </List>
      )}
      {open && m.locking && <button type="button" className="chip chip--button" style={{ alignSelf: "flex-start" }} onClick={lockNow}><Lock size={12} aria-hidden="true" /> Lock</button>}
      {!m.locking && m.journal_count > 0 && <p className="muted" style={{ margin: 0, fontSize: 12 }}>Add a passkey (Security) and your journal and Clarity open only with Face ID.</p>}
    </Glass>
  );
}

/* -- Clarity ----------------------------------------------------------------------------------------------------- */

const TRIGGERS = ["Bored", "Stressed", "Tired", "Lonely", "Late night", "Phone in bed", "After a drink", "Other"];
const ALTERNATIVES = ["Leave the room you're in", "Phone in another room for 20 minutes", "Cold water on your face", "20 push-ups or a short walk", "Message someone", "Two minutes' breathing (below)"];

/** Clarity: a private streak. Closed each time you come to the page, only fetched once you open it, and (9.2) behind Face ID. */
function ClarityCard({ locking }: { locking: boolean }) {
  const [open, setOpen] = useState(false);
  const unlockedNow = useUnlocked();
  return (
    <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Clarity">
      <button type="button" className="widget__head mind-fold" aria-expanded={open} onClick={() => setOpen(!open)}>
        <Shield aria-hidden="true" /><span>Clarity</span><ChevronDown size={16} aria-hidden="true" className={open ? "mind-fold__open" : ""} />
      </button>
      {open && (unlockedNow || !locking ? <ClarityBody /> : <Locked what="Clarity" />)}
    </Glass>
  );
}

function ClarityBody() {
  const res = useLockedData<Clarity>(() => mind.clarity(), true);
  const c = res.data;
  const [urge, setUrge] = useState<{ began: number; trigger: string } | null>(null);
  const [editing, setEditing] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const set = (next: Clarity) => res.set(next);
  if (!c) return res.error ? <p className="tone-warning" style={{ margin: 0 }}>{res.error}</p> : <div className="skeleton" style={{ height: 120 }} aria-busy="true" />;
  if (!c.started) return (
    <div className="stack" style={{ gap: 8 }}>
      <p style={{ margin: 0 }}>A private streak: days clear, the urges you ride out, and what sets them off. It stays on SirisOS only.</p>
      <button type="button" className="button button--primary" style={{ alignSelf: "flex-start" }} onClick={async () => set(await mind.start())}>Start today</button>
    </div>
  );
  if (urge) return <UrgeMode c={c} trigger={urge.trigger} began={urge.began} onEnd={(next, text) => { set(next); setUrge(null); setMsg(text); }} />;
  return (
    <div className="stack" style={{ gap: 10 }}>
      <div className="metrics metrics--compact">
        <div><div className="metric__value">{c.streak}</div><div className="metric__label">Days clear</div></div>
        <div><div className="metric__value">{c.best}</div><div className="metric__label">Best</div></div>
        <div><div className="metric__value">{c.clear_last_30}/30</div><div className="metric__label">Last 30 days</div></div>
      </div>
      {c.next && <p className="muted" style={{ margin: 0, fontSize: 13 }}>{c.next.left} day{c.next.left === 1 ? "" : "s"} to {c.next.days}.</p>}
      <div className="mind-month" role="img" aria-label={`Last 30 days: ${c.clear_last_30} clear`}>
        {c.month.map((d) => <span key={d.date} className={`mind-month__day ${d.status ? `mind-month__day--${d.status}` : ""}`} title={`${shortDay(d.date)}${d.status ? `: ${d.status}` : ""}`} />)}
      </div>
      <button type="button" className="button button--primary" onClick={() => setUrge({ began: Date.now(), trigger: "" })}>I'm having an urge</button>
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <span className="muted" style={{ fontSize: 13 }}>Today:</span>
        <button type="button" className={`chip chip--button ${c.checked_today === "clear" ? "chip--active" : ""}`} onClick={async () => { set(await mind.check("clear")); setMsg("Another clear day."); }}>Clear</button>
        <button type="button" className={`chip chip--button ${c.checked_today === "slip" ? "chip--active" : ""}`} onClick={async () => {
          if (!window.confirm("Log a slip? The streak starts again from today; your best and your history stay.")) return;
          set(await mind.check("slip")); setMsg(`A slip isn't starting over: ${c.clear_last_30} of your last 30 days were clear. Look at what set it off, and go again.`);
        }}>Slipped</button>
      </div>
      {msg && <p role="status" style={{ margin: 0, fontSize: 13 }}>{msg}</p>}
      {(c.urges_week > 0 || c.rode_out_all > 0) && (
        <p className="muted" style={{ margin: 0, fontSize: 13 }}>This week: {c.urges_week} urge{c.urges_week === 1 ? "" : "s"}, {c.rode_out_week} ridden out. {c.rode_out_all} ridden out in all.</p>
      )}
      {c.triggers.length > 0 && (
        <div className="stack" style={{ gap: 4 }}>
          <span className="muted" style={{ fontSize: 13 }}>What sets it off (60 days)</span>
          <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>{c.triggers.map((t) => <span key={t.trigger} className="chip">{t.trigger} · {t.count}</span>)}</div>
          <span className="muted" style={{ fontSize: 13 }}>When: {c.times.filter((t) => t.count).map((t) => `${t.part} ${t.count}`).join(", ") || "–"}</span>
        </div>
      )}
      <label className="row" style={{ gap: 8, fontSize: 13 }}>
        <input type="checkbox" checked={c.nudge} onChange={async (e) => set(await mind.nudge(e.target.checked))} />
        <span>A quiet nudge before your usual time{c.risky ? ` (${c.risky.nudge_at}, as urges come most around ${c.risky.hour}:00)` : " (once a few urges show when that is)"}. It just says "A moment for you".</span>
      </label>
      {editing ? <PlanEditor c={c} onSaved={(next) => { set(next); setEditing(false); }} /> : (
        <div className="stack" style={{ gap: 4 }}>
          <span className="muted" style={{ fontSize: 13 }}>Why it matters to you</span>
          {c.reasons.length ? <List className="mind-list">{c.reasons.map((r) => <li key={r}>{r}</li>)}</List> : <p className="muted" style={{ margin: 0, fontSize: 13 }}>Add your reasons: they're shown when an urge hits.</p>}
          <span className="muted" style={{ fontSize: 13 }}>Your plan</span>
          {c.plan.length ? <List className="mind-list">{c.plan.map((r) => <li key={r}>{r}</li>)}</List> : <p className="muted" style={{ margin: 0, fontSize: 13 }}>e.g. phone charges outside the bedroom; Screen Time's web content limit on (Settings, Screen Time, Content & Privacy Restrictions).</p>}
          <button type="button" className="chip chip--button" style={{ alignSelf: "flex-start" }} onClick={() => setEditing(true)}>Edit reasons and plan</button>
        </div>
      )}
    </div>
  );
}

/** An urge, ridden out: your reasons, something else to do, and a timer. Urges peak and pass, usually within 15 minutes. */
function UrgeMode({ c, trigger: first, began, onEnd }: { c: Clarity; trigger: string; began: number; onEnd: (c: Clarity, msg: string) => void }) {
  const [trigger, setTrigger] = useState(first);
  const [, tick] = useState(0);
  useEffect(() => { const t = window.setInterval(() => tick((n) => n + 1), 1000); return () => window.clearInterval(t); }, []);
  const gone = Math.floor((Date.now() - began) / 1000);
  const end = async (outcome: "rode" | "slip") => {
    if (gone >= 10) mind.session("urge", gone).catch(() => {});
    const next = await mind.urge(trigger, outcome);
    onEnd(next, outcome === "rode" ? `Ridden out. That's ${next.rode_out_all}.` : "Logged. The streak starts again from today; your best stays.");
  };
  return (
    <div className="stack" style={{ gap: 10 }}>
      <p style={{ margin: 0, fontSize: 16, fontWeight: 600 }}>It'll pass. Most urges peak and fade within 15 minutes.</p>
      <p className="muted" role="timer" style={{ margin: 0 }}>{Math.floor(gone / 60)}:{String(gone % 60).padStart(2, "0")} so far · {c.streak} days clear</p>
      {c.reasons.length > 0 && <List className="mind-list">{c.reasons.map((r) => <li key={r}>{r}</li>)}</List>}
      <span className="muted" style={{ fontSize: 13 }}>Do one of these now</span>
      <List className="mind-list">{(c.plan.length ? c.plan : ALTERNATIVES).map((a) => <li key={a}>{a}</li>)}</List>
      <details><summary className="muted" style={{ fontSize: 13 }}>Breathe with it</summary><Breathe minutes={2} tool="urge" /></details>
      <div className="row" style={{ gap: 6, flexWrap: "wrap" }} role="group" aria-label="What set it off?">
        {TRIGGERS.map((t) => <button key={t} type="button" aria-pressed={trigger === t.toLowerCase()} className={`chip chip--button ${trigger === t.toLowerCase() ? "chip--active" : ""}`} onClick={() => setTrigger(t.toLowerCase())}>{t}</button>)}
      </div>
      <div className="row" style={{ gap: 8 }}>
        <button type="button" className="button button--primary" onClick={() => end("rode")}>It passed</button>
        <button type="button" className="button" onClick={() => end("slip")}>I slipped</button>
      </div>
    </div>
  );
}

function PlanEditor({ c, onSaved }: { c: Clarity; onSaved: (c: Clarity) => void }) {
  const [reasons, setReasons] = useState(c.reasons.join("\n"));
  const [plan, setPlan] = useState(c.plan.join("\n"));
  const lines = (s: string) => s.split("\n").map((x) => x.trim()).filter(Boolean);
  return (
    <form className="stack" style={{ gap: 8 }} onSubmit={async (e) => { e.preventDefault(); onSaved(await mind.plan(lines(reasons), lines(plan))); }}>
      <label className="stack" style={{ gap: 4, fontSize: 13 }}>Why it matters to you (one a line)
        <textarea className="field" rows={3} value={reasons} onChange={(e) => setReasons(e.target.value)} /></label>
      <label className="stack" style={{ gap: 4, fontSize: 13 }}>Your plan: what you'll do instead, and what makes it harder (one a line)
        <textarea className="field" rows={3} value={plan} onChange={(e) => setPlan(e.target.value)} /></label>
      <button type="submit" className="button button--primary" style={{ alignSelf: "flex-start" }}>Save</button>
    </form>
  );
}

function SupportCard() {
  return (
    <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Support">
      <header className="widget__head"><LifeBuoy aria-hidden="true" /><span>If it's too much</span></header>
      <p style={{ margin: 0, fontSize: 14 }}>Talk to someone, any time: <a className="brief-link" href="tel:131114">Lifeline 13 11 14</a> · <a className="brief-link" href="tel:1300224636">Beyond Blue 1300 22 4636</a>. In an emergency, call <a className="brief-link" href="tel:000">000</a>. A GP can set up a Mental Health Treatment Plan for subsidised sessions with a psychologist.</p>
      <p className="muted" style={{ margin: 0, fontSize: 12 }}><Wind size={12} aria-hidden="true" /> These tools help day to day; they aren't a replacement for care.</p>
    </Glass>
  );
}

/* -- habits (9.2) ------------------------------------------------------------------------------------------------ */

/** Daily habits, each with a streak, your best and the last 30 days. Tap a day in the grid to fix it. */
const WEEK = ["M", "T", "W", "T", "F", "S", "S"];
const WEEK_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

/** 9.8: which days a habit is for. None picked means every day. */
export function DayPicker({ days, onChange, label }: { days: number[]; onChange: (days: number[]) => void; label: string }) {
  return (
    <span className="row habit-days" role="group" aria-label={label} style={{ gap: 4, flexWrap: "wrap" }}>
      {WEEK.map((d, i) => {
        const on = days.includes(i);
        return (
          <button key={i} type="button" className={`chip chip--button habit-day ${on ? "chip--active" : ""}`} aria-pressed={on} aria-label={WEEK_NAMES[i]}
            onClick={() => onChange(on ? days.filter((x) => x !== i) : [...days, i].sort())}>{d}</button>
        );
      })}
    </span>
  );
}

// 12.45: how many days in a row closes a habit out (0: no end).
const GOALS = [7, 14, 21, 30, 60, 90, 100, 0];
const goalWords = (g: number) => (g ? `${g} days in a row` : "No end");

function GoalPicker({ label, value, onChange }: { label: string; value: number; onChange: (g: number) => void }) {
  return (
    <select className="field" aria-label={label} value={value} style={{ width: "auto" }} onChange={(e) => onChange(Number(e.target.value))}>
      {GOALS.map((g) => <option key={g} value={g}>{g ? `Achieved after ${g} days in a row` : "No end"}</option>)}
    </select>
  );
}

export function HabitsView() {
  const res = useResource<HabitList>("mind:habits", () => mind.habits(), { staleMs: 30_000, persist: true });
  const [name, setName] = useState("");
  const [newDays, setNewDays] = useState<number[]>([]);
  const [fixing, setFixing] = useState<string | null>(null);  // 12.67.5: the habit whose past days are open
  const [daysOf, setDaysOf] = useState<string | null>(null);  // the habit whose days are being changed
  const [editing, setEditing] = useState<{ id: string; name: string; days: number[]; goal: number } | null>(null);  // 11.10
  const [newGoal, setNewGoal] = useState(30);
  const [showStopped, setShowStopped] = useState(false);
  const [showAchieved, setShowAchieved] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [cheer, setCheer] = useState<string | null>(null);
  const habits = res.data?.habits ?? [];
  const stopped = res.data?.stopped ?? [];
  const achieved = res.data?.achieved ?? [];
  const run = async (fn: () => Promise<HabitList>) => {
    setMsg(null);
    try {
      const next = await fn();
      // 12.45: a habit that just closed out is worth saying so.
      const was = new Set(achieved.filter((a) => a.current).map((a) => a.id));
      const now = (next.achieved ?? []).filter((a) => a.current && !was.has(a.id));
      if (now.length) setCheer(now.map((a) => `${a.name}: ${a.streak} day${a.streak === 1 ? "" : "s"} in a row`).join(", "));
      res.mutate?.({ stopped, achieved, ...next });
    } catch (e) { setMsg(e instanceof Error ? e.message : "Couldn't save that."); }
  };
  return (
    <>
      <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Habits">
        <header className="widget__head"><Repeat aria-hidden="true" /><span>Habits</span></header>
        {!res.data && !res.error && <div className="skeleton" style={{ height: 80 }} aria-busy="true" />}
        {res.data && !habits.length && <p className="muted" style={{ margin: 0, fontSize: 13 }}>Add one you want to do every day: stretch, read 20 pages, phone out of the bedroom.</p>}
        <List className="items">
          {habits.map((h) => (
            <li key={h.id} className="item habit">
              <button type="button" className={`gym-sets__done ${h.today ? "gym-sets__done--on" : ""}`} aria-pressed={h.today} aria-label={`${h.name}: done today`}
                onClick={() => run(() => mind.markHabit(h.id, !h.today))}><Check size={16} aria-hidden="true" /></button>
              <span className="item__text">
                {editing?.id === h.id ? (
                  <form className="stack habit-edit" style={{ gap: 6 }} aria-label={`Edit ${h.name}`}
                    onSubmit={(e) => { e.preventDefault(); const n = editing.name.trim(); if (n) void run(() => mind.changeHabit(h.id, { name: n, days: editing.days, goal_days: editing.goal })).then(() => setEditing(null)); }}>
                    <input className="field" aria-label="Habit name" value={editing.name} maxLength={60} onChange={(e) => setEditing({ ...editing, name: e.target.value })} />
                    <DayPicker label={`Days for ${h.name}`} days={editing.days} onChange={(days) => setEditing({ ...editing, days })} />
                    <GoalPicker label={`Goal for ${h.name}`} value={editing.goal} onChange={(goal) => setEditing({ ...editing, goal })} />
                    <span className="row" style={{ gap: 6, flexWrap: "wrap" }}>
                      <button type="submit" className="button button--primary button--small" disabled={!editing.name.trim()}>Save</button>
                      <button type="button" className="button button--small" onClick={() => setEditing(null)}>Cancel</button>
                      <button type="button" className="chip chip--button" aria-label={`Move ${h.name} up`} disabled={habits[0]?.id === h.id} onClick={() => run(() => mind.changeHabit(h.id, { move: -1 }))}><ArrowUp size={12} aria-hidden="true" /> Up</button>
                      <button type="button" className="chip chip--button" aria-label={`Move ${h.name} down`} disabled={habits.at(-1)?.id === h.id} onClick={() => run(() => mind.changeHabit(h.id, { move: 1 }))}><ArrowDown size={12} aria-hidden="true" /> Down</button>
                      <button type="button" className="chip chip--button" onClick={() => { setEditing(null); void run(() => mind.changeHabit(h.id, { achieved: true })); }}><Trophy size={12} aria-hidden="true" /> Achieved</button>
                      <button type="button" className="chip chip--button tone-critical" onClick={() => { setEditing(null); undoable({ text: `Stopped tracking ${h.name}`, run: () => run(() => mind.changeHabit(h.id, { archived: true })) }); }}>Stop tracking</button>
                    </span>
                  </form>
                ) : <span className="item__title">{h.name}</span>}
                <span className="item__subtitle" style={{ whiteSpace: "normal" }}>
                  <button type="button" className="habit-when" aria-expanded={daysOf === h.id} onClick={() => setDaysOf(daysOf === h.id ? null : h.id)}>{h.when ?? "Every day"}</button>
                  {" · "}{h.streak ? `${h.streak}-day streak` : "No streak yet"}{h.to_go != null ? ` · ${h.to_go} to go` : ""} · best {h.best} · {h.rate}% in 30 days</span>
                {daysOf === h.id && (
                  <DayPicker label={`Days for ${h.name}`} days={h.days ?? []} onChange={(days) => run(() => mind.changeHabit(h.id, { days }))} />
                )}
                {/* 12.67.5: the strip opens the days, each big enough to tap; its own squares were 6 px, so a miss changed the wrong day. */}
                <button type="button" className="habit-strip" aria-expanded={fixing === h.id} aria-label={`${h.name}, the last 30 days: ${h.month.filter((d) => d.done).length} done. Change a day`}
                  onClick={() => setFixing(fixing === h.id ? null : h.id)}>
                  <span className="mind-month mind-month--small" aria-hidden="true">
                    {h.month.map((d) => <span key={d.date} className={`mind-month__day ${d.done ? "mind-month__day--clear" : ""} ${d.due === false && !d.done ? "mind-month__day--off" : ""}`} />)}
                  </span>
                </button>
                {fixing === h.id && <span className="habit-month" role="group" aria-label={`${h.name}: change a day`}>
                  {WEEK.map((d, i) => <span key={`w${i}`} className="habit-month__head" aria-hidden="true">{d}</span>)}
                  {h.month.map((d) => (
                    <button key={d.date} type="button" className={`habit-month__day ${d.done ? "habit-month__day--done" : ""} ${d.due === false && !d.done ? "habit-month__day--off" : ""}`} aria-pressed={d.done}
                      style={d === h.month[0] ? { gridColumnStart: (new Date(`${d.date}T12:00:00`).getDay() + 6) % 7 + 1 } : undefined}
                      aria-label={`${shortDay(d.date)}: ${d.done ? "done" : d.due === false ? "not one of its days" : "not done"}`} onClick={() => run(() => mind.markHabit(h.id, !d.done, d.date))}>{Number(d.date.slice(8))}</button>
                  ))}
                </span>}
              </span>
              {editing?.id !== h.id && (
                <button type="button" className="icon-link" aria-label={`Edit ${h.name}`}
                  onClick={() => { setDaysOf(null); setEditing({ id: h.id, name: h.name, days: h.days ?? [], goal: h.goal_days === undefined ? 30 : h.goal_days ?? 0 }); }}><Pencil size={14} aria-hidden="true" /></button>
              )}
            </li>
          ))}
        </List>
        <form className="stack" style={{ gap: 6 }} onSubmit={(e) => { e.preventDefault(); if (name.trim()) run(() => mind.addHabit(name.trim(), newDays, newGoal)).then(() => { setName(""); setNewDays([]); setNewGoal(30); }); }}>
          <span className="row" style={{ gap: 8 }}>
            <input className="field" style={{ flex: 1, minWidth: 0 }} placeholder="A new habit" aria-label="New habit" value={name} maxLength={60} onChange={(e) => setName(e.target.value)} />
            <button type="submit" className="button">Add</button>
          </span>
          {name.trim() && (
            <span className="row" style={{ gap: 6, flexWrap: "wrap", alignItems: "center" }}>
              <span className="muted" style={{ fontSize: 12 }}>{newDays.length && newDays.length < 7 ? "On" : "Every day, or pick days:"}</span>
              <DayPicker label="Days for the new habit" days={newDays} onChange={setNewDays} />
              <GoalPicker label="Goal for the new habit" value={newGoal} onChange={setNewGoal} />
            </span>
          )}
        </form>
        {cheer && (
          <p className="tone-good" role="status" style={{ margin: 0 }}>
            <Trophy size={14} aria-hidden="true" /> Achieved: {cheer}. It's in Achieved below.
          </p>
        )}
        {achieved.length > 0 && (
          <>
            <button type="button" className="chip chip--button" style={{ alignSelf: "flex-start" }} aria-expanded={showAchieved} onClick={() => setShowAchieved(!showAchieved)}>
              <Trophy size={12} aria-hidden="true" /> Achieved ({achieved.length})</button>
            {showAchieved && (
              <List className="items" aria-label="Achieved habits">
                {achieved.map((a) => (
                  <li key={`${a.id}:${a.on}`} className="item">
                    <span className="item__text">
                      <span className="item__title">{a.name}</span>
                      <span className="item__subtitle">{a.streak} day{a.streak === 1 ? "" : "s"} in a row{a.auto && a.goal ? ` (goal ${goalWords(a.goal)})` : ""} · achieved {shortDay(a.on)}</span>
                    </span>
                    {a.current && <button type="button" className="chip chip--button" onClick={() => run(() => mind.changeHabit(a.id, { archived: false }))}>Keep going</button>}
                  </li>
                ))}
              </List>
            )}
          </>
        )}
        {stopped.length > 0 && (
          <>
            <button type="button" className="chip chip--button" style={{ alignSelf: "flex-start" }} aria-expanded={showStopped} onClick={() => setShowStopped(!showStopped)}>
              Stopped habits ({stopped.length})</button>
            {showStopped && (
              <List className="items" aria-label="Stopped habits">
                {stopped.map((s) => (
                  <li key={s.id} className="item">
                    <span className="item__text"><span className="item__title">{s.name}</span><span className="item__subtitle">{s.days_done} day{s.days_done === 1 ? "" : "s"} done</span></span>
                    <button type="button" className="chip chip--button" onClick={() => run(() => mind.changeHabit(s.id, { archived: false }))}>Bring back</button>
                  </li>
                ))}
              </List>
            )}
          </>
        )}
        {msg && <p className="tone-warning" role="status" style={{ margin: 0, fontSize: 13 }}>{msg}</p>}
      </Glass>
    </>
  );
}
