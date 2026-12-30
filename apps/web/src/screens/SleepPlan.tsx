import { useState } from "react";
import { Link } from "react-router-dom";
import { BedDouble, ChevronDown, ChevronUp, Coffee, History, Lightbulb, Moon, Smile, Sunrise } from "lucide-react";
import { ShowMoreToggle } from "../components/ShowMore";
import { health, type Health, type RestedToday, type SleepPlan, type SleepTag, type SleepTags, type TagHistory } from "../api/health";
import { refreshResource, useResource } from "../api/resource";
import { Glass } from "../components/Glass";
import { SeenMark } from "../components/Smart";

// 12.44: the 8-hour sleep plan (SirisAI 4.49). Lights out moves earlier 15 minutes a week once 5 nights are made, a
// caffeine cut-off 8 hours before, the morning "how rested?" tap, and what's costing you sleep. Guidance, not diagnosis.

const card = { minHeight: 0 } as const;
const hm = (h: number | null | undefined) => (h == null ? "–" : `${Math.floor(h)}h ${String(Math.round((h % 1) * 60)).padStart(2, "0")}m`);

/** "22:15" as "10:15 pm". */
export function time12(hhmm: string | null | undefined): string {
  const m = hhmm?.match(/^(\d{1,2}):(\d{2})/);
  if (!m) return hhmm ?? "";
  const h = Number(m[1]);
  return `${((h + 11) % 12) + 1}:${m[2]} ${h < 12 ? "am" : "pm"}`;
}

const minutes = (hhmm: string) => { const [h, m] = hhmm.split(":").map(Number); return h * 60 + m; };

export const RESTED = [
  { rating: 1, label: "Exhausted" }, { rating: 2, label: "Tired" }, { rating: 3, label: "OK" },
  { rating: 4, label: "Rested" }, { rating: 5, label: "Great" },
] as const;

function after() {
  const year = new Date().getFullYear();
  for (const key of ["health", "health:rested", "health:rested-year", `goals:${year}`, `goals:${year + 1}`]) refreshResource(key);
}

