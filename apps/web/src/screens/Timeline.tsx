import { List } from "../components/List";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ChevronLeft, ChevronRight, History, Search } from "lucide-react";
import { useResource } from "../api/resource";
import { timelineApi, type TimelineEvent, type TimelineSearch } from "../api/timeline";
import { Glass } from "../components/Glass";
import { PageHead } from "../components/PageHead";
import { AskLife } from "./SmartCards2";

/** 12.9: one day from every section (walks, workouts, spending, dinners, tasks, trips, habits, the journal), and a search across the year. */

export const KIND: Record<string, string> = { walk: "🥾", workout: "🏋️", spending: "💳", dinner: "🍝", task: "✅", trip: "✈️", habit: "🔁", journal: "📓" };
const iso = (d: Date) => d.toLocaleDateString("en-CA");
const shift = (day: string, by: number) => { const d = new Date(`${day}T12:00:00`); d.setDate(d.getDate() + by); return iso(d); };
const long = (day: string) => new Date(`${day}T12:00:00`).toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long", year: "numeric" });
const clock = (at: string | null) => (at && at.length > 10 ? new Date(at.length <= 16 ? `${at}:00` : at).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" }) : "");

function Row({ e, showDay }: { e: TimelineEvent; showDay?: boolean }) {
  return (
    <li>
      <Link to={e.url} className="item item--button" style={{ textDecoration: "none", color: "inherit" }}>
        <span className="timeline__icon" aria-hidden="true">{KIND[e.kind] ?? "•"}</span>
        <span className="item__text">
          <span className="item__title">{e.title}</span>
          {e.detail && <span className="item__subtitle">{e.detail}</span>}
        </span>
        <span className="muted timeline__when">{showDay ? new Date(`${e.day}T12:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : clock(e.at)}</span>
      </Link>
    </li>
  );
}

export function TimelineScreen() {
  useEffect(() => { document.title = "Timeline · SirisOS"; }, []);
  const [params, setParams] = useSearchParams();
  const today = iso(new Date());
  const day = /^\d{4}-\d{2}-\d{2}$/.test(params.get("day") ?? "") ? params.get("day")! : today;
  const res = useResource(`timeline:${day}`, () => timelineApi.day(day), { staleMs: 60_000 });
  const [q, setQ] = useState("");
  const [found, setFound] = useState<TimelineSearch | null>(null);
  const [busy, setBusy] = useState(false);
  const go = (d: string) => { setFound(null); setParams(d === today ? {} : { day: d }); };
  const events = Array.isArray(res.data?.events) ? res.data!.events : [];
  return (
    <>
      <PageHead eyebrow="Every section, one day at a time" title="Timeline" />
      <div className="stack" style={{ marginTop: 16 }}>
        <form className="row" style={{ gap: 8 }} onSubmit={async (e) => { e.preventDefault(); if (q.trim().length < 2) return; setBusy(true);
          try { setFound(await timelineApi.search(q.trim())); } finally { setBusy(false); } }}>
          <input className="field" style={{ flex: 1 }} value={q} onChange={(e) => setQ(e.target.value)} placeholder="When did I last… (Bunnings, legs, spag bol)" aria-label="Search the timeline" />
          <button type="submit" className="button button--small" disabled={busy || q.trim().length < 2}><Search size={14} aria-hidden="true" /> {busy ? "…" : "Find"}</button>
        </form>
        {found && (
          <Glass as="section" className="widget" aria-label="Search results">
            <header className="widget__head"><Search aria-hidden="true" /><span>"{found.q}"</span>
              <span className="widget__source">{found.count === 0 ? "not in the last year" : `${found.count} time${found.count === 1 ? "" : "s"} in the last year`}</span>
              <button type="button" className="icon-link" onClick={() => setFound(null)}>Clear</button></header>
            {found.events.length > 0 && <List className="items">{found.events.map((e, i) => <Row key={`${e.day}${e.kind}${i}`} e={e} showDay />)}</List>}
          </Glass>
        )}
        <Glass as="section" className="widget" aria-label={long(day)}>
          <header className="widget__head timeline__head">
            <button type="button" className="icon-link" onClick={() => go(shift(day, -1))} aria-label="The day before"><ChevronLeft size={18} aria-hidden="true" /></button>
            <History aria-hidden="true" /><span>{day === today ? "Today" : long(day)}</span>
            <input type="date" className="field timeline__date" value={day} max={today} onChange={(e) => e.target.value && go(e.target.value)} aria-label="Pick a day" />
            <button type="button" className="icon-link" disabled={day >= today} onClick={() => go(shift(day, 1))} aria-label="The day after"><ChevronRight size={18} aria-hidden="true" /></button>
          </header>
          {res.error && !res.data && <p role="alert" style={{ margin: 0 }}>{res.error}</p>}
          {res.data && events.length === 0 && <p className="muted" style={{ margin: 0, fontSize: 14 }}>Nothing recorded {day === today ? "yet today" : "that day"}.</p>}
          {events.length > 0 && <List className="items">{events.map((e, i) => <Row key={`${e.kind}${i}`} e={e} />)}</List>}
        </Glass>
        <section aria-label="Ask your life">
          <h2 style={{ fontSize: 17, margin: "8px 0 0" }}>Ask your life</h2>
          <AskLife />
        </section>
      </div>
    </>
  );
}
