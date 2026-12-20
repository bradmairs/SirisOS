import { List } from "../components/List";
import { useEffect, useState } from "react";
import { today as seenToday, useSeenPage } from "../components/Smart";
import { Link } from "react-router-dom";
import { SleepWeekCard } from "./Health";
import { Award, CalendarRange, Check, Compass, Dumbbell, Hourglass, Receipt, Smile, TrendingUp, Trophy } from "lucide-react";
import { money } from "../api/budget";
import { useResource } from "../api/resource";
import { review, type WeeklyReview } from "../api/review";
import { Glass } from "../components/Glass";
import { GymCoachCard } from "./GymCards";
import { setsOf } from "./GymShared";

const dayName = (iso: string) => new Date(`${iso}T12:00:00`).toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "short" });


function Metric({ value, label }: { value: string | number | null; label: string }) {
  if (value === null || value === undefined) return null;
  return <div><div className="metric__value">{value}</div><div className="metric__label">{label}</div></div>;
}

/** Sunday's look back and ahead (3.5). */
export function ReviewScreen() {
  useSeenPage(`review:${seenToday()}`);  // 10.6: here already, so no notification about it
  const res = useResource<WeeklyReview>("review:week", () => review.get(), { staleMs: 60_000, persist: true });
  const data = res.data ?? null;
  const [focus, setFocus] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    document.title = "Weekly Review · SirisOS";
  }, []);
  useEffect(() => {
    if (data && focus === null) setFocus(data.saved?.focus ?? "");
  }, [data, focus]);

  async function save() {
    setBusy(true);
    setError(null);
    try {
      const r = await review.save(focus ?? "");
      setNote(r.saved_as ? `Saved to Siris as “${r.saved_as}”. It's on This week from Monday.` : "Saved. It's on This week from Monday.");
      await res.reload(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn't save.");
    } finally {
      setBusy(false);
    }
  }

  const n = data?.numbers;
  return (
    <>
      <header className="page-head">
        <div>
          <p className="page-head__eyebrow">{data ? `Week of ${dayName(data.week_of)}` : "This week"}</p>
          <h1 className="page-head__title">Weekly Review</h1>
        </div>
      </header>
      <div className="stack" style={{ marginTop: 16 }}>
        {!data && !res.error && <div className="skeleton" style={{ height: 200 }} aria-label="Loading" />}
        {!data && res.error && <p className="tone-critical">{res.error}</p>}
        {data && n && (
          <>
            <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="The week">
              <header className="widget__head"><TrendingUp aria-hidden="true" /><span>The week</span></header>
              <div className="metrics">
                <Metric value={n.tasks_done} label="Tasks done" />
                <Metric value={n.notes} label={n.notes_before !== null ? `Notes in Siris · ${n.notes_before} the week before` : "Notes in Siris"} />
                <Metric value={n.cpd_hours ? `${n.cpd_hours} h` : 0} label="CPD" />
                <Metric value={n.runs !== null ? (n.runs ? `${n.runs} · ${n.run_km} km` : 0) : null} label="Runs" />
                <Metric value={n.exercise_minutes !== null ? `${n.exercise_minutes} min` : null} label="Exercise" />
                <Metric value={n.meetings} label="Meetings" />
                <Metric value={n.wrapped_up} label="Days wrapped up" />
              </div>
              {data.done.length > 0 && <p className="muted" style={{ margin: 0, fontSize: 14 }}>Done: {data.done.join(" · ")}</p>}
            </Glass>

            {data.quiet.length > 0 && (
              <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Going quiet">
                <header className="widget__head"><Hourglass aria-hidden="true" /><span>Going quiet</span></header>
                <List className="items">
                  {data.quiet.map((p) => (
                    <li key={p.title} className="item">
                      <span className="item__text">
                        <Link to={`/projects/${encodeURIComponent(p.title)}`} className="item__title" style={{ color: "inherit" }}>{p.title}</Link>
                        <div className="item__subtitle">Untouched for {p.days_idle} days</div>
                      </span>
                    </li>
                  ))}
                </List>
              </Glass>
            )}

            {data.sleep && <SleepWeekCard w={data.sleep} />}

            {data.gym && (
              <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="The gym this week">
                <header className="widget__head"><Dumbbell aria-hidden="true" /><span>The gym</span><Link to="/gym" className="widget__source">SETSTRA</Link></header>
                <p style={{ margin: 0 }}>{data.gym.sessions ? `${data.gym.sessions} workout${data.gym.sessions === 1 ? "" : "s"}, ${setsOf(data.gym.sets)}, ${(data.gym.volume / 1000).toFixed(1)} t lifted.` : "No workouts this week."}
                  {data.gym.under.length ? ` Under target: ${data.gym.under.join(", ")}.` : ""}{data.gym.deload ? " SETSTRA suggests a lighter week next." : ""}</p>
                {(data.gym.good ?? []).map((g) => <p key={g} className="muted" style={{ margin: 0, fontSize: 13 }}>{g}</p>)}
                {data.gym.records.length > 0 && <List className="items">{data.gym.records.map((r) => <li key={r} className="item"><Trophy size={16} className="tone-warning" aria-hidden="true" /><span className="item__text"><span className="item__title">{r}</span></span></li>)}</List>}
              </Glass>
            )}

            {data.mind && (
              <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Mind and habits this week">
                <header className="widget__head"><Smile aria-hidden="true" /><span>Mind and habits</span><Link to="/health?view=mind" className="widget__source">Mental health</Link></header>
                {(data.mind.word || data.mind.mindful_minutes > 0) && (
                  <p style={{ margin: 0 }}>
                    {data.mind.word && <>Mood: {data.mind.word.toLowerCase()}{data.mind.mood_before != null && data.mind.mood != null
                      ? (Math.abs(data.mind.mood - data.mind.mood_before) < 0.05 ? ", steady on last week" : data.mind.mood > data.mind.mood_before ? ", up on last week" : ", down on last week") : ""}. </>}
                    {data.mind.mindful_minutes} mindful minutes{data.mind.mindful_before ? ` (${data.mind.mindful_before} last week)` : ""}.
                  </p>
                )}
                {data.mind.habits.length > 0 && (
                  <List className="items">{data.mind.habits.map((h) => (
                    <li key={h.name} className="item"><span className="item__text"><span className="item__title">{h.name}</span><span className="item__subtitle">{h.done} of {h.of} days</span></span></li>
                  ))}</List>
                )}
              </Glass>
            )}

            {data.spending && (data.spending.over.length > 0 || data.spending.unsorted > 0) && (
              <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Spending">
                <header className="widget__head"><Receipt aria-hidden="true" /><span>Spending this month</span></header>
                {data.spending.over.length > 0
                  ? <List className="stack" style={{ margin: 0, paddingLeft: 18 }}>{data.spending.over.map((o) => (
                      <li key={o.name} className="tone-critical">⚠ {o.name}: {money(o.spent, data.spending!.currency)} of {money(o.plan, data.spending!.currency)}</li>))}</List>
                  : <p style={{ margin: 0 }}>✓ Nothing over plan.</p>}
                {data.spending.unsorted > 0 && <p className="muted" style={{ margin: 0 }}>{data.spending.unsorted} spend{data.spending.unsorted === 1 ? "" : "s"} still to sort.</p>}
                <Link to="/budget" className="button button--small" style={{ alignSelf: "flex-start" }}>Open Budget</Link>
              </Glass>
            )}
            {data.goals && (
              <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Your goals">
                <header className="widget__head"><Compass aria-hidden="true" /><span>Your goals</span><span className="widget__source">{data.goals.through_year}% through the year</span></header>
                <p style={{ margin: 0 }}>{data.goals.done.length} of {data.goals.total} done, {data.goals.on_track} on track{data.goals.behind.length ? `, ${data.goals.behind.length} behind` : ""}.</p>
                {data.goals.behind.length > 0 && (
                  <List className="items" aria-label="Behind">
                    {data.goals.behind.map((g) => <li key={g.title} className="item"><span className="item__text"><span className="item__title">{g.title}</span><span className="item__subtitle tone-warning">{g.percent ?? 0}% there, against {data.goals!.through_year}% of the year</span></span></li>)}
                  </List>
                )}
                <Link to="/year" className="chip chip--button" style={{ alignSelf: "flex-start" }}>Open goals</Link>
              </Glass>
            )}

            {(data.overdue ?? []).length > 0 && (
              <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Overdue">
                <header className="widget__head"><Hourglass aria-hidden="true" /><span>Overdue</span><span className="widget__source">{data.overdue!.length}</span></header>
                <p className="muted" style={{ margin: 0, fontSize: 14 }}>Move them to a day you'll do them, or let them go.</p>
                <List className="items">{data.overdue!.map((t) => <li key={t.id ?? t.title} className="item"><span className="item__text"><span className="item__title">{t.title}</span>{t.due && <span className="item__subtitle">Due {dayName(t.due)}</span>}</span></li>)}</List>
                <Link to="/tasks" className="chip chip--button" style={{ alignSelf: "flex-start" }}>Open tasks</Link>
              </Glass>
            )}

            {data.chartership && data.chartership.next.length > 0 && (
              <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Chartership">
                <header className="widget__head"><Award aria-hidden="true" /><span>Chartership: next steps</span><Link to="/career" className="widget__source">Career</Link></header>
                <p className="muted" style={{ margin: 0, fontSize: 13 }}>{data.chartership.counts.solid} elements solid, {data.chartership.counts.thin} thin, {data.chartership.counts.none} with nothing yet.</p>
                <List className="items">
                  {data.chartership.next.map((n) => (
                    <li key={n.id} className="item"><span className="item__text"><span className="item__title career-wrap">E{n.id} {n.title}</span>
                      <span className="item__subtitle career-wrap">{n.next}</span></span></li>
                  ))}
                </List>
              </Glass>
            )}

            <GymCoachCard />
            <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Next week">
              <header className="widget__head"><CalendarRange aria-hidden="true" /><span>Next week</span></header>
              {data.next_week.meetings !== null && <p className="muted" style={{ margin: 0, fontSize: 14 }}>{data.next_week.meetings} meetings.</p>}
              {data.next_week.busy_days.length === 0 && data.next_week.tasks.length === 0 && data.next_week.deadlines.length === 0 && (
                <p className="muted" style={{ margin: 0 }}>Nothing crunchy on the way.</p>
              )}
              <List className="items">
                {data.next_week.busy_days.map((d) => (
                  <li key={d.date} className="item task">
                    <span className="item__dot dot-warning" aria-hidden="true" />
                    <span className="item__text">
                      <div className="item__title">{dayName(d.date)}: {d.meetings} meetings</div>
                      {d.clashes.length > 0 && <div className="item__subtitle tone-warning">Clash: {d.clashes.join("; ")}</div>}
                    </span>
                  </li>
                ))}
                {data.next_week.deadlines.map((d) => (
                  <li key={d.title} className="item task">
                    <span className="item__dot dot-critical" aria-hidden="true" />
                    <span className="item__text"><div className="item__title">{d.title}</div><div className="item__subtitle">Project due in {d.days_left} days</div></span>
                  </li>
                ))}
                {data.next_week.tasks.map((t) => (
                  <li key={t.id} className="item task">
                    <span className="item__dot" aria-hidden="true" />
                    <span className="item__text"><div className="item__title">{t.title}</div><div className="item__subtitle">Due {t.due ? dayName(t.due) : ""}</div></span>
                  </li>
                ))}
              </List>
            </Glass>

            <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="What matters next week">
              <header className="widget__head"><Compass aria-hidden="true" /><span>What matters next week</span></header>
              <textarea className="field" rows={4} value={focus ?? ""} onChange={(e) => setFocus(e.target.value)} aria-label="Your note for next week"
                placeholder="The one or two things that would make next week a good one." />
              <button type="button" className="button button--primary" disabled={busy} onClick={save}>{busy ? "Saving…" : data.saved ? "Update" : "Save"}</button>
              {note && <p className="tone-good suggest__done" role="status" style={{ margin: 0 }}><Check size={14} aria-hidden="true" /> {note}</p>}
              {error && <p className="tone-critical" role="alert" style={{ margin: 0 }}>{error}</p>}
            </Glass>
          </>
        )}
      </div>
    </>
  );
}
