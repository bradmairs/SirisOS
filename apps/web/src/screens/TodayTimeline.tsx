import { CalendarClock, Cake, CheckSquare, IdCard, Plane, Receipt } from "lucide-react";
import { useState, type ReactNode } from "react";
import { useResource } from "../api/resource";
import { life, people } from "../api/life";
import { tasks } from "../api/tasks";
import { renewals } from "../api/renewals";
import { ahead } from "../api/budget";
import { Glass } from "../components/Glass";
import { FOLD } from "../components/List";
import { ShowMoreToggle } from "../components/ShowMore";
import { NotLoaded } from "../components/NotLoaded";

export interface Entry { key: string; time: string | null; text: string; kind: "event" | "task" | "bill" | "birthday" | "trip" | "renewal"; sub?: string }

const ICON: Record<Entry["kind"], typeof CalendarClock> = { event: CalendarClock, task: CheckSquare, bill: Receipt, birthday: Cake, trip: Plane, renewal: IdCard };
const pad = (n: number) => String(n).padStart(2, "0");
const money = (n: number) => `$${Math.abs(n).toFixed(2)}`;
const ymd = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;

/** Everything about today in one list (7.7): the calendar and tasks by time,
 * then what's coming in the next few days (bills, birthdays, a trip). */
export function buildDay(now: Date, src: {
  events?: { summary: string; start: string }[]; tasks?: { id: string; title: string; due: string | null; time: string | null; group: string }[];
  bills?: { id: number; label: string; due_date: string | null }[]; people?: { id: number; name: string; days_to_birthday?: number; turning?: number | null }[];
  trips?: { key: string; destination: string; start: string; nights: number }[];
  renewals?: { id: string; name: string; days_left: number }[];
  /** 11.3: repeating charges found in the bank CSVs (Budget → Ahead), due in the next three days. */
  charges?: { id: string; name: string; amount: number; next: string; status: string | null }[];
}): { timed: Entry[]; anytime: Entry[]; soon: Entry[] } {
  const today = ymd(now);
  const timed: Entry[] = [], anytime: Entry[] = [], soon: Entry[] = [];
  for (const e of src.events ?? []) {
    const start = new Date(e.start);
    if (ymd(start) !== today) continue;
    const allDay = e.start.length <= 10;
    (allDay ? anytime : timed).push({ key: `e:${e.summary}:${e.start}`, kind: "event", text: e.summary, time: allDay ? null : `${pad(start.getHours())}:${pad(start.getMinutes())}` });
  }
  for (const t of src.tasks ?? []) {
    if (t.group !== "today" && t.group !== "overdue") continue;
    (t.time ? timed : anytime).push({ key: `t:${t.id}`, kind: "task", text: t.title, time: t.time, sub: t.group === "overdue" ? "overdue" : undefined });
  }
  const horizon = ymd(new Date(now.getFullYear(), now.getMonth(), now.getDate() + 3));
  const billNames = (src.bills ?? []).map((b) => b.label.toLowerCase());
  for (const c of Array.isArray(src.charges) ? src.charges : []) {
    if (c.status === "ignore" || c.status === "cancelling" || !c.next || c.next < today || c.next > horizon) continue;
    if (billNames.some((l) => l.includes(c.name.toLowerCase()))) continue;  // SirisAI already lists it
    const when = c.next === today ? "today" : new Date(`${c.next}T12:00:00`).toLocaleDateString(undefined, { weekday: "short" });
    soon.push({ key: `c:${c.id}`, kind: "bill", time: null, text: `${c.name} ${money(c.amount)}`, sub: when });
  }
  for (const b of src.bills ?? []) {
    if (b.due_date && b.due_date >= today && b.due_date <= horizon) soon.push({ key: `b:${b.id}`, kind: "bill", text: b.label, time: null, sub: b.due_date === today ? "today" : undefined });
  }
  for (const p of src.people ?? []) {
    if (p.days_to_birthday != null && p.days_to_birthday <= 7) {
      soon.push({ key: `p:${p.id}`, kind: "birthday", time: null, text: `${p.name}'s birthday ${p.days_to_birthday === 0 ? "today" : `in ${p.days_to_birthday} day${p.days_to_birthday === 1 ? "" : "s"}`}${p.turning ? ` (${p.turning})` : ""}` });
    }
  }
  for (const t of src.trips ?? []) {
    const days = Math.round((new Date(t.start.slice(0, 10) + "T00:00:00").getTime() - new Date(today + "T00:00:00").getTime()) / 86_400_000);
    if (days >= 0 && days <= 14) soon.push({ key: `trip:${t.key}`, kind: "trip", time: null, text: days === 0 ? `Off to ${t.destination} today` : `${t.destination} in ${days} day${days === 1 ? "" : "s"}`, sub: t.nights ? `${t.nights} nights` : undefined });
  }
  // 9.4: a document or renewal expiring within the week (or already expired).
  for (const r of src.renewals ?? []) {
    if (r.days_left <= 7) soon.push({ key: `r:${r.id}`, kind: "renewal", time: null, text: r.days_left < 0 ? `${r.name} has expired` : r.days_left === 0 ? `${r.name} expires today` : `${r.name} expires in ${r.days_left} day${r.days_left === 1 ? "" : "s"}` });
  }
  timed.sort((a, b) => (a.time ?? "").localeCompare(b.time ?? ""));
  return { timed, anytime, soon };
}

