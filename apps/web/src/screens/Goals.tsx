import { SirisStar } from "../components/SirisStar";
import { List } from "../components/List";
import { useRef, useState, type FormEvent } from "react";
import { undoable } from "../components/Undo";
import { Check, ChevronLeft, ChevronRight, Minus, Pencil, Plus, Sparkles, Target, Trash2 } from "lucide-react";
import { refreshResource, useResource } from "../api/resource";
import { gym } from "../api/gym";
import { CATEGORY_LABEL, FIXED_KINDS, goals, isAverage, KIND_LABEL, moodFigure, MOODS, type CategorySummary, type GoalCategory, type GoalKind, type GoalSuggestion, type Measure,
  type MeasureSpec, type NewGoalInput, type YearGoal } from "../api/goals";
import { Glass } from "../components/Glass";
import { GoalPace, GoalRings, useGoalsView, ViewSwitch } from "./GoalsViews";

const STATE: Record<YearGoal["state"], { label: string; tone: string }> = {
  done: { label: "Done", tone: "tone-good" },
  on_track: { label: "On track", tone: "tone-good" },
  behind: { label: "Behind", tone: "tone-warning" },
  open: { label: "Not yet", tone: "muted" },
  unknown: { label: "No data yet", tone: "muted" },
};

const num = (v: number) => (Number.isInteger(v) ? v.toLocaleString() : v.toLocaleString(undefined, { maximumFractionDigits: 1 }));

