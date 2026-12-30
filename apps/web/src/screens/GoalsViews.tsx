import { useDoneRing } from "../components/DoneRing";
import { useState } from "react";
import { BarChart3, CircleDot, List } from "lucide-react";
import { isAverage, moodFigure, type CategorySummary, type YearGoal } from "../api/goals";

/** 12.50: the year's goals can be shown as a list (to change them), rings or a pace chart. Kept per browser. */
export type GoalsView = "list" | "rings" | "pace";
const KEY = "sirisos.goals.view";
export const VIEWS: { id: GoalsView; label: string; icon: typeof List }[] = [
  { id: "list", label: "List", icon: List },
  { id: "rings", label: "Rings", icon: CircleDot },
  { id: "pace", label: "Pace", icon: BarChart3 },
];

export function useGoalsView(): [GoalsView, (v: GoalsView) => void] {
  const saved = (typeof localStorage !== "undefined" ? localStorage.getItem(KEY) : null) as GoalsView | null;
  const [view, setView] = useState<GoalsView>(VIEWS.some((v) => v.id === saved) ? saved! : "list");
  return [view, (v) => { setView(v); try { localStorage.setItem(KEY, v); } catch { /* private mode */ } }];
}

export function ViewSwitch({ view, onChange }: { view: GoalsView; onChange: (v: GoalsView) => void }) {
  return (
    <div className="goals__views" role="radiogroup" aria-label="Show goals as">
      {VIEWS.map(({ id, label, icon: Icon }) => (
        <button key={id} type="button" role="radio" aria-checked={view === id} className={view === id ? "goals__view goals__view--on" : "goals__view"}
          onClick={() => onChange(id)} title={label}>
          <Icon size={13} aria-hidden="true" /><span>{label}</span>
        </button>
      ))}
    </div>
  );
}

const TONE: Record<YearGoal["state"], string> = { done: "good", on_track: "good", behind: "warning", open: "open", unknown: "open" };
const pct = (g: YearGoal) => Math.max(0, Math.min(100, g.percent ?? (g.done ? 100 : 0)));
const num = (v: number) => (Number.isInteger(v) ? v.toLocaleString() : v.toLocaleString(undefined, { maximumFractionDigits: 1 }));

/** "4.6 of 5 days a week", "Done", "Not yet". */
export function figure(g: Pick<YearGoal, "kind" | "target" | "unit" | "value" | "state" | "done" | "starts" | "value_word" | "target_word">): string {
  if (g.starts) return `Starts ${new Date(`${g.starts}T12:00:00`).toLocaleDateString("en-AU", { day: "numeric", month: "short" })}`;  // 12.53
  if (g.target == null || g.kind === "done") return g.done || g.state === "done" ? "Done" : "Not yet";
  const mood = moodFigure(g);
  if (mood) return mood;
  return `${num(g.value ?? 0)} of ${num(g.target)}${g.unit ? ` ${g.unit}` : ""}`;
}

function Ring({ value, tone, size = 64, stroke = 7, children }: { value: number; tone: string; size?: number; stroke?: number; children?: React.ReactNode }) {
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const done = useDoneRing(tone === "good");
  return (
    <span className={`goal-ring goal-ring--${tone}`} style={{ width: size, height: size }}>
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} aria-hidden="true">
        <circle cx={size / 2} cy={size / 2} r={r} className="goal-ring__track" strokeWidth={stroke} />{done.gradient}
        <circle cx={size / 2} cy={size / 2} r={r} className="goal-ring__fill" strokeWidth={stroke} style={done.stroke}
          strokeDasharray={`${(c * value) / 100} ${c}`} transform={`rotate(-90 ${size / 2} ${size / 2})`} />
      </svg>
      <span className="goal-ring__inner">{children}</span>
    </span>
  );
}