function Row({ entry, past }: { entry: Entry; past?: boolean }) {
  const Icon = ICON[entry.kind];
  return (
    <li className={`timeline__row${past ? " timeline__row--past" : ""}`}>
      <span className="timeline__time">{entry.time ?? ""}</span>
      <span className="timeline__dot" aria-hidden="true"><Icon size={14} /></span>
      <span className="timeline__text">{entry.text}{entry.sub && <span className="muted"> · {entry.sub}</span>}</span>
    </li>
  );
}

function Group({ title, children }: { title: string; children: ReactNode }) {
  return (<><li className="timeline__group">{title}</li>{children}</>);
}

export function TodayTimeline({ events }: { events?: { summary: string; start: string }[] }) {
  const { data, error, reload } = useResource("home:today", async () => {
    const [t, b, p, tr, rn, ch] = await Promise.allSettled([tasks.list(), life.bills(), people.list(), life.travel(), renewals.list(), ahead.recurring()]);
    const ok = <T,>(r: PromiseSettledResult<T>) => (r.status === "fulfilled" ? r.value : undefined);
    const list = ok(t);
    // 12.67.5: when none of it answers, say so, rather than call it an empty day.
    if ([t, b, p, tr, rn, ch].every((r) => r.status === "rejected")) throw (t as PromiseRejectedResult).reason;
    return {
      tasks: list ? [...list.groups.overdue, ...list.groups.today] : [],
      bills: ok(b) ?? [], people: ok(p) ?? [], trips: ok(tr) ?? [], renewals: ok(rn)?.renewals ?? [], charges: ok(ch)?.items ?? [],
    };
  }, { refreshMs: 5 * 60_000, persist: true });
  const [all, setAll] = useState(false);
  const now = new Date();
  const day = buildDay(now, { events, ...data });
  const nowHm = `${pad(now.getHours())}:${pad(now.getMinutes())}`;
  // 12.55: five of each, folded; of the day's times, the ones around now rather than the morning's
  const some = <T,>(list: T[], from = 0) => (all ? list : list.slice(from, from + FOLD));
  const next = day.timed.findIndex((e) => (e.time ?? "") >= nowHm);
  const timed = some(day.timed, Math.max(0, Math.min(next < 0 ? day.timed.length : next - 1, day.timed.length - FOLD)));
  const empty = !day.timed.length && !day.anytime.length && !day.soon.length;
  return (
    <Glass as="section" className="widget timeline" aria-label="Today">
      <header className="widget__head"><CalendarClock aria-hidden="true" /><span>Today</span>
        <span className="widget__source">{now.toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" })}</span>
      </header>
      <NotLoaded res={{ data, error, reload }} what="your day" />
      {empty ? (data || !error) && <p className="muted" style={{ margin: 0 }}>{data ? "Nothing in the calendar or on your list today." : "Loading…"}</p> : (
        <>
        <ul className="timeline__list">
          {timed.map((e) => <Row key={e.key} entry={e} past={(e.time ?? "") < nowHm} />)}
          {day.anytime.length > 0 && <Group title="Any time today">{some(day.anytime).map((e) => <Row key={e.key} entry={e} />)}</Group>}
          {day.soon.length > 0 && <Group title="Coming up">{some(day.soon).map((e) => <Row key={e.key} entry={e} />)}</Group>}
        </ul>
        <ShowMoreToggle open={all} hidden={[day.timed, day.anytime, day.soon].reduce((n, l) => n + Math.max(0, l.length - FOLD), 0)} onToggle={() => setAll(!all)} />
        </>
      )}
    </Glass>
  );
}
