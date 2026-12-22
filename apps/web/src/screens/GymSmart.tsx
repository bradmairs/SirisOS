import { List } from "../components/List";
import { useState, type FormEvent } from "react";
import { Activity, CalendarX, Footprints, Goal, Scale, Snowflake, TrendingUp } from "lucide-react";
import { refreshResource, useResource } from "../api/resource";
import { gym, type Exercise, type GymSmart } from "../api/gym";
import { Glass } from "../components/Glass";
import { fmtDay } from "./GymShared";

/** SETSTRA 12.15 on the Today page: a missed workout, yesterday's soreness, plateaus, weak spots, lift goals and the
 * week with running. Each shows only when it has something. */

const card = { minHeight: 0 } as const;
const message = (e: unknown, fallback: string) => (e instanceof Error ? e.message : fallback);
const day = (iso: string) => new Date(`${iso}T12:00`).toLocaleDateString(undefined, { weekday: "long" });

export function GymSmartCards({ exercises, onChange, part = "all" }: { exercises: Exercise[]; onChange?: () => void; part?: "prompts" | "insights" | "all" }) {
  const prompts = part !== "insights";
  const insights = part !== "prompts";
  const res = useResource<GymSmart>("gym:smart", () => gym.smart(), { staleMs: 5 * 60_000 });
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const d = res.data;
  if (!d || !d.plateaus || !Array.isArray(d.weak_spots) || !Array.isArray(d.goals)) return null;  // an older SirisOS answers something else
  async function run(fn: () => Promise<unknown>, said?: string) {
    setError(null);
    try {
      const out = await fn();
      const text = (out as { text?: string } | null)?.text;
      setNote(text ?? said ?? null);
      refreshResource("gym:smart");
      onChange?.();
    } catch (e) {
      setError(message(e, "That didn't save."));
    }
  }
  return (
    <>
      {note && <p className="tone-good" role="status" style={{ margin: 0 }}>{note}</p>}
      {error && <div className="error-banner" role="alert">{error}</div>}
      {prompts && d.missed && (
        <Glass as="section" className="widget smart-card" style={card} aria-label="Missed a workout">
          <header className="widget__head"><CalendarX aria-hidden="true" /><span>Missed a workout?</span></header>
          <p style={{ margin: 0 }}>{d.missed.text}</p>
          <p className="muted" style={{ margin: 0, fontSize: 13 }}>{d.missed.impact}</p>
          <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
            <button type="button" className="button button--small button--primary" onClick={() => void run(() => gym.missed("today"))}>Do it today</button>
            <button type="button" className="button button--small" onClick={() => void run(() => gym.missed("shift"))}>Move the week back a day</button>
            <button type="button" className="button button--small button--quiet" onClick={() => void run(() => gym.missed("skip"))}>Skip it</button>
          </div>
        </Glass>
      )}
      {prompts && d.soreness && <SorenessCard due={d.soreness} onDone={(t) => { setNote(t); refreshResource("gym:smart"); }} />}
      {insights && d.plateaus.offers.map((o) => (
        <Glass key={o.exercise} as="section" data-feature-skip className="widget smart-card" style={card} aria-label={`${o.name} has stalled`}>
          <header className="widget__head"><TrendingUp aria-hidden="true" /><span>Plateau breaker</span></header>
          <p style={{ margin: 0 }}>{o.text}</p>
          <div className="row" style={{ gap: 6 }}>
            <button type="button" className="button button--small button--primary" onClick={() => void run(() => gym.breaker(o.exercise), `Trying it: ${o.change.text} for ${o.name}.`)}>Try it</button>
            <button type="button" className="button button--small" onClick={() => void run(() => gym.breaker(o.exercise, true), "OK, not now.")}>Not now</button>
          </div>
        </Glass>
      ))}
      {/* 12.68: tried here or in My SETSTRA, it's the same one. */}
      {insights && d.plateaus.trying.map((p) => <p key={p.exercise} className="muted" style={{ margin: 0 }}>Plateau breaker for {p.name ?? p.exercise}, until {fmtDay(p.until)}: {p.change.text}.</p>)}
      {insights && d.plateaus.finished.map((f) => <p key={f.exercise} className="muted" role="status" style={{ margin: 0 }}>{f.text}</p>)}
      {prompts && d.running && (d.running.clashes.length > 0 || d.running.heavy) && (
        <Glass as="section" className="widget smart-card" style={card} aria-label="Gym and running">
          <header className="widget__head"><Footprints aria-hidden="true" /><span>Gym and running</span></header>
          <p className="muted" style={{ margin: 0, fontSize: 13 }}>{d.running.text}</p>
          {d.running.clashes.map((c) => (
            <div key={c.date} style={{ display: "grid", gap: 6 }}>
              <p style={{ margin: 0 }}>{c.text}</p>
              {c.move_to && <button type="button" className="button button--small" style={{ justifySelf: "start" }}
                onClick={() => void run(() => gym.moveForRun(c.date, c.move_to!, c.day_index), `Moved ${c.day} to ${day(c.move_to!)}.`)}>Move it to {day(c.move_to)}</button>}
            </div>
          ))}
        </Glass>
      )}
      {insights && d.weak_spots.length > 0 && (
        <Glass as="section" className="widget smart-card" style={card} aria-label="Weak spots">
          <header className="widget__head"><Scale aria-hidden="true" /><span>Weak spots</span></header>
          <List className="items">
            {d.weak_spots.map((w) => (
              <li key={w.id} className="item"><span className="item__text"><span className="item__title">{w.text}</span>
                <span className="item__subtitle">{w.fix ? `Add ${w.fix} to close the gap.` : ""}{w.why ? ` ${w.why}` : ""}</span></span></li>
            ))}
          </List>
        </Glass>
      )}
      {insights && <LiftGoals goals={d.goals} exercises={exercises} onSaved={() => refreshResource("gym:smart")} />}
    </>
  );
}