/** The whole year at a glance: one ring split into done, on track, behind and not yet. */
function Overview({ list, through }: { list: YearGoal[]; through: number }) {
  const count = (s: string[]) => list.filter((g) => s.includes(g.state)).length;
  const parts = [
    { label: "Done", n: count(["done"]), tone: "good" },
    { label: "On track", n: count(["on_track"]), tone: "accent" },
    { label: "Behind", n: count(["behind"]), tone: "warning" },
    { label: "Not yet", n: count(["open", "unknown"]), tone: "open" },
  ];
  const size = 92, stroke = 11, r = (size - stroke) / 2, c = 2 * Math.PI * r;
  const done = useDoneRing(true);
  let at = 0;
  return (
    <div className="goals__overview">
      <span className="goal-ring" style={{ width: size, height: size }}>
        <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} role="img"
          aria-label={parts.map((p) => `${p.n} ${p.label.toLowerCase()}`).join(", ")}>
          <circle cx={size / 2} cy={size / 2} r={r} className="goal-ring__track" strokeWidth={stroke} />{done.gradient}
          {parts.filter((p) => p.n > 0).map((p) => {
            const len = (c * p.n) / list.length;
            const seg = <circle key={p.label} cx={size / 2} cy={size / 2} r={r} strokeWidth={stroke} fill="none"
              className={`goal-seg goal-seg--${p.tone}`} style={p.tone === "good" ? done.stroke : undefined} strokeDasharray={`${Math.max(len - 2, 1)} ${c}`} strokeDashoffset={-at}
              transform={`rotate(-90 ${size / 2} ${size / 2})`} />;
            at += len;
            return seg;
          })}
        </svg>
        <span className="goal-ring__inner"><strong>{count(["done"])}</strong><small>of {list.length}</small></span>
      </span>
      <ul className="goals__legend">
        {parts.map((p) => <li key={p.label}><i className={`goal-dot goal-dot--${p.tone}`} />{p.label}<strong>{p.n}</strong></li>)}
        {through > 0 && <li className="muted">{through >= 100 ? "The year's over" : `${through}% of the year gone`}</li>}
      </ul>
    </div>
  );
}

/** Rings: each goal as a ring, grouped by category, with the year's overview on top. */
export function GoalRings({ groups, through }: { groups: { summary: CategorySummary; items: YearGoal[] }[]; through: number }) {
  const all = groups.flatMap((g) => g.items);
  return (
    <div className="goals__visual">
      <Overview list={all} through={through} />
      {groups.map(({ summary, items }) => (
        <section key={summary.id} className="goals__group" aria-label={`${summary.label} goals`}>
          <h3 className="goals__group-head"><span>{summary.label}</span><span className="muted">{summary.done} of {summary.goals} done</span></h3>
          <ul className="goals__rings">
            {items.map((g) => (
              <li key={g.id} className={`goal-tile goal-tile--${TONE[g.state]}`}>
                <Ring value={pct(g)} tone={TONE[g.state]}>
                  {g.state === "done" ? <span aria-hidden="true">✓</span> : g.starts ? <strong>–</strong> : <strong>{Math.round(pct(g))}%</strong>}
                </Ring>
                <span className="goal-tile__title">{g.title}</span>
                <span className="goal-tile__figure">{figure(g)}</span>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}

/** What a goal is measured against: how much of the year has gone, or all of it for an average (an average is on
 *  track when it's at its target, however early in the year). */
const aimOf = (g: YearGoal, through: number) => (isAverage(g) ? 100 : through);

/** Pace: each goal as a bar against a line for how much of the year has gone, so ahead and behind show at a glance. */
export function GoalPace({ list, through }: { list: YearGoal[]; through: number }) {
  const sorted = [...list].sort((a, b) => (pct(a) - aimOf(a, through)) - (pct(b) - aimOf(b, through)));
  return (
    <div className="goals__visual">
      <div className="goals__pace" style={{ ["--through" as string]: `${through}%` }}>
        <div className="pace-row pace-row--head" aria-hidden="true">
          <span />
          <div className="pace-row__now"><span style={{ left: `${Math.min(Math.max(through, 8), 92)}%` }}>Today · {through}%</span></div>
          <span />
        </div>
        {sorted.map((g) => {
          const ahead = Math.round(pct(g) - aimOf(g, through));
          return (
            <div key={g.id} className={`pace-row pace-row--${TONE[g.state]}`}>
              <div className="pace-row__label">
                <span className="pace-row__title">{g.title}</span>
                <span className="pace-row__figure">{figure(g)}</span>
              </div>
              <div className="pace-row__track" role="img" aria-label={`${Math.round(pct(g))}% there, ${ahead >= 0 ? `${ahead} points ahead of` : `${-ahead} points behind`} the year`}>
                <div className="pace-row__fill" style={{ width: `${pct(g)}%` }} />
              </div>
              <span className="pace-row__delta">{g.starts ? "–" : g.state === "done" ? "Done" : ahead >= 0 ? `+${ahead}` : `${ahead}`}</span>
            </div>
          );
        })}
      </div>
      <p className="muted" style={{ margin: 0, fontSize: 12 }}>The line is how much of the year has gone: a bar past it is ahead, short of it behind. Weekly averages are on track when their average is.</p>
    </div>
  );
}