/** The five buttons: 1 to 5, each 20%. */
export function RestedButtons({ today, onDone }: { today: number | null; onDone?: (pct: number) => void }) {
  const [busy, setBusy] = useState(false);
  const [picked, setPicked] = useState<number | null>(today);
  const [error, setError] = useState<string | null>(null);
  async function rate(rating: number) {
    setBusy(true); setError(null);
    try {
      const r = await health.rested(rating);
      setPicked(rating);
      onDone?.(r.pct);
      after();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't save that.");
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <div className="row" role="group" aria-label="How rested do you feel?" style={{ gap: 6, flexWrap: "wrap" }}>
        {RESTED.map((r) => (
          <button key={r.rating} type="button" className={`chip chip--button ${picked === r.rating ? "chip--active" : ""}`} disabled={busy}
            aria-pressed={picked === r.rating} onClick={() => void rate(r.rating)}>{r.rating} · {r.label}</button>
        ))}
      </div>
      {error && <p className="error-banner" role="alert" style={{ margin: 0 }}>{error}</p>}
    </>
  );
}

function PlanSettings({ p }: { p: SleepPlan }) {
  const [wake, setWake] = useState(p.wake_set ? p.wake : "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function change(c: Parameters<typeof health.setSleepPlan>[0]) {
    setBusy(true); setError(null);
    try {
      await health.setSleepPlan(c);
      after();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't change the plan.");
    } finally {
      setBusy(false);
    }
  }
  return (
    <details>
      <summary className="muted" style={{ fontSize: 14, cursor: "pointer" }}>Change the plan</summary>
      <div className="stack" style={{ gap: 8, marginTop: 8 }}>
        <label className="row" style={{ gap: 8, alignItems: "center" }}>
          <span style={{ minWidth: 110 }}>Hours asleep</span>
          <select value={p.target_h} disabled={busy} onChange={(e) => void change({ target_h: Number(e.target.value) })} aria-label="Hours asleep">
            {[7, 7.5, 8, 8.5, 9].map((h) => <option key={h} value={h}>{h} hours</option>)}
          </select>
        </label>
        <form className="row" style={{ gap: 8, alignItems: "center" }} onSubmit={(e) => { e.preventDefault(); void change(wake ? { wake } : { clear_wake: true }); }}>
          <span style={{ minWidth: 110 }}>Wake up at</span>
          <input type="time" value={wake} onChange={(e) => setWake(e.target.value)} aria-label="Wake-up time" />
          <button type="submit" className="button button--small button--primary" disabled={busy}>Save</button>
          {p.wake_set && <button type="button" className="button button--small button--ghost" disabled={busy} onClick={() => { setWake(""); void change({ clear_wake: true }); }}>Use my usual</button>}
        </form>
        <p className="muted" style={{ margin: 0, fontSize: 13 }}>
          {p.wake_set ? "Set by you." : `Left blank, the plan uses your usual wake-up (${time12(p.wake)} lately).`}
        </p>
        <button type="button" className="button button--small button--ghost" disabled={busy} onClick={() => void change({ on: false })} style={{ alignSelf: "flex-start" }}>
          Turn the plan off
        </button>
        {error && <p className="error-banner" role="alert" style={{ margin: 0 }}>{error}</p>}
      </div>
    </details>
  );
}

/** Health → Sleep: tonight's lights-out, the step toward the goal, the week and the month. */
export function SleepPlanCard({ h }: { h: Health }) {
  const p = h.sleep_plan;
  const [busy, setBusy] = useState(false);
  if (p === undefined) return null;  // SirisAI older than 4.49
  if (p === null) {
    return (
      <Glass as="section" className="widget" style={card} aria-label="The 8-hour plan">
        <header className="widget__head"><Moon aria-hidden="true" /><span>The 8-hour plan</span></header>
        <p style={{ margin: 0 }}>A fixed lights-out for 8 hours asleep, moved earlier 15 minutes a week so it sticks, with a caffeine cut-off and a nudge at lights out if you're still up.</p>
        <button type="button" className="button button--small button--primary" disabled={busy} style={{ alignSelf: "flex-start" }}
          onClick={async () => { setBusy(true); try { await health.setSleepPlan({ on: true }); after(); } finally { setBusy(false); } }}>Turn it on</button>
      </Glass>
    );
  }
  const left = Math.max(0, p.made_needed - p.week.made);
  const steps = p.at_goal ? 0 : Math.ceil((minutes(p.bed) - minutes(p.goal_bed) + (minutes(p.bed) < minutes(p.goal_bed) ? 1440 : 0)) / p.step_min);
  return (
    <Glass as="section" className="widget" style={card} aria-label="The 8-hour plan">
      <header className="widget__head"><Moon aria-hidden="true" /><span>The {p.target_h}-hour plan</span></header>
      <div className="metrics metrics--compact">
        <div><div className="metric__value">{time12(p.bed)}</div><div className="metric__label">Lights out tonight</div></div>
        <div><div className="metric__value">{time12(p.wake)}</div><div className="metric__label">Wake up</div></div>
        <div><div className="metric__value">{time12(p.caffeine_by)}</div><div className="metric__label">Last coffee</div></div>
      </div>
      <p style={{ margin: 0 }}>{p.text}</p>
      <div className="metrics metrics--compact">
        <div><div className="metric__value">{p.week.made} of {p.week.nights}</div><div className="metric__label">Nights made this week</div></div>
        <div><div className="metric__value">{hm(p.week.average_h)}</div><div className="metric__label">This week's average</div></div>
        <div><div className="metric__value">{hm(p.month.average_h)}</div><div className="metric__label">30-night average</div></div>
        <div><div className="metric__value">{p.month.at_target} of {p.month.nights}</div><div className="metric__label">Nights at {p.target_h} hours</div></div>
      </div>
      {!p.at_goal && (
        <p className="muted" style={{ margin: 0, fontSize: 14 }}>
          {left > 0 ? `${left} more night${left === 1 ? "" : "s"} in bed by ${time12(p.bed)} this week moves it to ${time12(addMin(p.bed, -p.step_min))} next week.`
            : `Made this week: next week it moves to ${time12(addMin(p.bed, -p.step_min))}.`}
          {steps > 1 ? ` ${steps} steps to ${time12(p.goal_bed)}.` : ""}
        </p>
      )}
      {p.gp && <p className="muted" role="note" style={{ margin: 0, fontSize: 14 }}>{p.gp}</p>}
      <PlanSettings p={p} />
    </Glass>
  );
}

function addMin(hhmm: string, delta: number) {
  const t = (minutes(hhmm) + delta + 1440) % 1440;
  return `${String(Math.floor(t / 60)).padStart(2, "0")}:${String(t % 60).padStart(2, "0")}`;
}

/** Health → Sleep: the morning ratings, against the goal. */
export function RestedCard({ h }: { h: Health }) {
  const p = h.sleep_plan;
  // This year's running average, 1 January to 31 December: the same figure the year's goal goes by.
  const y = useResource("health:rested-year", () => health.restedYear(), { staleMs: 5 * 60_000, enabled: Boolean(p) }).data;
  if (!p) return null;
  const r = p.rested;
  return (
    <Glass as="section" className="widget" style={card} aria-label="How rested you feel">
      <header className="widget__head"><Smile aria-hidden="true" /><span>How rested you feel</span></header>
      <div className="metrics metrics--compact">
        <div><div className="metric__value">{y?.average_pct != null ? `${Number(y.average_pct.toFixed(1))}%` : "–"}</div>
          <div className="metric__label">{y ? `${y.year} average` : "Year average"}{y?.mornings ? ` (${y.mornings} morning${y.mornings === 1 ? "" : "s"})` : ""}</div></div>
        <div><div className="metric__value">{r.average_pct != null ? `${Math.round(r.average_pct)}%` : "–"}</div><div className="metric__label">30-day average{r.ratings ? ` (${r.ratings} morning${r.ratings === 1 ? "" : "s"})` : ""}</div></div>
        <div><div className="metric__value">{y ? `${y.goal_pct}%` : "–"}</div><div className="metric__label">Your goal</div></div>
      </div>
      <p className="muted" style={{ margin: 0, fontSize: 14 }}>{r.today != null ? "Today's rating (tap to change):" : "How rested do you feel this morning?"}</p>
      <RestedButtons today={r.today} />
      <YesterdayTags />
    </Glass>
  );
}

/** 12.62: yesterday's tags, as Oura asks each morning. Ticked from Apple Health where it knows (marked), and a tap sets
 * one: SirisAI weighs each against the next night's sleep, readiness and how rested you felt.
 * 12.73: the ones you use most show, and the rest open below. A tag never used goes by itself, and one is offered instead.
 * 12.86.0: last night's own (awake over an hour, how many wake-ups) come first, with a line saying why. */
export function YesterdayTags() {
  return <EveningTags />;
}

/** One evening's tags: yesterday's, or an earlier `date`'s (from Earlier sleep tags). `onChange` runs after each change. */
function EveningTags({ date, onChange }: { date?: string; onChange?: () => void }) {
  const res = useResource<SleepTags>(date ? `health:tags:${date}` : "health:tags", () => health.tags(date), { staleMs: date ? 0 : 60_000, persist: !date });
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const d = res.data;
  if (date && !d) return <p className="muted" style={{ margin: 0, fontSize: 14 }}>{res.error ? "Couldn't load that evening." : "Loading…"}</p>;
  if (!d || d.guest_mode || !d.tags?.length) return null;
  async function run(key: string, change: () => Promise<unknown>, failed: string) {
    setBusy(key); setError(null);
    try { await change(); await res.reload(true); refreshResource("health"); if (date) refreshResource("health:tags"); onChange?.(); }
    catch (e) { setError(e instanceof Error ? e.message : failed); }
    finally { setBusy(null); }
  }
  const flip = (key: string, on: boolean) => run(key, () => health.setTags({ [key]: on }, d!.date), "Couldn't save that.");
  const change = (key: string, action: "add" | "decline") => run(key, () => health.changeTagList(key, action), "Couldn't change your tags.");
  const takeBack = () => run("*", () => health.setTags(Object.fromEntries(d!.tags.filter((t) => t.source === "you").map((t) => [t.key, null])), d!.date), "Couldn't clear those.");
  const night = d.tags.filter((t) => t.night);
  const evening = d.tags.filter((t) => !t.night);
  const front = evening.filter((t) => t.front !== false);
  const rest = evening.filter((t) => t.front === false);
  const shown = open ? [...front, ...rest] : front;
  const ticked = rest.filter((t) => t.on).length;
  const removed = date ? [] : d.removed ?? [];
  const more = rest.length ? `Show ${rest.length} more${ticked ? ` (${ticked} ticked)` : ""}` : "Show removed tags";
  const chips = (tags: SleepTag[], label: string) => (
    <div className="row" role="group" aria-label={label} style={{ gap: 6, flexWrap: "wrap" }}>
      {tags.map((t) => (
        <button key={t.key} type="button" className={`chip chip--button ${t.on ? "chip--active" : ""}`} aria-pressed={t.on} disabled={busy != null}
          title={t.source === "apple_health" ? "From Apple Health: tap to change" : undefined} onClick={() => void flip(t.key, !t.on)}>
          {t.label}{t.source === "apple_health" ? " ·" : ""}
        </button>
      ))}
    </div>
  );
  return (
    <div className="stack" data-tool="evening-tags" style={{ gap: 6 }}>
      {night.length > 0 && (
        <>
          <p className="muted" style={{ margin: 0, fontSize: 14 }}>{date ? "The night that followed" : "Last night"}:{d.night ? ` ${d.night}` : ""}</p>
          {chips(night, date ? "The night's tags" : "Last night's tags")}
        </>
      )}
      <p className="muted" style={{ margin: 0, fontSize: 14 }}>{date ? "That day and evening" : "Yesterday"}:</p>
      {chips(shown, date ? "The evening's tags" : "Yesterday's tags")}
      {open && removed.length > 0 && (
        <>
          <p className="muted" style={{ margin: 0, fontSize: 14 }}>Removed, as you never use them. Tap to put one back:</p>
          <div className="row" role="group" aria-label="Removed tags" style={{ gap: 6, flexWrap: "wrap" }}>
            {removed.map((t) => (
              <button key={t.key} type="button" className="chip chip--button" aria-label={`Put back ${t.label}`} disabled={busy != null}
                onClick={() => void change(t.key, "add")}>+ {t.label}</button>
            ))}
          </div>
        </>
      )}
      <ShowMoreToggle open={open} hidden={rest.length || removed.length} onToggle={() => setOpen((o) => !o)} more={more} />
      {!date && d.suggest && (
        <div className="row" role="group" aria-label="A tag to try" style={{ gap: 6, flexWrap: "wrap", alignItems: "center" }}>
          <span style={{ fontSize: 14 }}>Try {d.suggest.label}?{d.suggest.auto ? " Apple Health fills it in." : ""}</span>
          <button type="button" className="chip chip--button" disabled={busy != null} aria-label={`Add ${d.suggest.label}`} onClick={() => void change(d.suggest!.key, "add")}>Add</button>
          <button type="button" className="chip chip--button" disabled={busy != null} aria-label={`Never suggest ${d.suggest.label}`} onClick={() => void change(d.suggest!.key, "decline")}>No thanks</button>
        </div>
      )}
      {[...night, ...shown].some((t) => t.on && t.source === "apple_health") && <p className="muted" style={{ margin: 0, fontSize: 12 }}>· ticked from Apple Health. Tap any to change it.</p>}
      {date && d.yours && (
        <button type="button" className="chip chip--button" style={{ alignSelf: "flex-start" }} disabled={busy != null} onClick={() => void takeBack()}>Clear my answers for this night</button>
      )}
      {error && <p className="error-banner" role="alert" style={{ margin: 0 }}>{error}</p>}
    </div>
  );
}

const dayName = (iso: string, now: Date) => {
  const on = new Date(`${iso}T12:00:00`);
  return on.toLocaleDateString("en-AU", { weekday: "short", day: "numeric", month: "short", ...(on.getFullYear() !== now.getFullYear() ? { year: "numeric" } : {}) });
};
const PAGE = 14, MOST = 56;

/** Health → Sleep: earlier evenings with their tags and how the night went. Tap one to change its tags: readiness, what
 * affects your sleep and the rest are worked out from them afresh. */
export function EarlierTagsCard({ now }: { now?: Date }) {
  const [open, setOpen] = useState(false);   // folded each time, like Clarity: nothing is fetched until it's opened
  return (
    <Glass as="section" className="widget" style={card} aria-label="Earlier sleep tags">
      <button type="button" className="widget__head mind-fold" aria-expanded={open} onClick={() => setOpen(!open)}>
        <History aria-hidden="true" /><span>Earlier sleep tags</span><ChevronDown size={16} aria-hidden="true" className={open ? "mind-fold__open" : ""} />
      </button>
      {open && <EarlierTags now={now} />}
    </Glass>
  );
}

function EarlierTags({ now = new Date() }: { now?: Date }) {
  const [days, setDays] = useState(PAGE);
  const [until, setUntil] = useState("");
  const [typed, setTyped] = useState("");   // what's in the box, which can be half a date
  const [open, setOpen] = useState<string | null>(null);
  const res = useResource<TagHistory>(`health:tags:history:${until}:${days}`, () => health.tagHistory(days, until || undefined), { staleMs: 60_000, persist: false });
  const [seen, setSeen] = useState<TagHistory | null>(null);
  const d = res.data ?? seen;   // the rows stay while more of them load
  if (res.data && res.data !== seen) setSeen(res.data);
  if (d?.guest_mode) return null;
  const evenings = d?.evenings ?? [];
  const yesterday = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1, 12);
  const last = `${yesterday.getFullYear()}-${String(yesterday.getMonth() + 1).padStart(2, "0")}-${String(yesterday.getDate()).padStart(2, "0")}`;
  const go = (date: string) => {
    setTyped(date);
    if (date && ((d?.first && date < d.first) || date > last)) return;
    setUntil(date); setDays(PAGE); setOpen(date || null);
  };
  return (
    <>
      <p className="muted" style={{ margin: 0, fontSize: 14 }}>Each night by the evening it began. Tap one to change its tags.</p>
      <label className="row" style={{ gap: 8, alignItems: "center", fontSize: 14 }}>
        <span>Go to</span>
        <input type="date" className="field" style={{ width: "auto" }} value={typed} min={d?.first ?? undefined} max={last} onChange={(e) => go(e.target.value)} />
        {until && <button type="button" className="chip chip--button" onClick={() => go("")}>Latest</button>}
      </label>
      {!d && <p className="muted" style={{ margin: 0 }}>{res.error ?? "Loading…"}</p>}
      {d && !evenings.length && <p className="muted" style={{ margin: 0 }}>Nothing that far back.</p>}
      <ul className="stack" style={{ listStyle: "none", margin: 0, padding: 0, gap: 4 }}>
        {evenings.map((e) => {
          const how = [e.sleep_h != null && hm(e.sleep_h), e.readiness != null && `readiness ${e.readiness}${e.without_sleep ? " (without sleep)" : ""}`, e.rested != null && `rested ${e.rested}/5`].filter(Boolean).join(" · ");
          return (
            <li key={e.date} className="stack" style={{ gap: 6 }}>
              <button type="button" className="show-more" style={{ justifyContent: "flex-start", textAlign: "left", width: "100%", gap: 8 }} aria-expanded={open === e.date}
                onClick={() => setOpen((o) => (o === e.date ? null : e.date))}>
                {open === e.date ? <ChevronUp size={14} aria-hidden="true" /> : <ChevronDown size={14} aria-hidden="true" />}
                <span style={{ flex: 1, minWidth: 0 }}>
                  <strong>{dayName(e.date, now)}</strong>{" · "}
                  <span className={e.tags.length ? undefined : "muted"}>{e.tags.length ? e.tags.map((t) => t.label).join(", ") : "No tags"}</span>
                  {how && <span className="muted" style={{ display: "block", fontSize: 13, fontWeight: 400 }}>{how}</span>}
                </span>
              </button>
              {open === e.date && <EveningTags key={e.date} date={e.date} onChange={() => void res.reload(true)} />}
            </li>
          );
        })}
      </ul>
      {evenings.length === days && days < MOST && <ShowMoreToggle open={false} hidden={1} onToggle={() => setDays((n) => n + PAGE)} more="Show 2 more weeks" />}
    </>
  );
}