const LEVELS = [["none", "None"], ["bit", "A bit"], ["very", "Very"]] as const;

function SorenessCard({ due, onDone }: { due: NonNullable<GymSmart["soreness"]>; onDone: (text: string) => void }) {
  const [levels, setLevels] = useState<Record<string, "none" | "bit" | "very">>({});
  const [error, setError] = useState<string | null>(null);
  async function save() {
    try {
      await gym.soreness(levels);
      onDone("Thanks: SETSTRA will give sore muscles more time.");
    } catch (e) {
      setError(message(e, "That didn't save."));
    }
  }
  return (
    <Glass as="section" className="widget smart-card" style={card} aria-label="How sore are you today?">
      <header className="widget__head"><Snowflake aria-hidden="true" /><span>How sore are you today?</span></header>
      <p className="muted" style={{ margin: 0, fontSize: 13 }}>From yesterday's workout.</p>
      {due.muscles.map((m) => (
        <div key={m} className="row" style={{ gap: 6, justifyContent: "space-between", flexWrap: "wrap" }}>
          <span style={{ textTransform: "capitalize" }}>{m}</span>
          <div className="segmented" role="group" aria-label={`${m} soreness`}>
            {LEVELS.map(([v, label]) => (
              <button key={v} type="button" className={`segmented__item${levels[m] === v ? " segmented__item--on" : ""}`} aria-pressed={levels[m] === v}
                onClick={() => setLevels({ ...levels, [m]: v })}>{label}</button>
            ))}
          </div>
        </div>
      ))}
      <button type="button" className="button button--small button--primary" style={{ justifySelf: "start" }} disabled={!Object.keys(levels).length} onClick={() => void save()}>Save</button>
      {error && <div className="error-banner" role="alert">{error}</div>}
    </Glass>
  );
}

function LiftGoals({ goals, exercises, onSaved }: { goals: GymSmart["goals"]; exercises: Exercise[]; onSaved: () => void }) {
  const [adding, setAdding] = useState(false);
  const [ex, setEx] = useState("bench-press");
  const [target, setTarget] = useState("");
  const [by, setBy] = useState("");
  const [measure, setMeasure] = useState("");  // 12.68: "" an estimated 1RM, else the reps it has to be lifted for
  const [error, setError] = useState<string | null>(null);
  const weighted = exercises.filter((e) => e.kind === "weight");
  const plain = (gs: GymSmart["goals"]) => gs.map((g) => ({ exercise: g.exercise, target: g.target, by: g.by, reps: g.reps ?? null }));
  // The list is My SETSTRA's too (12.68), so a change is made to it as it is now, not as this page last saw it.
  const latest = async () => plain((await gym.smart()).goals);
  async function add(e: FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await gym.setLiftGoals([...(await latest()).filter((g) => g.exercise !== ex), { exercise: ex, target: Number(target), by, reps: measure ? Number(measure) : null }]);
      setAdding(false);
      setTarget("");
      onSaved();
    } catch (err) {
      setError(message(err, "That didn't save."));
    }
  }
  async function remove(exercise: string) {
    setError(null);
    try {
      await gym.setLiftGoals((await latest()).filter((g) => g.exercise !== exercise));
    } catch (err) {
      setError(message(err, "That didn't save."));
    }
    onSaved();
  }
  return (
    <Glass as="section" className="widget smart-card" style={card} aria-label="Lift goals">
      <header className="widget__head"><Goal aria-hidden="true" /><span>Lift goals</span></header>
      {goals.length === 0 && !adding && <p className="muted" style={{ margin: 0, fontSize: 13 }}>Set a goal with a date here or in My SETSTRA, and it shows in both, with the pace.</p>}
      <List className="items">
        {goals.map((g) => (
          <li key={g.exercise} className="item" style={{ alignItems: "flex-start" }}>
            <Activity size={16} aria-hidden="true" className={g.state === "behind" ? "tone-warning" : "tone-good"} />
            <span className="item__text"><span className="item__title">{g.text}</span></span>
            <button type="button" className="icon-link" aria-label={`Remove the ${g.name} goal`} onClick={() => void remove(g.exercise)}>×</button>
          </li>
        ))}
      </List>
      {adding ? (
        <form className="row" style={{ gap: 6, flexWrap: "wrap" }} onSubmit={add}>
          <select className="field" value={ex} onChange={(e) => setEx(e.target.value)} aria-label="Lift">
            {weighted.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
          </select>
          <input className="field" type="number" min={1} step={0.5} placeholder="kg" value={target} onChange={(e) => setTarget(e.target.value)} aria-label="Goal (kg)" style={{ width: 90 }} />
          <select className="field" value={measure} onChange={(e) => setMeasure(e.target.value)} aria-label="Measured by">
            <option value="">Estimated 1RM</option><option value="1">True 1RM</option>
            {[2, 3, 4, 5, 6, 8, 10, 12, 15].map((n) => <option key={n} value={n}>For {n} reps</option>)}
          </select>
          <input className="field" type="date" value={by} onChange={(e) => setBy(e.target.value)} aria-label="By" />
          <button type="submit" className="button button--small button--primary" disabled={!target || !by}>Add</button>
          <button type="button" className="button button--small" onClick={() => setAdding(false)}>Cancel</button>
        </form>
      ) : <button type="button" className="chip chip--button" style={{ justifySelf: "start" }} onClick={() => setAdding(true)}>+ A lift goal</button>}
      {error && <div className="error-banner" role="alert">{error}</div>}
    </Glass>
  );
}
