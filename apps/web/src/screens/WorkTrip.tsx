import { List } from "../components/List";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { CalendarClock, Gauge } from "lucide-react";
import { useResource } from "../api/resource";
import { carTax, type OdometerState } from "../api/tax";
import { Glass } from "../components/Glass";

/** 12.41.0: the odometer at each end of a work trip. On Home only when a reading's due; on Tax → Car always. */

const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const ampm = (hhmm: string) => {
  const [h, m] = hhmm.split(":").map(Number);
  return `${h % 12 || 12}${m ? `:${String(m).padStart(2, "0")}` : ""} ${h < 12 ? "am" : "pm"}`;
};
const num = (t: string) => { const v = Number(t.replace(/[, ]/g, "")); return t.trim() && Number.isFinite(v) && v >= 0 ? v : null; };
const dayName = (iso: string) => new Date(`${iso}T12:00:00`).toLocaleDateString(undefined, { weekday: "long" });

export function WorkTripCard({ always = false, onChange }: { always?: boolean; onChange?: () => void }) {
  const res = useResource<OdometerState>("car:odometer", () => carTax.odometer(), { staleMs: 60_000 });
  const [km, setKm] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [fixing, setFixing] = useState(false);
  const [fixKm, setFixKm] = useState("");
  const [fixDate, setFixDate] = useState("");
  const s = res.data;
  if (!s || !Array.isArray(s.days)) return null;
  const ask = s.ask;
  const open = s.open;
  if (!always && !ask) return null;
  const ending = ask?.kind === "end" || (!ask && !!open);
  const value = num(km);
  const run = async (fn: () => Promise<OdometerState>, done: string) => {
    setBusy(true); setMsg(null);
    try {
      const next = await fn();
      setKm("");
      setMsg(next.trip ? `Logged: ${next.trip.km.toLocaleString()} km to ${next.trip.destination || "work"}.` : done);
      await res.reload?.(true);
      onChange?.();
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "Couldn't save that.");
    } finally {
      setBusy(false);
    }
  };
  const title = ending ? "End of your work trip" : "Start of your work trip";
  const lead = ending && open
    ? `${open.date === s.today ? "Started" : `Started ${dayName(open.date)}`} at ${open.start_km.toLocaleString()} km. What's the odometer now?`
    : ask?.kind === "start" ? `What's the odometer before you head off${ask.destination ? ` to ${ask.destination}` : ""}?`
    : "Start a work trip with the odometer as you leave, and finish it when you're back.";
  return (
    <Glass as="section" className="widget" aria-label="Work trip odometer">
      <header className="widget__head"><Gauge aria-hidden="true" /><span>{title}</span>
        {!always && <Link to="/tax/car" className="widget__source">Logbook</Link>}</header>
      <p style={{ margin: 0 }}>{lead}</p>
      {!ending && ask?.kind === "start" && ask.last_km != null && <p className="muted" style={{ margin: 0, fontSize: 13 }}>Last reading {ask.last_km.toLocaleString()} km.</p>}
      <form className="row" style={{ gap: 8 }} onSubmit={(e) => {
        e.preventDefault();
        if (value == null) return;
        void run(() => (ending ? carTax.endTrip(value) : carTax.startTrip(value)), "Started. SirisOS will ask for the end reading.");
      }}>
        <input className="field" style={{ flex: 1 }} inputMode="decimal" aria-label={ending ? "End km" : "Start km"} placeholder="Odometer (km)"
          value={km} onChange={(e) => setKm(e.target.value)} />
        <button type="submit" className="button button--small button--primary" disabled={busy || value == null}>{ending ? "Finish trip" : "Start trip"}</button>
      </form>
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        {ask?.kind === "start" && <button type="button" className="button button--small" disabled={busy}
          onClick={() => void run(() => carTax.notDriving(), "No trip today.")}>Not driving today</button>}
        {open && !fixing && <button type="button" className="button button--small" disabled={busy}
          onClick={() => { setFixKm(String(open.start_km)); setFixDate(open.date); setFixing(true); }}>Change the start reading</button>}
        {open && <button type="button" className="button button--small" disabled={busy}
          onClick={() => void run(() => carTax.cancelTrip(), "Dropped the trip started.")}>Drop the start reading</button>}
      </div>
      {open && fixing && (
        <form className="row" style={{ gap: 8, flexWrap: "wrap" }} aria-label="Change the start reading" onSubmit={(e) => {
          e.preventDefault();
          const v = num(fixKm);
          if (v == null) return;
          void run(() => carTax.changeStart({ km: v, date: fixDate }), "Start reading changed.").then(() => setFixing(false));
        }}>
          <input className="field" type="date" aria-label="Start date" value={fixDate} onChange={(e) => setFixDate(e.target.value)} />
          <input className="field" style={{ flex: 1 }} inputMode="decimal" aria-label="Start reading km" value={fixKm} onChange={(e) => setFixKm(e.target.value)} />
          <button type="submit" className="button button--small button--primary" disabled={busy || num(fixKm) == null}>Save</button>
          <button type="button" className="button button--small" onClick={() => setFixing(false)}>Cancel</button>
        </form>
      )}
      {msg && <p className="muted" role="status" style={{ margin: 0, fontSize: 13 }}>{msg}</p>}
    </Glass>
  );
}

