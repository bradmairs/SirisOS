import { List } from "../components/List";
import { useEffect, useState } from "react";
import { ArrowDown, ArrowUp, RotateCcw, Trash2 } from "lucide-react";
import { AUTO_DOCK, DAY_HIDDEN, DAY_WIDGETS, DOCK_CHOICES, SECTION_ORDER, move, schedule, whereZones, type DayPhase, type DayTimes, type HomeSchedule, type TimeOff, type WhereZones } from "../api/home";
import { refreshResource } from "../api/resource";
import { Link } from "react-router-dom";
import { Sheet } from "../components/Sheet";
import { NotLoaded } from "../components/NotLoaded";

const DEFAULT: HomeSchedule = {
  weekday: { morning: "05:00", day: "08:30", evening: "16:30", winddown: "20:00", night: "23:00" },
  weekend: { morning: "05:00", day: "10:00", evening: "17:00", winddown: "20:00", night: "23:00" },
  sections: SECTION_ORDER,
  hidden: DAY_HIDDEN,
  leave_minutes: 30,
  dock: AUTO_DOCK,
};

const PARTS: { phase: DayPhase; label: string }[] = [
  { phase: "morning", label: "Morning" },
  { phase: "work", label: "Work (weekdays)" },
  { phase: "weekend", label: "Weekend daytime" },
  { phase: "evening", label: "Evening" },
  { phase: "winddown", label: "Wind down" },
  { phase: "night", label: "Night" },
];

const TIMES: [keyof DayTimes, string][] = [["morning", "Morning"], ["day", "Work · Daytime"], ["evening", "Evening"], ["winddown", "Wind down"], ["night", "Night"]];

const minutes = (t: string) => Number(t.slice(0, 2)) * 60 + Number(t.slice(3, 5));
const inOrder = (t: DayTimes) => TIMES.every(([k], i) => i === 0 || minutes(t[TIMES[i - 1][0]]) < minutes(t[k]));

/** "Times of day" (4.8, 4.9): when each part of the day starts, weekdays and weekends; and for
 *  each part, which Home sections lead and which widgets show. Saved on the server, so every
 *  device follows it. */