/** Health → Sleep: how readiness and hours slept line up with how rested you feel (12.62, SirisAI 4.63). */
export function RestedLearningCard({ h }: { h: Health }) {
  const l = h.rested_learning;
  if (!l) return null;
  const pct = (r: number | null) => (r == null ? "–" : `${Math.round(r * 100)}%`);
  return (
    <Glass as="section" className="widget" style={card} aria-label="What your mornings say">
      <header className="widget__head"><Lightbulb aria-hidden="true" /><span>What your mornings say</span></header>
      {l.mornings >= 8 && (
        <div className="metrics metrics--compact">
          <div><div className="metric__value">{pct(l.readiness_match)}</div><div className="metric__label">Readiness matches how you feel</div></div>
          <div><div className="metric__value">{pct(l.sleep_match)}</div><div className="metric__label">Hours slept match it</div></div>
          <div><div className="metric__value">{hm(l.rested_sleep_h)}</div><div className="metric__label">Sleep on rested mornings</div></div>
        </div>
      )}
      <p style={{ margin: 0 }}>{l.text}</p>
    </Glass>
  );
}

/** Health → Sleep: what goes with shorter or worse sleep, from your own data. */
export function SleepFactorsCard({ h }: { h: Health }) {
  const f = h.sleep_plan?.factors;
  if (!f) return null;
  const costing = f.factors.filter((x) => x.costs && x.text && !x.night).slice(0, 4);
  const helping = f.factors.filter((x) => !x.costs && x.text && x.weight >= 1 && !x.night).slice(0, 2);
  const nights = f.factors.filter((x) => x.night && x.costs && x.text && x.weight >= 1).slice(0, 3);
  return (
    <Glass as="section" className="widget" style={card} aria-label="What's costing your sleep">
      <header className="widget__head"><BedDouble aria-hidden="true" /><span>What's costing your sleep</span></header>
      {costing.length === 0 && helping.length === 0 && nights.length === 0 && <p className="muted" style={{ margin: 0 }}>{f.text}</p>}
      {costing.length > 0 && (
        <ul style={{ margin: 0, paddingLeft: 18 }}>
          {costing.map((x) => <li key={x.factor}>{x.text} <span className="muted" style={{ fontSize: 13 }}>({x.evenings} evenings)</span></li>)}
        </ul>
      )}
      {nights.length > 0 && (
        <>
          <p className="muted" style={{ margin: 0, fontSize: 14 }}>In the night:</p>
          <ul style={{ margin: 0, paddingLeft: 18 }}>{nights.map((x) => <li key={x.factor}>{x.text}</li>)}</ul>
        </>
      )}
      {helping.length > 0 && (
        <>
          <p className="muted" style={{ margin: 0, fontSize: 14 }}>What helps:</p>
          <ul style={{ margin: 0, paddingLeft: 18 }}>{helping.map((x) => <li key={x.factor}>{x.text}</li>)}</ul>
        </>
      )}
      {(costing.length > 0 || helping.length > 0 || nights.length > 0) && <p className="muted" style={{ margin: 0, fontSize: 13 }}>Patterns in your data over the last {f.factors.some((x) => (x.days ?? 0) > 60) ? "year" : "two months"}, not proof of cause.</p>}
    </Glass>
  );
}