/** The days you drive to work, and when to ask for each reading. */
export function TripDays() {
  const res = useResource<OdometerState>("car:odometer", () => carTax.odometer(), { staleMs: 60_000 });
  const [rows, setRows] = useState<{ day: number; start: string; end: string }[] | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const days = res.data?.days;
  useEffect(() => { if (Array.isArray(days)) setRows(days.map(({ day, start, end }) => ({ day, start, end }))); }, [res.data]);  // eslint-disable-line react-hooks/exhaustive-deps
  if (!rows) return null;
  const save = async (next: typeof rows) => {
    setMsg(null);
    try {
      await carTax.setTripDays(next);
      setRows(next);
      await res.reload?.(true);
      setMsg("Saved.");
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "Couldn't save that.");
    }
  };
  const free = DAYS.map((_, i) => i).filter((i) => !rows.some((r) => r.day === i));
  return (
    <Glass as="section" className="widget" aria-label="Work trip days">
      <header className="widget__head"><CalendarClock aria-hidden="true" /><span>Work trip days</span></header>
      <p className="muted" style={{ margin: 0, fontSize: 13 }}>On these days SirisOS asks on Home, and by a notification, for the odometer as you leave and when you're back.</p>
      <List className="items">
        {rows.map((r, i) => (
          <li key={r.day}><div className="item" style={{ gap: 8, flexWrap: "wrap" }}>
            <span className="item__title" style={{ minWidth: 96 }}>{DAYS[r.day]}</span>
            <label style={{ fontSize: 13 }}>Start <input className="field" type="time" aria-label={`${DAYS[r.day]} start reading time`} value={r.start}
              onChange={(e) => setRows(rows.map((x, j) => (j === i ? { ...x, start: e.target.value } : x)))} /></label>
            <label style={{ fontSize: 13 }}>End <input className="field" type="time" aria-label={`${DAYS[r.day]} end reading time`} value={r.end}
              onChange={(e) => setRows(rows.map((x, j) => (j === i ? { ...x, end: e.target.value } : x)))} /></label>
            <button type="button" className="button button--small" aria-label={`Stop asking on ${DAYS[r.day]}`}
              onClick={() => void save(rows.filter((_, j) => j !== i))}>Remove</button>
          </div></li>
        ))}
      </List>
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <button type="button" className="button button--small button--primary" onClick={() => void save(rows)}>Save times</button>
        {free.length > 0 && (
          <select className="field" aria-label="Add a day" value="" onChange={(e) => {
            const day = Number(e.target.value);
            void save([...rows, { day, start: "07:00", end: "18:00" }].sort((a, b) => a.day - b.day));
          }}>
            <option value="">Add a day…</option>
            {free.map((d) => <option key={d} value={d}>{DAYS[d]}</option>)}
          </select>
        )}
      </div>
      <p className="muted" style={{ margin: 0, fontSize: 12 }}>{rows.map((r) => `${DAYS[r.day]}: ${ampm(r.start)} and ${ampm(r.end)}`).join(" · ")}</p>
      {msg && <p className="muted" role="status" style={{ margin: 0, fontSize: 13 }}>{msg}</p>}
    </Glass>
  );
}