/** The year's goals, set each January (4.4). Running, CPD, journal and tasks count themselves. */
export function GoalsCard({ thisYear }: { thisYear: number }) {
  // ?review=2026 (SirisAI's prompt on Home) opens that year; ?goals=2027 (12.36, December) opens next year's to set.
  const params = new URLSearchParams(window.location.search);
  const asked = Number(params.get("review")) || Number(params.get("goals")) || null;
  const [year, setYear] = useState(asked && asked <= thisYear + 1 ? asked : thisYear);
  const { data, reload, error } = useResource(`goals:${year}`, () => goals.get(year), { staleMs: 5 * 60_000, persist: year === thisYear });
  const [adding, setAdding] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [reviewed, setReviewed] = useState<string | null>(null);
  const [view, setView] = useGoalsView();

  async function run(work: () => Promise<unknown>) {
    setBusy(true);
    setProblem(null);
    try {
      await work();
      await reload(true);
    } catch (e) {
      setProblem(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  const list = data?.goals ?? [];
  const showForm = adding || (data?.set_them ?? false);
  return (
    <Glass as="section" data-feature-skip data-tool="goals" className="widget goals" style={{ minHeight: 0 }} aria-label={`${year} goals`}>
      <header className="widget__head">
        <Target aria-hidden="true" /><span>{year} goals</span>
        <span className="row" style={{ marginLeft: "auto", gap: 2 }}>
          <button type="button" className="icon-link" aria-label="Previous year" onClick={() => setYear((y) => y - 1)}><ChevronLeft size={16} aria-hidden="true" /></button>
          <button type="button" className="icon-link" aria-label="Next year" disabled={year > thisYear && !(data?.later ?? []).some((l) => l.year > year)} onClick={() => setYear((y) => y + 1)}><ChevronRight size={16} aria-hidden="true" /></button>
        </span>
      </header>
      {error && !data && <p className="tone-critical" role="alert" style={{ margin: 0 }}>{error}</p>}
      {data?.set_them && <p style={{ margin: 0 }}>A new year: what do you want to achieve in {year}? Running, CPD, journal and task goals keep count for you.</p>}
      {data && list.length === 0 && !data.set_them && <p className="muted" style={{ margin: 0, fontSize: 14 }}>No goals for {year}{year === thisYear ? " yet" : ""}.</p>}
      {list.length > 0 && (
        <>
          <div className="goals__bar">
            {year === thisYear ? <p className="muted" style={{ margin: 0, fontSize: 13 }}>{data!.through_year}% of the way through {year}.</p> : <span />}
            <ViewSwitch view={view} onChange={setView} />
          </div>
          {view === "rings" && <GoalRings groups={groups(list, data?.categories)} through={year === thisYear ? data!.through_year : year < thisYear ? 100 : 0} />}
          {view === "pace" && <GoalPace list={list} through={year === thisYear ? data!.through_year : year < thisYear ? 100 : 0} />}
          {view === "list" && groups(list, data?.categories).map(({ summary, items }) => (
            <section key={summary.id} className="goals__group" aria-label={`${summary.label} goals`}>
              <h3 className="goals__group-head">
                <span>{summary.label}</span>
                <span className="muted">{summary.done} of {summary.goals} done{summary.behind ? <> · <span className="tone-warning">{summary.behind} behind</span></> : null}</span>
              </h3>
              <List className="items goals__list">
                {items.map((g) => <GoalRow key={g.id} goal={g} busy={busy} through={year === thisYear ? data!.through_year : 100}
                  today={data!.today.startsWith(String(year)) ? data!.today : null}
                  onLog={(day, amount) => run(() => goals.log(year, g.id, day, amount))}
                  onChange={(c) => run(() => goals.change(year, g.id, c))} onRemove={() => run(() => goals.remove(year, g.id))} />)}
              </List>
            </section>
          ))}
        </>
      )}
      {(data?.later?.length ?? 0) > 0 && (
        <div className="goals__later" aria-label="Later goals from SETSTRA">
          <p className="muted" style={{ margin: 0, fontSize: 13 }}>Gym goals due after {year}:</p>
          <List className="items">
            {data!.later!.map((l) => (
              <li key={`${l.year}:${l.id}`} className="item">
                <span className="item__text"><span className="item__title">{l.title}</span>
                  <span className="item__subtitle">{l.by ? `by ${dueDay(l.by)} ${l.by.slice(0, 4)}` : l.year}</span></span>
                <button type="button" className="chip chip--button" onClick={() => setYear(l.year)} aria-label={`Open the ${l.year} goals`}>{l.year} goals</button>
              </li>
            ))}
          </List>
        </div>
      )}
      {showForm ? <NewGoal year={year} busy={busy} measures={data?.measures ?? []} onAdd={(g) => run(async () => { await goals.add(year, g); setAdding(false); })} onCancel={list.length ? () => setAdding(false) : undefined} />
        : <button type="button" className="button button--small" style={{ alignSelf: "flex-start" }} onClick={() => setAdding(true)}><Plus size={14} aria-hidden="true" /> Add a goal</button>}
      {data?.setting_due && list.length > 0 && (
        <div className="goals__ask">
          <p style={{ margin: 0 }}><SirisStar size={14} aria-hidden="true" /> Got everything you want for {year}? Say so and SirisAI stops asking.</p>
          <button type="button" className="button button--small button--primary" disabled={busy}
            onClick={() => run(async () => { await goals.markSet(year); refreshResource("goals:prompt"); })}>I've set my {year} goals</button>
        </div>
      )}
      {data?.review_due && <GoalsReview year={year} items={list} busy={busy} onDone={(carry) => run(async () => {
        const r = await goals.review(year, carry);
        refreshResource("goals:prompt");
        setProblem(null);
        setReviewed(r.carried.length ? `Review done: ${r.carried.length} carried into ${r.into}. Now, what else for ${r.into}?` : `Review done. Now, your goals for ${r.into}.`);
        setYear(r.into);  // 12.36: straight on to next year's goals
        setAdding(true);
      })} />}
      {reviewed && <p className="tone-good" role="status" style={{ margin: 0, fontSize: 14 }}>{reviewed}</p>}
      {problem && <p className="tone-critical" role="alert" style={{ margin: 0, fontSize: 14 }}>{problem}</p>}
    </Glass>
  );
}

/** The year's review (8.3): what wasn't finished is ticked to carry into next year; untick anything to let it go. */
/** 12.36: the goals by category, in the server's order (a category it doesn't know yet goes last, as Personal). */
function groups(list: YearGoal[], summaries: CategorySummary[] | undefined): { summary: CategorySummary; items: YearGoal[] }[] {
  const of = (g: YearGoal): GoalCategory => g.category ?? "personal";
  const order = summaries?.length ? summaries : (Object.keys(CATEGORY_LABEL) as GoalCategory[])
    .filter((c) => list.some((g) => of(g) === c))
    .map((c) => ({ id: c, label: CATEGORY_LABEL[c], goals: 0, done: 0, behind: 0 }));
  return order.map((summary) => {
    const items = list.filter((g) => of(g) === summary.id);
    return { summary: summaries?.length ? summary : { ...summary, goals: items.length, done: items.filter((g) => g.state === "done").length,
      behind: items.filter((g) => g.state === "behind").length }, items };
  }).filter((x) => x.items.length);
}

function GoalsReview({ year, items, busy, onDone }: { year: number; items: YearGoal[]; busy: boolean; onDone: (carry: string[]) => void }) {
  const open = items.filter((g) => g.state !== "done");
  const [carry, setCarry] = useState<string[]>(() => open.map((g) => g.id));
  const done = items.length - open.length;
  return (
    <div data-tool="goals-review" className="goals__ask" aria-label={`Review of ${year}`}>
      <p style={{ margin: 0 }}><Sparkles size={14} aria-hidden="true" /> {items.length ? `${done} of ${items.length} done in ${year}.` : `No goals were set for ${year}.`}
        {open.length ? ` Carry the rest into ${year + 1}?` : ""}</p>
      {open.length > 0 && (
        <List className="items" aria-label="Not finished">
          {open.map((g) => (
            <li key={g.id} className="item">
              <label className="row" style={{ gap: 8, alignItems: "center" }}>
                <input type="checkbox" checked={carry.includes(g.id)} onChange={() => setCarry((c) => (c.includes(g.id) ? c.filter((x) => x !== g.id) : [...c, g.id]))} />
                {g.title}{g.percent != null ? <span className="muted"> · {g.percent}%</span> : null}
              </label>
            </li>
          ))}
        </List>
      )}
      <button type="button" className="button button--small button--primary" style={{ alignSelf: "flex-start" }} disabled={busy} onClick={() => onDone(carry)}>
        {carry.length ? `Finish the review and carry ${carry.length} into ${year + 1}` : "Finish the review"}
      </button>
    </div>
  );
}

/** 12.39: "30 Jun", the day a goal from SETSTRA is due. */
function dueDay(iso: string): string {
  const d = new Date(`${iso}T12:00:00`);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleDateString("en-AU", { day: "numeric", month: "short" });
}

function GoalRow({ goal: g, busy, through, today, onChange, onRemove, onLog }: {
  goal: YearGoal; busy: boolean; through: number; today?: string | null; onChange: (c: Partial<YearGoal>) => void; onRemove: () => void;
  onLog?: (day: string, amount: number) => void;
}) {
  const [gone, setGone] = useState(false);  // 11.15: removed, waiting on Undo
  const [editing, setEditing] = useState(false);  // 12.52
  const state = STATE[g.state];
  const amount = g.kind === "done" ? null : moodFigure(g) ?? `${g.value == null ? "–" : num(g.value)} of ${num(g.target ?? 0)}${g.unit ? ` ${g.unit}` : ""}`;
  // 12.48: an average a week or month says what it's an average of: "23 days so far".
  // 12.79.0: a share says what it's a share of: "9 of 11 nights".
  const each = g.each ?? "day";
  const of = g.kind === "mood_avg" ? "day" : g.kind === "rested_avg" ? "morning" : "night";
  const sofar = g.days_logged ? `${g.days_logged} ${of}${g.days_logged === 1 ? "" : "s"}` : g.kind === "measure" && g.per === "share" ? (g.total != null && g.days_gone ? `${num(g.total)} of ${g.days_gone} ${each}${g.days_gone === 1 ? "" : "s"}` : null)
    : g.kind === "measure" && g.per !== "year" && g.total != null ? `${num(g.total)} ${g.entry === "day" ? (g.total === 1 ? "day" : "days") : "so far"}${g.entry === "day" ? " so far" : ""}` : null;
  const logged = g.today_logged ?? 0;
  // 12.53: next year's goals record nothing until 1 January: no ticks, counts or bar, just the target.
  const waiting = Boolean(g.starts);
  const target = g.kind === "done" || g.target == null ? null : g.target_word ? `target ${g.target_word}` : `target ${num(g.target)}${g.unit ? ` ${g.unit}` : ""}`;
  if (gone) return null;
  return (
    <li className="item goal">
      {g.kind === "done" && !waiting ? (
        <button type="button" className={`icon-link goal__check ${g.done ? "goal__check--on" : ""}`} disabled={busy} aria-pressed={g.done}
          aria-label={g.done ? `Mark "${g.title}" not done` : `Mark "${g.title}" done`} onClick={() => onChange({ done: !g.done })}>
          <Check size={15} aria-hidden="true" />
        </button>
      ) : <Target size={16} className="muted" aria-hidden="true" />}
      <span className="item__text">
        <div className="item__title">{g.title}</div>
        <div className="item__subtitle">
          {waiting ? <span className="muted">Starts {dueDay(g.starts!)}</span> : <span className={state.tone}>{state.label}</span>}
          {waiting ? (target && <> · {target}</>) : amount && <> · <span title={g.kind === "measure" && g.source ? g.source : undefined}>{amount}</span></>}
          {!waiting && sofar && <> · {sofar}</>}
          {g.by && <> · by {dueDay(g.by)}</>}
          {g.from_app === "setstra" && <> · <span title="Set in My SETSTRA: change it there">from SETSTRA</span></>}
          {g.from_app === "gym" && <> · <span title="Set in Lift goals on the gym page: change it there">from the gym page</span></>}
          {" · "}
          <select className="goal__category" value={g.category ?? "personal"} disabled={busy} aria-label={`Category for "${g.title}"`}
            onChange={(e) => onChange({ category: e.target.value as GoalCategory })}>
            {(Object.keys(CATEGORY_LABEL) as GoalCategory[]).map((c) => <option key={c} value={c}>{CATEGORY_LABEL[c]}</option>)}
          </select>
        </div>
        {!waiting && g.kind !== "done" && g.percent != null && (
          <div className="goal__bar" role="img" aria-label={`${g.percent}% there`}>
            <span className={`goal__fill goal__fill--${g.state}`} style={{ width: `${g.percent}%` }} />
            {through < 100 && !isAverage(g) && <span className="goal__mark" style={{ left: `${through}%` }} title="Where you'd be at an even pace" />}
          </div>
        )}
      </span>
      {g.kind === "measure" && today && onLog && g.entry === "day" && (
        <button type="button" className={`chip chip--button goal__today${logged ? " goal__today--on" : ""}`} disabled={busy} aria-pressed={logged > 0}
          aria-label={logged ? `Untick ${each === "night" ? "tonight" : "today"} for "${g.title}"` : `Tick ${each === "night" ? "tonight" : "today"} for "${g.title}"`} title={g.source ?? undefined}
          onClick={() => onLog(today, logged ? 0 : 1)}>
          <Check size={13} aria-hidden="true" /> {each === "night" ? "Tonight" : "Today"}
        </button>
      )}
      {g.kind === "measure" && today && onLog && g.entry === "amount" && (
        <span className="row" style={{ gap: 2 }}>
          <button type="button" className="icon-link" disabled={busy || logged <= 0} aria-label={`One less today for "${g.title}"`} onClick={() => onLog(today, Math.max(0, logged - 1))}><Minus size={15} aria-hidden="true" /></button>
          <button type="button" className="icon-link" disabled={busy} aria-label={`One more today for "${g.title}"`} onClick={() => onLog(today, logged + 1)}><Plus size={15} aria-hidden="true" /></button>
        </span>
      )}
      {g.kind === "count" && !waiting && (
        <span className="row" style={{ gap: 2 }}>
          <button type="button" className="icon-link" disabled={busy || g.progress <= 0} aria-label={`One less for "${g.title}"`} onClick={() => onChange({ progress: Math.max(0, g.progress - 1) })}><Minus size={15} aria-hidden="true" /></button>
          <button type="button" className="icon-link" disabled={busy} aria-label={`One more for "${g.title}"`} onClick={() => onChange({ progress: g.progress + 1 })}><Plus size={15} aria-hidden="true" /></button>
        </span>
      )}
      <span className="goal__actions">
        <button type="button" className={`icon-link${editing ? " icon-link--on" : ""}`} disabled={busy} aria-pressed={editing} aria-label={`Edit "${g.title}"`} onClick={() => setEditing((e) => !e)}>
          <Pencil size={14} aria-hidden="true" />
        </button>
        <button type="button" className="icon-link" disabled={busy} aria-label={`Remove "${g.title}"`} onClick={() => undoable({ text: `Removed "${g.title}"`, run: onRemove, hide: () => setGone(true), restore: () => setGone(false) })}>
          <Trash2 size={14} aria-hidden="true" />
        </button>
      </span>
      {editing && <EditGoal goal={g} busy={busy} onSave={(c) => { onChange(c); setEditing(false); }} onCancel={() => setEditing(false)} />}
    </li>
  );
}

/** 12.52: a goal's words, target, unit and notes. One SETSTRA keeps in step is changed there (only its notes and category
 *  here); one from the gym page's lift goals keeps its title from them, but its target can change here. */
function EditGoal({ goal: g, busy, onSave, onCancel }: { goal: YearGoal; busy: boolean; onSave: (c: Partial<YearGoal>) => void; onCancel: () => void }) {
  const [title, setTitle] = useState(g.title);
  const [target, setTarget] = useState(g.target == null ? "" : String(g.target));
  const [unit, setUnit] = useState(g.unit ?? "");
  const [notes, setNotes] = useState(g.notes ?? "");
  const [category, setCategory] = useState<GoalCategory>(g.category ?? "personal");
  const own = !g.from_app;
  const canTarget = g.kind !== "done" && g.from_app !== "setstra";
  const targetOk = !canTarget || Number(target) > 0;
  function save(e: FormEvent) {
    e.preventDefault();
    if (!title.trim() || !targetOk) return;
    const c: Partial<YearGoal> = {};
    if (own && title.trim() !== g.title) c.title = title.trim();
    if (canTarget && Number(target) !== g.target) c.target = Number(target);
    if (own && g.kind === "count" && unit.trim() !== (g.unit ?? "")) c.unit = unit.trim();
    if (notes.trim() !== (g.notes ?? "")) c.notes = notes.trim();
    if (category !== (g.category ?? "personal")) c.category = category;
    if (Object.keys(c).length) onSave(c); else onCancel();
  }
  return (
    <form className="goals__form goal__edit" onSubmit={save} aria-label={`Edit "${g.title}"`}>
      {own ? <input className="field" value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} aria-label="Goal" />
        : <p className="muted" style={{ margin: 0, fontSize: 13 }}>{g.from_app === "setstra" ? "Set in My SETSTRA: change its weight or day there." : "From the gym page's lift goals: a new target changes it there too."}</p>}
      {(canTarget || (own && g.kind === "count")) && (
        <div className="row" style={{ gap: 6, alignItems: "center", flexWrap: "wrap" }}>
          {canTarget && g.kind === "mood_avg" ? <MoodTarget value={target} onChange={setTarget} />
            : canTarget && <input className="field" style={{ flex: "1 1 100px", minWidth: 0 }} type="number" inputMode="decimal" min="0" step="any" value={target} onChange={(e) => setTarget(e.target.value)} placeholder="Target" aria-label="Target" />}
          {own && g.kind === "count" ? <input className="field" style={{ flex: "1 1 100px", minWidth: 0 }} value={unit} maxLength={20} onChange={(e) => setUnit(e.target.value)} placeholder="Unit, e.g. books" aria-label="Unit" />
            : g.unit ? <span className="muted" style={{ fontSize: 14 }}>{g.unit}</span> : null}
        </div>
      )}
      <select className="field" value={category} onChange={(e) => setCategory(e.target.value as GoalCategory)} aria-label="Category">
        {(Object.keys(CATEGORY_LABEL) as GoalCategory[]).map((c) => <option key={c} value={c}>{CATEGORY_LABEL[c]}</option>)}
      </select>
      <textarea className="field" rows={2} value={notes} maxLength={1000} onChange={(e) => setNotes(e.target.value)} placeholder="Notes" aria-label="Notes" />
      <div className="row" style={{ gap: 6 }}>
        <button type="submit" className="button button--small button--primary" disabled={busy || !title.trim() || !targetOk}>Save</button>
        <button type="button" className="button button--small" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}

/** A mood goal's target, picked in Apple's words. */
function MoodTarget({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <select className="field" value={MOODS.some((m) => String(m.at) === value) ? value : ""} onChange={(e) => onChange(e.target.value)} aria-label="Target">
      <option value="" disabled>Which mood, on average?</option>
      {MOODS.map((m) => <option key={m.at} value={String(m.at)}>{m.label}{m.label === "Very pleasant" ? "" : " or better"}</option>)}
    </select>
  );
}

/** "How it's tracked": a fixed way ("running_km"), a saved way SirisAI made up ("measure:<id>"), or the new one it just
 *  suggested ("new"). */
type Tracking = GoalKind | `measure:${string}` | "new";

function NewGoal({ year, busy, measures, onAdd, onCancel }: { year: number; busy: boolean; measures: Measure[]; onAdd: (g: NewGoalInput) => void; onCancel?: () => void }) {
  const [title, setTitle] = useState("");
  const [tracking, setTracking] = useState<Tracking>("done");
  const [target, setTarget] = useState("");
  const [unit, setUnit] = useState("");
  const [exercise, setExercise] = useState("");
  const [category, setCategory] = useState<GoalCategory | "">("");  // "": SirisOS guesses from the goal
  // 12.48: SirisAI's suggestion for how to track it, and a new way it made up, offered in the list until the goal's added.
  const [suggestion, setSuggestion] = useState<GoalSuggestion | null>(null);
  const [fresh, setFresh] = useState<MeasureSpec | null>(null);
  const [asking, setAsking] = useState(false);
  const [askProblem, setAskProblem] = useState<string | null>(null);
  const [askedFor, setAskedFor] = useState("");
  // What the person picks themselves wins: a suggestion asked for on its own (leaving the title) doesn't overwrite it.
  const chosen = useRef(false);
  const kind: GoalKind = tracking === "new" || tracking.startsWith("measure:") ? "measure" : (tracking as GoalKind);
  // A lift goal (8.7) counts the best estimated 1RM of one of SETSTRA's exercises this year.
  const lifts = useResource("gym", () => gym.get(), { staleMs: 60_000, enabled: kind === "lift" });
  const needsTarget = kind !== "done";
  const measureUnit = tracking === "new" ? fresh?.unit : tracking.startsWith("measure:") ? measures.find((m) => `measure:${m.id}` === tracking)?.unit : undefined;

  async function ask(auto = false) {
    const words = title.trim();
    if (!words || asking) return;
    setAsking(true);
    setAskProblem(null);
    try {
      const s = await goals.suggest(words);
      setSuggestion(s);
      setAskedFor(words);
      setFresh(s.new_measure);
      if (auto && chosen.current) return;
      setTracking(s.kind === "measure" ? (s.new_measure ? "new" : `measure:${s.measure}`) : s.kind);
      if (s.target != null) setTarget(String(s.target));
      if (s.kind === "count") setUnit(s.unit);
      setCategory(s.category);
    } catch (e) {
      setAskProblem(e instanceof Error ? e.message : "SirisAI couldn't suggest one.");
    } finally {
      setAsking(false);
    }
  }

  function submit(e: FormEvent) {
    e.preventDefault();
    if (!title.trim() || (needsTarget && !(Number(target) > 0)) || (kind === "lift" && !exercise)) return;
    const how = tracking === "new" && fresh ? { new_measure: fresh } : tracking.startsWith("measure:") ? { measure: tracking.slice(8) } : {};
    onAdd({ title: title.trim(), kind, target: needsTarget ? Number(target) : null, ...(kind === "count" && unit.trim() ? { unit: unit.trim() } : {}),
      ...(kind === "lift" ? { exercise } : {}), ...(category ? { category } : {}), ...how });
    // 12.36: ready for the next one (setting a year's goals is usually several at once).
    setTitle(""); setTarget(""); setUnit(""); setCategory(""); setSuggestion(null); setFresh(null); setTracking("done"); setAskedFor(""); chosen.current = false;
  }
  const described = suggestion && (suggestion.kind === "measure"
    ? (suggestion.new_measure?.label ?? measures.find((m) => m.id === suggestion.measure)?.label ?? "")
    : KIND_LABEL[suggestion.kind]);
  return (
    <form className="goals__form" onSubmit={submit} aria-label={`New goal for ${year}`}>
      <div className="row" style={{ gap: 6 }}>
        <input className="field" style={{ flex: 1, minWidth: 0 }} value={title} onChange={(e) => setTitle(e.target.value)}
          onBlur={() => { if (title.trim().split(/\s+/).length >= 3 && title.trim() !== askedFor && !suggestion) void ask(true); }}
          placeholder="e.g. Run 1,000 km, Read 12 books, Save $10k" aria-label="Goal" />
        <button type="button" className="button button--small" disabled={!title.trim() || asking} onClick={() => void ask()}
          aria-label="Ask SirisAI how to track it" title="SirisAI suggests how to track it, a target and a category">
          <SirisStar size={14} aria-hidden="true" /> {asking ? "Asking…" : "Suggest"}
        </button>
      </div>
      {suggestion && described && (
        <p className="goals__suggestion" role="status">
          {suggestion.by === "sirisai" ? <SirisStar size={13} aria-hidden="true" /> : <Sparkles size={13} aria-hidden="true" />} {suggestion.by === "sirisai" ? "SirisAI suggests" : "Suggested"}: {described}
          {suggestion.target != null && <> · {MOODS.find((x) => suggestion.kind === "mood_avg" && x.at === suggestion.target)?.label ?? num(suggestion.target)}{suggestion.unit ? ` ${suggestion.unit}` : ""}</>}
          {" · "}{CATEGORY_LABEL[suggestion.category]}
          {suggestion.new_measure && <span className="muted"> (a new way to track, added to the list)</span>}
          {suggestion.why && <span className="muted"> {suggestion.why}</span>}
        </p>
      )}
      {askProblem && <p className="tone-critical" role="alert" style={{ margin: 0, fontSize: 13 }}>{askProblem}</p>}
      <select className="field" value={tracking} onChange={(e) => { chosen.current = true; setTracking(e.target.value as Tracking); }} aria-label="How it's tracked">
        {FIXED_KINDS.map((k) => <option key={k} value={k}>{KIND_LABEL[k]}</option>)}
        {measures.map((m) => <option key={m.id} value={`measure:${m.id}`}>{m.label}</option>)}
        {fresh && <option value="new">New: {fresh.label}</option>}
      </select>
      <select className="field" value={category} onChange={(e) => { chosen.current = true; setCategory(e.target.value as GoalCategory | ""); }} aria-label="Category">
        <option value="">Category: let SirisOS pick</option>
        {(Object.keys(CATEGORY_LABEL) as GoalCategory[]).map((c) => <option key={c} value={c}>{CATEGORY_LABEL[c]}</option>)}
      </select>
      {needsTarget && (
        <div className="row" style={{ gap: 6, alignItems: "center" }}>
          {kind === "mood_avg" ? <MoodTarget value={target} onChange={(v) => { chosen.current = true; setTarget(v); }} />
            : <input className="field" type="number" inputMode="decimal" min="0" step="any" value={target} onChange={(e) => { chosen.current = true; setTarget(e.target.value); }} placeholder="Target" aria-label="Target" />}
          {kind === "count" && <input className="field" value={unit} onChange={(e) => setUnit(e.target.value)} placeholder="Unit, e.g. books" aria-label="Unit" />}
          {measureUnit && <span className="muted" style={{ fontSize: 14, whiteSpace: "nowrap" }}>{measureUnit}</span>}
        </div>
      )}
      {kind === "lift" && (
        <select className="field" value={exercise} onChange={(e) => setExercise(e.target.value)} aria-label="Which lift">
          <option value="">Which lift?</option>
          {(lifts.data?.exercises ?? []).filter((x) => x.kind === "weight").map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
        </select>
      )}
      <div className="row" style={{ gap: 6 }}>
        <button type="submit" className="button button--small button--primary" disabled={busy || !title.trim() || (needsTarget && !(Number(target) > 0)) || (kind === "lift" && !exercise)}>Add goal</button>
        {onCancel && <button type="button" className="button button--small" onClick={onCancel}>Cancel</button>}
      </div>
    </form>
  );
}