/** Home: the morning "how rested?" tap until 2 pm, then the caffeine cut-off until it passes. */
/** 12.46.1: the morning's "how rested?" is still to answer: Home puts it first. 12.51: it goes on a quick read of
 * today's record (`/api/v1/health/rested`), not the whole Health overview: that was slow enough some mornings, or came
 * back without the sleep plan, that the question never showed. It's asked 4 am to 2 pm, whether or not the plan is on. */
export function restedDue(r: RestedToday | undefined | null, now: Date = new Date()): boolean {
  const t = now.getHours() * 60 + now.getMinutes();
  return !!r?.available && r.today == null && t >= 4 * 60 && t < 14 * 60;
}

/** Today's rating, kept fresh: Home asks for it when it opens and when you come back to it. */
export function useRestedToday() {
  return useResource<RestedToday>("health:rested", () => health.restedToday(), { staleMs: 60_000, persist: true });
}

export function SleepHomeCard({ now = new Date() }: { now?: Date }) {
  const res = useResource<Health>("health", () => health.get(), { staleMs: 60_000, persist: true });
  const rested = useRestedToday();
  const [thanks, setThanks] = useState<number | null>(null);
  const goal = useResource("health:rested-year", () => health.restedYear(), { staleMs: 5 * 60_000, enabled: thanks != null }).data?.goal_pct;
  const p = res.data?.sleep_plan;
  const t = now.getHours() * 60 + now.getMinutes();
  if (thanks != null) {
    return (
      <Glass as="section" className="widget" style={{ ...card, marginTop: 14 }} aria-label="How rested do you feel?">
        <header className="widget__head"><Sunrise aria-hidden="true" /><span>How rested do you feel?</span></header>
        <p style={{ margin: 0 }}>{thanks}% today. {p?.rested.average_pct != null ? `Your 30-day average is ${Math.round(p.rested.average_pct)}%${goal ? `, against a goal of ${goal}%` : ""}.` : ""}</p>
        <YesterdayTags />
      </Glass>
    );
  }
  if (restedDue(rested.data, now)) {
    return (
      <Glass as="section" className="widget" style={{ ...card, marginTop: 14 }} aria-label="How rested do you feel?">
        <header className="widget__head"><Sunrise aria-hidden="true" /><span>How rested do you feel?</span><SeenMark k={rested.data ? `rested:${rested.data.date}` : null} /></header>
        <RestedButtons today={null} onDone={setThanks} />
        <YesterdayTags />
      </Glass>
    );
  }
  if (!p) return null;
  const cut = minutes(p.caffeine_by);
  if (t >= 11 * 60 && t < cut) {
    return (
      <Glass as="section" className="widget" style={{ ...card, marginTop: 14 }} aria-label="Caffeine cut-off">
        <header className="widget__head"><Coffee aria-hidden="true" /><span>Last coffee by {time12(p.caffeine_by)}</span></header>
        <p className="muted" style={{ margin: 0, fontSize: 14 }}>
          8 hours before lights out at {time12(p.bed)}. <Link to="/health?view=sleep" className="brief-link">Your sleep plan</Link>
        </p>
      </Glass>
    );
  }
  return null;
}
