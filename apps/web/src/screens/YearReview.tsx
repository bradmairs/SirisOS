import { SirisBrain } from "../components/SirisBrain";
import { useEffect, useState, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { BriefcaseBusiness, Dumbbell, Footprints, HeartPulse, House, ListChecks, Plane, Target, Wallet, type LucideIcon } from "lucide-react";
import { useResource } from "../api/resource";
import { yearReview, type YearReview } from "../api/pages";
import { Glass } from "../components/Glass";
import { List } from "../components/List";
import { MonthBars } from "../components/MonthBars";
import { PageHead } from "../components/PageHead";
import { dollars } from "./Costs";

/** 12.66: a year on one page, and saved to Siris. */

const day = (iso: string) => new Date(`${iso.slice(0, 10)}T00:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" });
const n = (v: number, places = 0) => v.toLocaleString(undefined, { minimumFractionDigits: places, maximumFractionDigits: places });
const plural = (v: number, one: string) => `${n(v)} ${one}${v === 1 ? "" : "s"}`;

function Card({ title, Icon, to, tool, children }: { title: string; Icon: LucideIcon; to?: string; tool?: string; children: ReactNode }) {
  return (
    <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label={title} data-tool={tool}>
      <header className="widget__head"><Icon aria-hidden="true" /><span>{title}</span>{to && <Link to={to} className="widget__source">Open</Link>}</header>
      {children}
    </Glass>
  );
}
const Big = ({ value, note }: { value: string; note: string }) => <div className="trend__headline"><span className="trend__value">{value}</span><span className="muted">{note}</span></div>;
const Line = ({ children }: { children: ReactNode }) => <p style={{ margin: 0 }}>{children}</p>;

export function YearReviewScreen() {
  const [params, setParams] = useSearchParams();
  const asked = Number(params.get("year")) || undefined;
  const res = useResource(`year-review:${asked ?? "now"}`, () => yearReview.get(asked), { staleMs: 10 * 60_000, persist: true });
  const r = res.data;
  useEffect(() => { document.title = "Year in review · SirisOS"; }, []);
  const nothing = r && !r.health && !r.training && !r.money && !r.walks && !r.goals && !r.work && !r.habits && !r.trips && !r.home;
  return (
    <>
      <PageHead eyebrow={r?.so_far ? `So far, to ${day(r.today)}` : "The whole year"} title={r ? `${r.year} in review` : "Year in review"} back="/year" />
      {res.error && !r && <div className="error-banner" role="alert">{res.error}</div>}
      {!r && !res.error && <div className="skeleton" style={{ height: 300, marginTop: 16 }} />}
      {r && (
        <div className="stack" style={{ marginTop: 16 }}>
          <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
            <span className="row" style={{ gap: 8, flexWrap: "wrap" }} role="group" aria-label="Year">
              {r.years.slice(0, 8).map((y) => <button key={y} type="button" className={`chip chip--button ${y === r.year ? "chip--active" : ""}`} aria-pressed={y === r.year} onClick={() => setParams({ year: String(y) }, { replace: true })}>{y}</button>)}
            </span>
          </div>
          {nothing && <p className="muted">Nothing was recorded in {r.year}.</p>}
          <div className="year-review">
            {r.goals && <Goals r={r} />}
            {r.training && <Training t={r.training} r={r} />}
            {r.walks && <Walks w={r.walks} r={r} />}
            {r.health && <Health h={r.health} r={r} />}
            {r.money && <Money m={r.money} r={r} />}
            {r.home && (
              <Card title="Home and car" Icon={House} to="/costs">
                {r.home.running != null && <Line>Power, gas, water and internet cost {dollars(r.home.running)}{r.home.running_before ? ` (${dollars(r.home.running_before)} the year before)` : ""}.</Line>}
                {(r.home.car != null || r.home.car_km != null) && <Line>The car{r.home.car != null ? ` cost ${dollars(r.home.car)}` : ""}{r.home.car_km ? `${r.home.car != null ? " and" : ""} did ${n(r.home.car_km)} km` : ""}. <Link to="/car">Car</Link></Line>}
              </Card>
            )}
            {r.work && (
              <Card title="Work" Icon={BriefcaseBusiness} to="/work">
                <Line>{[r.work.timesheet_hours && `${n(r.work.timesheet_hours, 1)} hours on the timesheet`, r.work.cpd_hours && `${n(r.work.cpd_hours, 1)} hours of CPD`, r.work.tasks_done && `${plural(r.work.tasks_done, "task")} done`].filter(Boolean).join(", ")}.</Line>
              </Card>
            )}
            {r.habits && <Card title="Habits" Icon={ListChecks} to="/health?view=habits"><List className="items items--wrap">{r.habits.map((h) => <li key={h.name} className="item"><span className="item__text"><span className="item__title">{h.name}</span></span><span>{h.kept} of {h.of} days</span></li>)}</List></Card>}
            {r.trips && <Card title="Trips" Icon={Plane} to="/travel"><List className="items items--wrap">{r.trips.map((t) => <li key={t.name + t.start} className="item"><span className="item__text"><span className="item__title">{t.name}</span><span className="item__subtitle">{day(t.start)} to {day(t.end)}</span></span></li>)}</List></Card>}
          </div>
          <SaveCard r={r} onSaved={() => void res.reload(true).catch(() => undefined)} />
        </div>
      )}
    </>
  );
}

const lastMonth = (r: YearReview) => (r.so_far ? Number(r.today.slice(5, 7)) - 1 : 11);

function Goals({ r }: { r: YearReview }) {
  const done = r.goals!.filter((g) => g.state === "done").length;
  return (
    <Card title="Goals" Icon={Target} to="/year">
      <Big value={`${done} of ${r.goals!.length}`} note="done" />
      <List className="items items--wrap">{r.goals!.map((g) => <li key={g.title} className="item"><span className="item__text"><span className="item__title">{g.title}</span></span><span className={g.state === "done" ? "tone-good" : "muted"}>{g.state === "done" ? "Done" : g.percent != null ? `${g.percent}%` : "–"}</span></li>)}</List>
    </Card>
  );
}

function Training({ t, r }: { t: NonNullable<YearReview["training"]>; r: YearReview }) {
  const records = t.months.reduce((a, m) => a + m.records, 0);
  return (
    <Card title="Training" Icon={Dumbbell} to="/gym?view=progress">
      <Big value={plural(t.sessions, "workout")} note={`${n(t.previous.sessions)} in all of ${r.year - 1}`} />
      <MonthBars label="Workouts by month" start={lastMonth(r)} show={(v) => plural(v, "workout")} values={t.months.map((m) => m.sessions)} />
      <Line>{n(t.hours)} hours, {n(t.volume / 1000, 1)} t lifted{records ? ` and ${plural(records, "new best")}` : ""}.</Line>
      {t.best.length > 0 && <List className="budget-split__lines" aria-label="Best lifts">{t.best.map((b) => <li key={b.exercise}><span>{b.name}</span><span>{b.e1rm} kg</span></li>)}</List>}
    </Card>
  );
}

function Walks({ w, r }: { w: NonNullable<YearReview["walks"]>; r: YearReview }) {
  return (
    <Card title="Walks" Icon={Footprints} to="/trails">
      <Big value={`${n(w.km)} km`} note={`${plural(w.walks, "walk")}${w.before_km ? ` · ${n(w.before_km)} km in all of ${r.year - 1}` : ""}`} />
      <MonthBars label="Kilometres walked by month" start={lastMonth(r)} show={(v) => `${n(v, 1)} km`} values={w.months} />
      <Line>{n(w.ascent_m)} m climbed. The longest was <Link to={`/trails/${w.longest.id}`}>{w.longest.name}</Link>{w.longest.km ? `, ${w.longest.km} km` : ""}.</Line>
      {w.new_places.length > 0 && <Line>New places: {w.new_places.slice(0, 8).join(", ")}{w.new_places.length > 8 ? ` and ${w.new_places.length - 8} more` : ""}.</Line>}
    </Card>
  );
}

function Health({ h, r }: { h: NonNullable<YearReview["health"]>; r: YearReview }) {
  return (
    <Card title="Health" Icon={HeartPulse} to="/health">
      <List className="items items--wrap">
        {h.rows.map((x) => {
          const diff = x.before == null ? 0 : Number(x.value.toFixed(x.places)) - Number(x.before.toFixed(x.places));
          return (
            <li key={x.key} className="item">
              <span className="item__text"><span className="item__title">{x.label}</span>{x.before != null && <span className="item__subtitle">{n(x.before, x.places)} {x.unit} {r.so_far ? "by this day the year before" : `in ${r.year - 1}`}</span>}</span>
              <span className={!diff ? undefined : diff > 0 === x.more_is_better ? "tone-good" : "tone-warning"}>{n(x.value, x.places)} {x.unit}</span>
            </li>
          );
        })}
        {h.weight && <li className="item"><span className="item__text"><span className="item__title">Weight</span></span><span>{h.weight.start} to {h.weight.end} kg</span></li>}
        {h.runs_km > 0 && <li className="item"><span className="item__text"><span className="item__title">Running</span></span><span>{n(h.runs_km)} km</span></li>}
      </List>
    </Card>
  );
}

function Money({ m, r }: { m: NonNullable<YearReview["money"]>; r: YearReview }) {
  return (
    <Card title="Money" Icon={Wallet} to="/budget">
      <Big value={`${dollars(m.spent)} spent`} note={m.spent_before ? `${dollars(m.spent_before)} ${r.so_far ? "by this day the year before" : `in ${r.year - 1}`}` : ""} />
      <MonthBars label="Spending by month" start={lastMonth(r)} show={dollars} values={m.months} />
      {m.net_worth != null && m.net_worth_change != null && <Line>Net worth {m.net_worth_change >= 0 ? "up" : "down"} {dollars(Math.abs(m.net_worth_change))} to {dollars(m.net_worth)}.</Line>}
      {m.top.length > 0 && <List className="budget-split__lines" aria-label="Where most went">{m.top.map((t) => <li key={t.name}><span>{t.name}</span><span>{dollars(t.amount)}</span></li>)}</List>}
    </Card>
  );
}

function SaveCard({ r, onSaved }: { r: YearReview; onSaved: () => void }) {
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<{ text: string; bad?: boolean } | null>(null);
  async function save() {
    setBusy(true); setNote(null);
    try { const s = await yearReview.save(r.year); setNote({ text: `Saved in Siris as "${s.saved_as}".` }); onSaved(); } catch (e) { setNote({ text: e instanceof Error ? e.message : "It didn't save.", bad: true }); } finally { setBusy(false); }
  }
  return (
    <Card title="In Siris" Icon={SirisBrain} tool="year-review">
      <Line>{r.saved_at ? `Saved ${new Date(r.saved_at).toLocaleDateString(undefined, { day: "numeric", month: "long", year: "numeric" })}. Saving again adds an update to the note.` : r.so_far ? `It's saved by itself in early January, once ${r.year} is over.` : "Not saved yet."} Health figures are left out of the note.</Line>
      <button type="button" className="button button--small" style={{ alignSelf: "flex-start" }} disabled={busy} onClick={() => void save()}>{busy ? "Saving…" : r.saved_at ? "Save again" : "Save it now"}</button>
      {note && <p role={note.bad ? "alert" : "status"} className={note.bad ? "tone-critical" : "muted"} style={{ margin: 0 }}>{note.text}</p>}
    </Card>
  );
}
