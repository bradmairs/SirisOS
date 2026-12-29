import { SirisStar } from "../components/SirisStar";
import { CalendarRange } from "lucide-react";
import { Link } from "react-router-dom";
import { health, type HealthWeek } from "../api/health";
import { useResource } from "../api/resource";
import { Glass } from "../components/Glass";
import { List } from "../components/List";

const QUESTION = "How's my week looking across recovery, training, sleep and my measurements?";
const MAIN = ["weight", "waist", "body_fat"];
const hm = (h: number) => { const m = Math.round(h * 60); return `${Math.floor(m / 60)}h ${String(m % 60).padStart(2, "0")}m`; };
const arrow = (d: string | null | undefined) => (d === "up" ? "▲ " : d === "down" ? "▼ " : "");
const usual = (d: string | null | undefined, was: string | null) => (d == null || was == null ? "nothing to compare with yet" : d === "steady" ? `steady, usually ${was}` : `${arrow(d)}usually ${was}`);

/** The last 8 weeks as a line; a week without enough data is left out. */
function WeekLine({ points, label }: { points: (number | null)[]; label: string }) {
  const pts = points.map((y, i) => ({ i, y })).filter((p): p is { i: number; y: number } => p.y != null);
  if (pts.length < 2) return <span />;
  const lo = Math.min(...pts.map((p) => p.y)), hi = Math.max(...pts.map((p) => p.y));
  const x = (i: number) => 3 + (i / (points.length - 1)) * 78;
  const y = (v: number) => (hi === lo ? 16 : 28 - ((v - lo) / (hi - lo)) * 24);
  const last = pts[pts.length - 1];
  return (
    <svg className="spark" viewBox="0 0 84 32" role="img" aria-label={`${label} over 8 weeks`}>
      <polyline points={pts.map((p) => `${x(p.i)},${y(p.y)}`).join(" ")} className="spark__line" />
      <circle cx={x(last.i)} cy={y(last.y)} r={2.5} className="spark__dot" />
    </svg>
  );
}

function Row({ label, value, sub, points }: { label: string; value: string; sub: string; points?: (number | null)[] }) {
  return (
    <div className="week-row" role="group" aria-label={label}>
      <div>
        <div className="week-row__head"><span className="muted">{label}</span><strong>{value}</strong></div>
        <p className="muted week-row__sub">{sub}</p>
      </div>
      {points ? <WeekLine points={points} label={label} /> : <span />}
    </div>
  );
}

/** 12.78.0: recovery, training, sleep and body measurements side by side, and what only shows when they are. */
export function WeekTogetherCard() {
  const res = useResource<HealthWeek>("health:week", () => health.week(), { staleMs: 10 * 60_000, persist: true });
  const w = res.data;
  if (!w?.available) return null;
  const { recovery: r, training: t, sleep: s, notes = [] } = w;
  // Weight, waist and body fat always; the other measurements only when they've moved.
  const body = (w.body ?? []).filter((b) => MAIN.includes(b.part) || b.direction === "up" || b.direction === "down");
  const lifts = t?.lifts;
  return (
    <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Your week, together">
      <header className="widget__head"><CalendarRange aria-hidden="true" /><span>Your week, together</span></header>
      {notes.length > 0 ? (
        <List className="items">
          {notes.map((n) => (
            <li key={n.key} className="item"><span className={`item__dot ${n.good === false ? "dot-warning" : "dot-good"}`} aria-hidden="true" />
              <span className="item__text"><span className="item__title career-wrap">{n.text}</span></span></li>
          ))}
        </List>
      ) : <p style={{ margin: 0 }}>{w.compared ? "Nothing stands out this week." : "It points out what's changing once it has a few weeks to compare."}</p>}
      <div>
        {r && <Row label="Recovery" value={String(r.value)} sub={usual(r.direction, r.before == null ? null : String(r.before))} points={r.points} />}
        {t && <Row label="Training" value={`${t.sessions} workout${t.sessions === 1 ? "" : "s"}, ${t.value} sets`} points={t.points}
          sub={`${usual(t.direction, t.before == null ? null : `${t.before} sets`)}${lifts ? ` · lifts ${lifts.direction === "steady" ? "steady" : `${lifts.change_pct > 0 ? "up" : "down"} ${Math.abs(lifts.change_pct)}%`} this month` : ""}`} />}
        {s && <Row label="Sleep" value={hm(s.value)} sub={`${usual(s.direction, s.before == null ? null : hm(s.before))}${s.target ? ` · target ${hm(s.target)}` : ""}`} points={s.points} />}
        {body.map((b) => (
          <Row key={b.part} label={b.label} value={`${b.value} ${b.unit}`}
            sub={b.change == null || !b.since ? "nothing to compare with yet" : b.direction === "steady" ? `steady since ${day(b.since)}` : `${arrow(b.direction)}${Math.abs(b.change)} ${b.unit} since ${day(b.since)}`} />
        ))}
      </div>
      <p className="muted" style={{ margin: 0, fontSize: 12 }}>The last 7 days against the 4 weeks before. Measurements go back about a month.</p>
      {w.ask && <Link className="button" style={{ alignSelf: "flex-start" }} to={`/assistant?q=${encodeURIComponent(QUESTION)}`}><SirisStar size={16} aria-hidden="true" /> Ask SirisAI about it</Link>}
    </Glass>
  );
}

const day = (iso: string) => new Date(`${iso}T12:00:00`).toLocaleDateString("en-AU", { day: "numeric", month: "short" });