export function HomeTimes({ onClose, onSaved }: { onClose: () => void; onSaved: () => void }) {
  const [plan, setPlan] = useState<HomeSchedule | null>(null);
  const [open, setOpen] = useState<DayPhase | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const [missing, setMissing] = useState<string | null>(null);

  // 12.67.5: if it can't load, it says so; saving the defaults would replace the times you set.
  const load = () => {
    setMissing(null);
    // A schedule from before wind down (4.8) fills in what it doesn't have.
    return schedule.get().then((p) => setPlan({
      ...DEFAULT, ...p,
      weekday: { ...DEFAULT.weekday, ...p.weekday }, weekend: { ...DEFAULT.weekend, ...p.weekend },
      sections: { ...DEFAULT.sections, ...p.sections }, hidden: { ...DEFAULT.hidden, ...p.hidden }, dock: { ...DEFAULT.dock, ...p.dock },
    })).catch((e) => setMissing(e instanceof Error ? e.message : "SirisOS can't be reached."));
  };
  useEffect(() => { void load(); }, []);

  function setTime(kind: "weekday" | "weekend", key: keyof DayTimes, value: string) {
    if (!plan || !/^\d{2}:\d{2}$/.test(value)) return;
    setPlan({ ...plan, [kind]: { ...plan[kind], [key]: value } });
  }
  function reorder(phase: DayPhase, section: string, by: -1 | 1) {
    if (!plan) return;
    setPlan({ ...plan, sections: { ...plan.sections, [phase]: move(plan.sections[phase], section, by) } });
  }
  function toggle(phase: DayPhase, id: string) {
    if (!plan) return;
    const hidden = plan.hidden[phase] ?? [];
    setPlan({ ...plan, hidden: { ...plan.hidden, [phase]: hidden.includes(id) ? hidden.filter((h) => h !== id) : [...hidden, id] } });
  }
  function setDock(phase: DayPhase, slot: "fourth" | "fifth", value: string) {
    if (!plan) return;
    setPlan({ ...plan, dock: { ...plan.dock, [phase]: { ...plan.dock[phase], [slot]: value } } });
  }
  async function save() {
    if (!plan) return;
    if (!inOrder(plan.weekday) || !inOrder(plan.weekend)) {
      setError("Each part of the day needs to start after the one before it.");
      return;
    }
    if (plan.time_off?.some((o) => !o.start || o.end < o.start)) {
      setError("Time off needs a last day on or after its first.");
      return;
    }
    setSaving(true);
    setError(null);
    try {
      await schedule.save(plan);
      onSaved();
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn't save that.");
      setSaving(false);
    }
  }

  return (
    <Sheet label="Times of day" onClose={onClose}>
      <header className="sheet__head">
        <h2 className="sheet__title">Times of day</h2>
        <p className="muted" style={{ margin: 0 }}>When each part of the day starts, and what Home shows in it. Every device follows these.</p>
      </header>
      {!plan ? (missing ? <NotLoaded res={{ error: missing, reload: load }} what="your times of day" /> : <div className="skeleton" style={{ height: 120 }} />) : (
        <>
          <div className="times__grid" role="group" aria-label="Start times">
            <span />
            <span className="times__head">Weekdays</span>
            <span className="times__head">Weekends</span>
            {TIMES.map(([key, label]) => (
              <TimeRow key={key} label={label} weekday={plan.weekday[key]} weekend={plan.weekend[key]}
                onWeekday={(v) => setTime("weekday", key, v)} onWeekend={(v) => setTime("weekend", key, v)} />
            ))}
          </div>
          <p className="muted" style={{ margin: "8px 0 0", fontSize: 13 }}>If you've set each day's hours in Work, those decide when work starts and finishes.</p>
          <p className="muted" style={{ margin: "8px 0 0", fontSize: 13 }}>
            Work and home time follow each day's own working hours once you set them (12.18).{" "}
            <Link to="/work?hours=edit">Set work hours for each day</Link>
          </p>
          <TimeOffList value={plan.time_off ?? []} onChange={(time_off) => setPlan({ ...plan, time_off })} />
          {PARTS.map(({ phase, label }) => {
            const hidden = plan.hidden[phase] ?? [];
            const showing = DAY_WIDGETS.filter((w) => !hidden.includes(w.id)).length;
            return (
              <section key={phase} className="customise__section" aria-label={`${label} order`}>
                <h3 className="section-title" style={{ marginTop: 14 }}>{label}</h3>
                <ul className="customise__list">
                  {plan.sections[phase].map((section, i, all) => (
                    <li key={section} className="customise__row">
                      <span className="customise__label">{section}</span>
                      <button type="button" className="icon-link" disabled={i === 0} onClick={() => reorder(phase, section, -1)} aria-label={`${label}: move ${section} up`}>
                        <ArrowUp size={16} aria-hidden="true" />
                      </button>
                      <button type="button" className="icon-link" disabled={i === all.length - 1} onClick={() => reorder(phase, section, 1)} aria-label={`${label}: move ${section} down`}>
                        <ArrowDown size={16} aria-hidden="true" />
                      </button>
                    </li>
                  ))}
                </ul>
                <button type="button" className="show-more" aria-expanded={open === phase} onClick={() => setOpen(open === phase ? null : phase)}>
                  {open === phase ? "Done choosing" : `Widgets: ${showing} of ${DAY_WIDGETS.length} showing · choose`}
                </button>
                <div className="row times__dock" role="group" aria-label={`${label} tab bar`}>
                  <span className="muted">Tab bar</span>
                  {(["fourth", "fifth"] as const).map((slot) => (
                    <select key={slot} className="field" value={plan.dock[phase]?.[slot] ?? "auto"} onChange={(e) => setDock(phase, slot, e.target.value)}
                      aria-label={`${label}: tab bar ${slot === "fourth" ? "4th" : "5th"} button`}>
                      {DOCK_CHOICES.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
                    </select>
                  ))}
                </div>
                {open === phase && (
                  <div className="times__widgets" role="group" aria-label={`${label} widgets`}>
                    {DAY_WIDGETS.map((w) => (
                      <label key={w.id} className="times__widget">
                        <input type="checkbox" checked={!hidden.includes(w.id)} onChange={() => toggle(phase, w.id)} aria-label={`${label}: show ${w.label}`} />
                        <span>{w.label}</span>
                      </label>
                    ))}
                  </div>
                )}
              </section>
            );
          })}
          <GymAndWork />
          <p className="muted" style={{ margin: "12px 0 0", fontSize: 13 }}>
            Whatever you pick, Home server, Siris apps and Power only show when they need you (the server always on weekends), and the
            car in the evening only when it needs charging. While you're out, Home goes last and protocols are hidden. On the tab
            bar, Automatic is the brief in the morning and Wrap Up from wind down (else Links), then Career at work, Smart Home at
            home and Tasks when you're out; at the gym it's SETSTRA and at work it's Work, whatever the time.
          </p>
          {error && <div className="error-banner" role="alert" style={{ marginTop: 10 }}>{error}</div>}
          <div className="row" style={{ justifyContent: "space-between", marginTop: 18 }}>
            <button type="button" className="button button--small" onClick={() => setPlan({ ...DEFAULT, time_off: plan.time_off })}>
              <RotateCcw size={15} aria-hidden="true" /> Reset
            </button>
            <button type="button" className="button button--small button--primary" onClick={save} disabled={saving}>{saving ? "Saving…" : "Save"}</button>
          </div>
        </>
      )}
    </Sheet>
  );
}

const localDay = (d = new Date()) => d.toLocaleDateString("en-CA");
/** The day after a date, in words: "Wed 6 Jan". */
export function backOn(end: string): string {
  const [y, m, d] = end.split("-").map(Number);
  return new Date(y, m - 1, d + 1).toLocaleDateString("en-AU", { weekday: "short", day: "numeric", month: "short" });
}

/** Days off work: weekdays between the two dates run as a weekend, then go back to normal. Past ones aren't listed. */
function TimeOffList({ value, onChange }: { value: TimeOff[]; onChange: (v: TimeOff[]) => void }) {
  const today = localDay();
  const set = (i: number, o: TimeOff) => onChange(value.map((x, j) => (j === i ? o : x)));
  return (
    <section className="customise__section" aria-label="Time off">
      <h3 className="section-title" style={{ marginTop: 14 }}>Time off</h3>
      <p className="muted" style={{ margin: "0 0 8px", fontSize: 13 }}>Home stays out of work on these days and runs as it does at a weekend. Your work hours don't change.</p>
      {value.map((o, i) => (o.end && o.end < today && o.start <= o.end ? null : (
        <div key={i} className="times__off">
          <label><span>First day</span><input type="date" className="field" value={o.start} onChange={(e) => set(i, { ...o, start: e.target.value })} /></label>
          <label><span>Last day</span><input type="date" className="field" min={o.start} value={o.end} onChange={(e) => set(i, { ...o, end: e.target.value })} /></label>
          <button type="button" className="icon-link" aria-label="Remove this time off" onClick={() => onChange(value.filter((_, j) => j !== i))}><Trash2 size={16} aria-hidden="true" /></button>
          {o.end >= o.start && o.end && <p className="muted">{o.start <= today ? "On now. " : ""}Back to normal on {backOn(o.end)}.</p>}
        </div>
      )))}
      <button type="button" className="button button--small" onClick={() => onChange([...value, { start: today, end: today }])}>Add time off</button>
    </section>
  );
}

function TimeRow({ label, weekday, weekend, onWeekday, onWeekend }: {
  label: string; weekday: string; weekend: string; onWeekday: (v: string) => void; onWeekend: (v: string) => void;
}) {
  return (
    <>
      <span className="times__label">{label}</span>
      <input type="time" className="field times__input" value={weekday} onChange={(e) => onWeekday(e.target.value)} aria-label={`${label}, weekdays`} />
      <input type="time" className="field times__input" value={weekend} onChange={(e) => onWeekend(e.target.value)} aria-label={`${label}, weekends`} />
    </>
  );
}

const PLACE: Record<string, string> = { gym: "At the gym", work: "At work", driving: "Driving", home: "At home", out: "Out" };

/** 12.31: which Home Assistant zones are the gym and which are work, so Home leads with SETSTRA or Work when you're
 * there. Saved as you tap. 12.55: always here, with where you are now or what stops it, and which person is you. */
export function GymAndWork() {
  const [w, setW] = useState<WhereZones | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { whereZones.get().then(setW).catch(() => setW(null)); }, []);
  if (!w || !Array.isArray(w.zones)) return null;

  async function pick(zone: string, as: "gym" | "work" | "") {
    if (!w) return;
    const gym = w.gym.filter((z) => z !== zone), work = w.work.filter((z) => z !== zone);
    if (as === "gym") gym.push(zone);
    if (as === "work") work.push(zone);
    setW({ ...w, gym, work });
    try {
      await whereZones.save(gym, work);
      setW(await whereZones.get());
      refreshResource("home:context");  // and where that makes you now
      setError(null);
    } catch {
      setError("Couldn't save that: try again.");
    }
  }

  async function follow(person: string) {
    if (!w) return;
    try {
      await whereZones.save(w.gym, w.work, person);
      setW(await whereZones.get());
      refreshResource("home:context");
      setError(null);
    } catch {
      setError("Couldn't save that: try again.");
    }
  }

  const people = w.people ?? [];
  return (
    <section className="times__phase" aria-label="Where you are">
      <h3 className="times__label" style={{ margin: "12px 0 4px" }}>Where you are</h3>
      {w.problem ? <p className="tone-warning" role="status" style={{ margin: "0 0 6px", fontSize: 14 }}>{w.problem}</p>
        : w.place && <p style={{ margin: "0 0 6px", fontSize: 14 }}><strong>{PLACE[w.place] ?? w.place}</strong>{w.zone && w.zone.toLowerCase() !== "home" && w.zone !== "not_home" ? ` (${w.zone})` : ""} now.</p>}
      {people.length > 1 && (
        <label className="row" style={{ gap: 8, margin: "0 0 8px", fontSize: 14, whiteSpace: "nowrap" }}>You are
          <select className="field" style={{ width: "auto" }} value={w.person ?? ""} aria-label="Which Home Assistant person is you" onChange={(e) => void follow(e.target.value)}>
            {people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        </label>
      )}
      <p className="muted" style={{ margin: "0 0 6px", fontSize: 13 }}>
        {w.zones.length ? "Your Home Assistant zones. In one marked Gym, Home and the tab bar lead with SETSTRA; Work, with work."
          : !w.problem && "Home Assistant has no zones but home. Add your gym and work there (Settings → Areas, labels & zones → Zones), then say which is which here."}
      </p>
      <List className="items">
        {w.zones.map((z) => {
          const as = w.gym.includes(z) ? "gym" : w.work.includes(z) ? "work" : "";
          return (
            <li key={z} className="item">
              <span className="item__text"><span className="item__title">{z}</span></span>
              <select className="field" value={as} aria-label={`${z} is`} onChange={(e) => void pick(z, e.target.value as "gym" | "work" | "")}>
                <option value="">Somewhere else</option>
                <option value="gym">Gym</option>
                <option value="work">Work</option>
              </select>
            </li>
          );
        })}
      </List>
      {error && <div className="error-banner" role="alert">{error}</div>}
    </section>
  );
}
