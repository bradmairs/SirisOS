import { useState, type FormEvent } from "react";
import { undoable } from "../components/Undo";
import { Check, ChevronLeft, ChevronRight, Minus, Plus, Sparkles, Target, Trash2 } from "lucide-react";
import { refreshResource, useResource } from "../api/resource";
import { gym } from "../api/gym";
import { CATEGORY_LABEL, goals, KIND_LABEL, type CategorySummary, type GoalCategory, type GoalKind, type NewGoalInput, type YearGoal } from "../api/goals";
import { Glass } from "../components/Glass";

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
    <Glass as="section" data-feature-skip className="widget goals" style={{ minHeight: 0 }} aria-label={`${year} goals`}>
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
          {year === thisYear && <p className="muted" style={{ margin: 0, fontSize: 13 }}>{data!.through_year}% of the way through {year}.</p>}
          {groups(list, data?.categories).map(({ summary, items }) => (
            <section key={summary.id} className="goals__group" aria-label={`${summary.label} goals`}>
              <h3 className="goals__group-head">
                <span>{summary.label}</span>
                <span className="muted">{summary.done} of {summary.goals} done{summary.behind ? <> · <span className="tone-warning">{summary.behind} behind</span></> : null}</span>
              </h3>
              <ul className="items goals__list">
                {items.map((g) => <GoalRow key={g.id} goal={g} busy={busy} through={year === thisYear ? data!.through_year : 100}
                  onChange={(c) => run(() => goals.change(year, g.id, c))} onRemove={() => run(() => goals.remove(year, g.id))} />)}
              </ul>
            </section>
          ))}
        </>
      )}
      {(data?.later?.length ?? 0) > 0 && (
        <div className="goals__later" aria-label="Later goals from SETSTRA">
          <p className="muted" style={{ margin: 0, fontSize: 13 }}>Gym goals due after {year}:</p>
          <ul className="items">
            {data!.later!.map((l) => (
              <li key={`${l.year}:${l.id}`} className="item">
                <span className="item__text"><span className="item__title">{l.title}</span>
                  <span className="item__subtitle">{l.by ? `by ${dueDay(l.by)} ${l.by.slice(0, 4)}` : l.year}</span></span>
                <button type="button" className="chip chip--button" onClick={() => setYear(l.year)} aria-label={`Open the ${l.year} goals`}>{l.year} goals</button>
              </li>
            ))}
          </ul>
        </div>
      )}
      {showForm ? <NewGoal year={year} busy={busy} onAdd={(g) => run(async () => { await goals.add(year, g); setAdding(false); })} onCancel={list.length ? () => setAdding(false) : undefined} />
        : <button type="button" className="button button--small" style={{ alignSelf: "flex-start" }} onClick={() => setAdding(true)}><Plus size={14} aria-hidden="true" /> Add a goal</button>}
      {data?.setting_due && list.length > 0 && (
        <div className="goals__ask">
          <p style={{ margin: 0 }}><Sparkles size={14} aria-hidden="true" /> Got everything you want for {year}? Say so and SirisAI stops asking.</p>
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
    <div className="goals__ask" aria-label={`Review of ${year}`}>
      <p style={{ margin: 0 }}><Sparkles size={14} aria-hidden="true" /> {items.length ? `${done} of ${items.length} done in ${year}.` : `No goals were set for ${year}.`}
        {open.length ? ` Carry the rest into ${year + 1}?` : ""}</p>
      {open.length > 0 && (
        <ul className="items" aria-label="Not finished">
          {open.map((g) => (
            <li key={g.id} className="item">
              <label className="row" style={{ gap: 8, alignItems: "center" }}>
                <input type="checkbox" checked={carry.includes(g.id)} onChange={() => setCarry((c) => (c.includes(g.id) ? c.filter((x) => x !== g.id) : [...c, g.id]))} />
                {g.title}{g.percent != null ? <span className="muted"> · {g.percent}%</span> : null}
              </label>
            </li>
          ))}
        </ul>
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

function GoalRow({ goal: g, busy, through, onChange, onRemove }: {
  goal: YearGoal; busy: boolean; through: number; onChange: (c: Partial<YearGoal>) => void; onRemove: () => void;
}) {
  const [gone, setGone] = useState(false);  // 11.15: removed, waiting on Undo
  const state = STATE[g.state];
  const amount = g.kind === "done" ? null : `${g.value == null ? "–" : num(g.value)} of ${num(g.target ?? 0)}${g.unit ? ` ${g.unit}` : ""}`;
  if (gone) return null;
  return (
    <li className="item goal">
      {g.kind === "done" ? (
        <button type="button" className={`icon-link goal__check ${g.done ? "goal__check--on" : ""}`} disabled={busy} aria-pressed={g.done}
          aria-label={g.done ? `Mark "${g.title}" not done` : `Mark "${g.title}" done`} onClick={() => onChange({ done: !g.done })}>
          <Check size={15} aria-hidden="true" />
        </button>
      ) : <Target size={16} className="muted" aria-hidden="true" />}
      <span className="item__text">
        <div className="item__title">{g.title}</div>
        <div className="item__subtitle">
          <span className={state.tone}>{state.label}</span>
          {amount && <> · {amount}</>}
          {g.by && <> · by {dueDay(g.by)}</>}
          {g.from_app === "setstra" && <> · <span title="Set in My SETSTRA: change it there">from SETSTRA</span></>}
          {g.from_app === "gym" && <> · <span title="Set in Lift goals on the gym page: change it there">from the gym page</span></>}
          {" · "}
          <select className="goal__category" value={g.category ?? "personal"} disabled={busy} aria-label={`Category for "${g.title}"`}
            onChange={(e) => onChange({ category: e.target.value as GoalCategory })}>
            {(Object.keys(CATEGORY_LABEL) as GoalCategory[]).map((c) => <option key={c} value={c}>{CATEGORY_LABEL[c]}</option>)}
          </select>
        </div>
        {g.kind !== "done" && g.percent != null && (
          <div className="goal__bar" role="img" aria-label={`${g.percent}% there`}>
            <span className={`goal__fill goal__fill--${g.state}`} style={{ width: `${g.percent}%` }} />
            {through < 100 && <span className="goal__mark" style={{ left: `${through}%` }} title="Where you'd be at an even pace" />}
          </div>
        )}
      </span>
      {g.kind === "count" && (
        <span className="row" style={{ gap: 2 }}>
          <button type="button" className="icon-link" disabled={busy || g.progress <= 0} aria-label={`One less for "${g.title}"`} onClick={() => onChange({ progress: Math.max(0, g.progress - 1) })}><Minus size={15} aria-hidden="true" /></button>
          <button type="button" className="icon-link" disabled={busy} aria-label={`One more for "${g.title}"`} onClick={() => onChange({ progress: g.progress + 1 })}><Plus size={15} aria-hidden="true" /></button>
        </span>
      )}
      <button type="button" className="icon-link" disabled={busy} aria-label={`Remove "${g.title}"`} onClick={() => undoable({ text: `Removed "${g.title}"`, run: onRemove, hide: () => setGone(true), restore: () => setGone(false) })}>
        <Trash2 size={14} aria-hidden="true" />
      </button>
    </li>
  );
}

function NewGoal({ year, busy, onAdd, onCancel }: { year: number; busy: boolean; onAdd: (g: NewGoalInput) => void; onCancel?: () => void }) {
  const [title, setTitle] = useState("");
  const [kind, setKind] = useState<GoalKind>("done");
  const [target, setTarget] = useState("");
  const [unit, setUnit] = useState("");
  const [exercise, setExercise] = useState("");
  const [category, setCategory] = useState<GoalCategory | "">("");  // "": SirisOS guesses from the goal
  // A lift goal (8.7) counts the best estimated 1RM of one of SETSTRA's exercises this year.
  const lifts = useResource("gym", () => gym.get(), { staleMs: 60_000, enabled: kind === "lift" });
  const needsTarget = kind !== "done";
  function submit(e: FormEvent) {
    e.preventDefault();
    if (!title.trim() || (needsTarget && !(Number(target) > 0)) || (kind === "lift" && !exercise)) return;
    onAdd({ title: title.trim(), kind, target: needsTarget ? Number(target) : null, ...(kind === "count" && unit.trim() ? { unit: unit.trim() } : {}), ...(kind === "lift" ? { exercise } : {}), ...(category ? { category } : {}) });
    // 12.36: ready for the next one (setting a year's goals is usually several at once).
    setTitle(""); setTarget(""); setUnit(""); setCategory("");
  }
  return (
    <form className="goals__form" onSubmit={submit} aria-label={`New goal for ${year}`}>
      <input className="field" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="e.g. Run 1,000 km, Read 12 books, Save $10k" aria-label="Goal" />
      <select className="field" value={kind} onChange={(e) => setKind(e.target.value as GoalKind)} aria-label="How it's tracked">
        {(Object.keys(KIND_LABEL) as GoalKind[]).map((k) => <option key={k} value={k}>{KIND_LABEL[k]}</option>)}
      </select>
      <select className="field" value={category} onChange={(e) => setCategory(e.target.value as GoalCategory | "")} aria-label="Category">
        <option value="">Category: let SirisOS pick</option>
        {(Object.keys(CATEGORY_LABEL) as GoalCategory[]).map((c) => <option key={c} value={c}>{CATEGORY_LABEL[c]}</option>)}
      </select>
      {needsTarget && (
        <div className="row" style={{ gap: 6 }}>
          <input className="field" type="number" inputMode="decimal" min="0" step="any" value={target} onChange={(e) => setTarget(e.target.value)} placeholder="Target" aria-label="Target" />
          {kind === "count" && <input className="field" value={unit} onChange={(e) => setUnit(e.target.value)} placeholder="Unit, e.g. books" aria-label="Unit" />}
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
