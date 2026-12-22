import { List } from "../components/List";
import { useState } from "react";
import { Link } from "react-router-dom";
import { AlertTriangle, BatteryLow, Bell, Dumbbell, Briefcase, History, House, Repeat, Snail, Utensils } from "lucide-react";
import { ApiError } from "../api/client";
import { refreshResource, useResource } from "../api/resource";
import { ago, jobsApi } from "../api/jobs";
import { plan } from "../api/assist";
import type { HomeContext } from "../api/home";
import { shown, smart, type Change, type DinnerIdea, type NoteVersion } from "../api/smart";
import { Glass } from "../components/Glass";
import { Sheet } from "../components/Sheet";
import { ShowMoreToggle, capped } from "../components/ShowMore";

/**
 * SirisOS 12.12's cards: something's not working, something's not right at home, take it easy (getting sick),
 * where you are, tasks that keep slipping, things you do every so often, what changed, this week's dinners,
 * and the notification log.
 */

const gone = (e: unknown) => e instanceof ApiError && (e.status === 404 || e.status === 503);
const message = (e: unknown, fallback: string) => (e instanceof Error ? e.message : fallback);
const card = { minHeight: 0, marginTop: 14 } as const;

// -- 1. nothing fails silently ------------------------------------------------------------------------------------------

/** Home: a job, a reminder or a feed that's failing or has stopped. Hidden when all is well. */
export function NotWorkingCard() {
  const res = useResource("jobs:overview", () => jobsApi.overview(), { staleMs: 5 * 60_000 });
  const [more, setMore] = useState(false);
  // 12.72: one you don't need any more goes off from here; what you'd miss is said first.
  const [asking, setAsking] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [off, setOff] = useState<string | null>(null);
  const d = res.data;
  async function turnOff(id: string, label: string) {
    setError(null);
    try { res.mutate(await jobsApi.switch(id, false)); setOff(label); }
    catch (e) { setError(e instanceof Error ? e.message : "That didn't work."); }
    finally { setAsking(null); }
  }
  if (!d || (!d.problems && !off)) return null;
  const jobs = d.jobs.filter((j) => j.state === "failing" || j.state === "stale");
  const feeds = d.feeds.filter((f) => f.stale);
  const lines = [
    ...jobs.map((j) => ({ id: j.id, text: j.label, job: j as typeof j | null, why: j.state === "stale" ? `stopped ${ago(j.last_run)}` : j.last_error?.error ?? "failing" })),
    ...feeds.map((f) => ({ id: f.id, text: f.label, job: null, why: `nothing new since ${ago(f.at)}` })),
  ];
  return (
    <Glass as="section" className="widget smart-card" style={card} aria-label="Something's not working">
      <header className="widget__head"><AlertTriangle aria-hidden="true" className="tone-critical" /><span>{d.problems ? "Something's not working" : "Turned off"}</span></header>
      <ul className="items">
        {capped(lines, more, 4).shown.map((l) => (
          <li key={l.id} className="item">
            <span className="item__text"><span className="item__title">{l.text}</span><span className="item__subtitle">{asking === l.id ? l.job?.warning ?? "Turn it off? You can turn it back on in Background jobs." : l.why}</span></span>
            {l.job?.can_switch && (asking === l.id ? (
              <span className="row" style={{ gap: 6, flex: "none" }}>
                <button type="button" className="chip chip--button" onClick={() => turnOff(l.id, l.text)}>Turn off</button>
                <button type="button" className="chip chip--button" onClick={() => setAsking(null)}>Keep</button>
              </span>
            ) : <button type="button" className="chip chip--button" style={{ flex: "none" }} aria-label={`Turn off ${l.text}`} onClick={() => setAsking(l.id)}>Turn off</button>)}
          </li>
        ))}
      </ul>
      <ShowMoreToggle open={more} hidden={capped(lines, more, 4).hidden} onToggle={() => setMore(!more)} />
      {off && <p role="status" style={{ margin: "6px 0 0" }}>{off} is off. Turn it back on in Background jobs.</p>}
      {error && <p role="alert" className="tone-critical" style={{ margin: "6px 0 0" }}>{error}</p>}
      <p style={{ margin: "6px 0 0" }}><Link to="/jobs">See Background jobs</Link></p>
    </Glass>
  );
}

/** Jobs: every notification of the week and what happened to it (sent, held, dropped) and why. */
export function NotificationLog() {
  const res = useResource("push:log", () => smart.log(7), { staleMs: 60_000 });
  const [open, setOpen] = useState<string | null>(null);
  const items = res.data?.items ?? [];
  return (
    <Glass as="section" className="widget smart-card" aria-label="Notifications this week">
      <header className="widget__head"><Bell aria-hidden="true" /><span>Notifications this week</span></header>
      {res.error && !res.data && <p className="muted" style={{ margin: 0 }}>{res.error}</p>}
      {res.data && items.length === 0 && <p className="muted" style={{ margin: 0 }}>None this week.</p>}
      <List className="items">
        {items.slice(0, 40).map((n) => (
          <li key={n.key}>
            <button type="button" className="item item--button" aria-expanded={open === n.key} onClick={() => setOpen(open === n.key ? null : n.key)}>
              <span className="item__text">
                <span className="item__title">{n.title ?? n.label}</span>
                <span className="item__subtitle">{n.label} · {n.outcome} · {ago(n.at)}</span>
              </span>
            </button>
            {open === n.key && (
              <ol className="job-detail" style={{ paddingLeft: 22 }}>
                {n.steps.map((s, i) => <li key={i}>{new Date(s.at).toLocaleString(undefined, { weekday: "short", hour: "numeric", minute: "2-digit" })}: {s.why}</li>)}
              </ol>
            )}
          </li>
        ))}
      </List>
    </Glass>
  );
}

// -- 12. something's not right at home -----------------------------------------------------------------------------------

export function HomeWatchCard() {
  const res = useResource("home:watch", () => smart.homeWatch().catch((e) => { if (gone(e)) return null; throw e; }), { staleMs: 60_000, refreshMs: 5 * 60_000 });
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const alerts = res.data?.alerts ?? [];
  if (!alerts.length) return null;
  async function normal(key: string) {
    setBusy(key);
    setError(null);
    try {
      await smart.normal(key);
      refreshResource("home:watch");
    } catch (e) {
      setError(message(e, "That didn't save."));
    } finally {
      setBusy(null);
    }
  }
  return (
    <Glass as="section" className="widget smart-card" style={card} aria-label="Something's not right at home" id="home-watch">
      <header className="widget__head"><House aria-hidden="true" className={alerts.some((a) => a.urgent) ? "tone-critical" : "tone-warning"} /><span>Something's not right at home</span></header>
      <List className="items">
        {alerts.map((a) => (
          <li key={a.key} className="item" style={{ alignItems: "flex-start" }}>
            <span className="item__text">
              <span className="item__title">{a.title}</span>
              <span className="item__subtitle">{a.body} · {ago(a.since)}</span>
            </span>
            {a.kind !== "leak" && (
              <button type="button" className="button button--small" disabled={busy === a.key} onClick={() => void normal(a.key)}>That's normal</button>
            )}
          </li>
        ))}
      </List>
      {error && <div className="error-banner" role="alert">{error}</div>}
    </Glass>
  );
}

// -- 13. getting sick ------------------------------------------------------------------------------------------------------

export function TakeItEasyCard() {
  const res = useResource("assist:plan", () => plan.today(), { staleMs: 5 * 60_000 });
  const sick = res.data?.sick;
  if (!sick?.length) return null;
  return (
    <Glass as="section" className="widget smart-card" style={card} aria-label="Take it easy">
      <header className="widget__head"><BatteryLow aria-hidden="true" className="tone-warning" /><span>Take it easy today</span></header>
      <p style={{ margin: 0 }}>Your body may be fighting something off: {sick.join(", ")}.</p>
      <p className="muted" style={{ margin: "4px 0 0", fontSize: 14 }}>Today's plan is a light one, the training plan rests and SETSTRA suggests a rest day. Drink water and get an early night.</p>
    </Glass>
  );
}

// -- 15. where you are -----------------------------------------------------------------------------------------------------

const HERE: Record<string, { title: string; text: string; to: string; go: string; Icon: typeof Dumbbell }> = {
  gym: { title: "At the gym", text: "Your workout is ready.", to: "/gym", go: "Open SETSTRA", Icon: Dumbbell },
  work: { title: "At work", text: "Today's meetings and work tasks are first.", to: "/work", go: "Open Work", Icon: Briefcase },
};

export function HereCard({ where }: { where: HomeContext["where"] }) {
  const h = where && HERE[where.place];
  // NEXT_VERSION: once the workout's finished in My SETSTRA, "Your workout is ready" has nothing left to say.
  if (!h || (where?.place === "gym" && where.workout_done)) return null;
  return (
    <Glass as="section" className="widget smart-card" style={card} aria-label={h.title}>
      <header className="widget__head"><h.Icon aria-hidden="true" /><span>{h.title}{where?.zone ? ` · ${where.zone}` : ""}</span></header>
      <p style={{ margin: 0 }}>{h.text}{where?.since ? ` Since ${new Date(where.since).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" })}.` : ""}</p>
      {h.go && <p style={{ margin: "6px 0 0" }}><Link to={h.to}>{h.go}</Link></p>}
    </Glass>
  );
}

/** The ids `lead` names first, in its order; the rest keep theirs. */
export function leadFirst<T extends { id: string }>(slots: T[], lead: string[] | undefined): T[] {
  if (!lead?.length) return slots;
  const rank = (id: string) => { const i = lead.indexOf(id); return i < 0 ? lead.length : i; };
  return slots.map((s, i) => ({ s, i })).sort((a, b) => rank(a.s.id) - rank(b.s.id) || a.i - b.i).map(({ s }) => s);
}

// -- 10. tasks that keep slipping --------------------------------------------------------------------------------------------

export function SlippingCard({ onChanged }: { onChanged?: () => void }) {
  const res = useResource("tasks:slipping", () => smart.slipping(), { staleMs: 60_000 });
  const [steps, setSteps] = useState<Record<string, string>>({});
  const [small, setSmall] = useState<string | null>(null);
  const [more, setMore] = useState(false);
  const [done, setDone] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const items = res.data?.items ?? [];
  if (!items.length && !done) return null;
  async function act(id: string, action: "today" | "smaller" | "drop") {
    setError(null);
    try {
      const r = await smart.triage(id, action, action === "smaller" ? steps[id] : undefined);
      setDone(r.text);
      setSmall(null);
      refreshResource("tasks:slipping");
      onChanged?.();
    } catch (e) {
      setError(message(e, "That didn't save."));
    }
  }
  return (
    <Glass as="section" className="widget smart-card" style={card} aria-label="Keeps slipping" id="slipping">
      <header className="widget__head"><Snail aria-hidden="true" /><span>Keeps slipping</span></header>
      {done && <p className="tone-good" role="status" style={{ margin: 0 }}>{done}</p>}
      <ul className="items">
        {capped(items, more, 5).shown.map((t) => (
          <li key={t.id} style={{ display: "grid", gap: 6, padding: "8px 0" }}>
            <span className="item__text"><span className="item__title">{t.title}</span><span className="item__subtitle">{t.why}</span></span>
            {small === t.id ? (
              <form className="row" style={{ gap: 6, flexWrap: "wrap" }} onSubmit={(e) => { e.preventDefault(); void act(t.id, "smaller"); }}>
                <input className="field field--small" style={{ flex: "1 1 200px" }} aria-label="A first step" value={steps[t.id] ?? t.step} onChange={(e) => setSteps({ ...steps, [t.id]: e.target.value })} />
                <button type="submit" className="button button--small button--primary">Do this today</button>
                <button type="button" className="button button--small" onClick={() => setSmall(null)}>Cancel</button>
              </form>
            ) : (
              <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
                <button type="button" className="button button--small button--primary" onClick={() => void act(t.id, "today")}>Do it today</button>
                <button type="button" className="button button--small" onClick={() => setSmall(t.id)}>Make it smaller</button>
                <button type="button" className="button button--small" onClick={() => void act(t.id, "drop")}>Let it go</button>
              </div>
            )}
          </li>
        ))}
      </ul>
      <ShowMoreToggle open={more} hidden={capped(items, more, 5).hidden} onToggle={() => setMore(!more)} />
      {error && <div className="error-banner" role="alert">{error}</div>}
    </Glass>
  );
}

// -- 4. things you do every so often ------------------------------------------------------------------------------------------

export function RepeatsCard({ onChanged }: { onChanged?: () => void }) {
  const res = useResource("tasks:repeats", () => smart.repeats(), { staleMs: 10 * 60_000 });
  const [more, setMore] = useState(false);
  const [done, setDone] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const items = res.data?.items ?? [];
  if (!items.length && !done) return null;
  async function act(id: string, make: boolean) {
    setError(null);
    try {
      if (make) setDone((await smart.makeRepeat(id)).text);
      else await smart.notAThing(id);
      refreshResource("tasks:repeats");
      if (make) onChanged?.();
    } catch (e) {
      setError(message(e, "That didn't save."));
    }
  }
  return (
    <Glass as="section" className="widget smart-card" style={card} aria-label="Things you do every so often" id="repeats">
      <header className="widget__head"><Repeat aria-hidden="true" /><span>Things you do every so often</span></header>
      {done && <p className="tone-good" role="status" style={{ margin: 0 }}>{done}</p>}
      <ul className="items">
        {capped(items, more, 4).shown.map((r) => (
          <li key={r.id} style={{ display: "grid", gap: 6, padding: "8px 0" }}>
            <span className="item__text">
              <span className="item__title">{r.title}: every {r.gap}?</span>
              <span className="item__subtitle">{r.why} Next would be {new Date(`${r.next}T12:00`).toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" })}.</span>
            </span>
            <div className="row" style={{ gap: 6 }}>
              <button type="button" className="button button--small button--primary" onClick={() => void act(r.id, true)}>Make it repeating</button>
              <button type="button" className="button button--small" onClick={() => void act(r.id, false)}>Not a thing</button>
            </div>
          </li>
        ))}
      </ul>
      <ShowMoreToggle open={more} hidden={capped(items, more, 4).hidden} onToggle={() => setMore(!more)} />
      {error && <div className="error-banner" role="alert">{error}</div>}
    </Glass>
  );
}

// -- 7. what changed? -----------------------------------------------------------------------------------------------------------

const when = (iso: string) => new Date(iso).toLocaleString(undefined, { weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });

/** A button that opens what changed on a task ("sirisos:…") or a budget line ("budget:…"), with undo. */
export function WhatChanged({ refKey, label, onUndone, icon }: { refKey: string; label: string; onUndone?: () => void; icon?: boolean }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      {icon
        ? <button type="button" className="icon-link" onClick={() => setOpen(true)} aria-label={`What changed: ${label}`} title="What changed?"><History size={15} aria-hidden="true" /></button>
        : <button type="button" className="button button--small" onClick={() => setOpen(true)}><History size={14} aria-hidden="true" /> What changed?</button>}
      {open && <Sheet label={`What changed: ${label}`} onClose={() => setOpen(false)}><ChangeList refKey={refKey} onUndone={onUndone} /></Sheet>}
    </>
  );
}

function ChangeList({ refKey, onUndone }: { refKey: string; onUndone?: () => void }) {
  const res = useResource(`history:${refKey}`, () => smart.history(refKey), { staleMs: 0 });
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  async function undo(c: Change) {
    setError(null);
    try {
      setNote((await smart.undo(c.id)).text);
      refreshResource(`history:${refKey}`);
      onUndone?.();
    } catch (e) {
      setError(message(e, "That couldn't be undone."));
    }
  }
  const items = res.data?.items ?? [];
  return (
    <div className="stack">
      <h2 className="section-title" style={{ marginTop: 0 }}>What changed?</h2>
      {note && <p className="tone-good" role="status" style={{ margin: 0 }}>{note}</p>}
      {res.data && !items.length && <p className="muted">No changes recorded yet. SirisOS 12.12 started keeping them.</p>}
      <List className="items">
        {items.map((c) => (
          <li key={c.id} className="item" style={{ alignItems: "flex-start" }}>
            <span className="item__text">
              <span className="item__title">{refKey.startsWith("kind:") ? `${c.label}: ` : ""}{c.field === "added" ? "Added" : c.field === "removed" ? "Removed" : `${c.field} ${shown(c.before)} → ${shown(c.after)}`}</span>
              <span className="item__subtitle">{when(c.at)} · {c.by}{c.why ? ` · ${c.why}` : ""}</span>
            </span>
            {(c.undoable ?? !["added", "removed"].includes(c.field)) && <button type="button" className="button button--small" onClick={() => void undo(c)}>Undo</button>}
          </li>
        ))}
      </List>
      {error && <div className="error-banner" role="alert">{error}</div>}
    </div>
  );
}

/** A Siris note's changes from its git history, with "Put this version back". */
export function NoteHistoryButton({ title, onRestored }: { title: string; onRestored?: () => void }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" className="chip chip--button" onClick={() => setOpen(true)}><History size={12} aria-hidden="true" /> What changed?</button>
      {open && <Sheet label={`What changed: ${title}`} onClose={() => setOpen(false)}><NoteVersions title={title} onRestored={onRestored} /></Sheet>}
    </>
  );
}

function NoteVersions({ title, onRestored }: { title: string; onRestored?: () => void }) {
  const res = useResource(`note-history:${title}`, () => smart.noteHistory(title), { staleMs: 0 });
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  async function restore(v: NoteVersion) {
    if (!window.confirm(`Put "${title}" back as it was on ${when(v.at)}? Today's version stays in its history.`)) return;
    setError(null);
    try {
      await smart.restoreNote(title, v.commit);
      setNote(`Put back as it was on ${when(v.at)}.`);
      refreshResource(`note-history:${title}`);
      onRestored?.();
    } catch (e) {
      setError(message(e, "That couldn't be put back."));
    }
  }
  const changes = res.data?.changes ?? [];
  return (
    <div className="stack">
      <h2 className="section-title" style={{ marginTop: 0 }}>What changed?</h2>
      {res.error && !res.data && <p className="muted">{res.error}</p>}
      {note && <p className="tone-good" role="status" style={{ margin: 0 }}>{note}</p>}
      <List className="items">
        {changes.map((v, i) => (
          <li key={v.commit} style={{ display: "grid", gap: 4, padding: "8px 0" }}>
            <span className="item__title">{v.message || "Edited"}</span>
            <span className="item__subtitle muted">{when(v.at)}</span>
            {v.added.map((l, j) => <code key={`a${j}`} className="diff diff--add">+ {l}</code>)}
            {v.removed.map((l, j) => <code key={`r${j}`} className="diff diff--del">− {l}</code>)}
            {!!v.more && <span className="muted" style={{ fontSize: 12 }}>and {v.more} more lines</span>}
            {i > 0 && <button type="button" className="button button--small" style={{ justifySelf: "start" }} onClick={() => void restore(v)}>Put this version back</button>}
          </li>
        ))}
      </List>
      {error && <div className="error-banner" role="alert">{error}</div>}
    </div>
  );
}

// -- 8. smarter dinners -----------------------------------------------------------------------------------------------------------

export function SuggestWeek({ start, onAccepted }: { start?: string; onAccepted?: () => void }) {
  const [plan, setPlan] = useState<DinnerIdea[] | null>(null);
  const [why, setWhy] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function suggest() {
    setBusy(true);
    setError(null);
    try {
      const r = await smart.dinners(start);
      setPlan(r.suggestions);
      setWhy(r.suggestions.length ? null : r.why ?? "Every night this week has a dinner already.");
    } catch (e) {
      setError(message(e, "Couldn't suggest dinners."));
    } finally {
      setBusy(false);
    }
  }
  async function accept(items: DinnerIdea[]) {
    setBusy(true);
    setError(null);
    try {
      await smart.acceptDinners(items, start);
      setPlan((p) => (p ?? []).filter((x) => !items.includes(x)));
      onAccepted?.();
    } catch (e) {
      setError(message(e, "That didn't save."));
    } finally {
      setBusy(false);
    }
  }
  const day = (d: string) => new Date(`${d}T12:00`).toLocaleDateString(undefined, { weekday: "long" });
  return (
    <Glass as="section" className="widget smart-card" style={card} aria-label="Suggest the week">
      <header className="widget__head"><Utensils aria-hidden="true" /><span>Suggest the week</span></header>
      {!plan && <p className="muted" style={{ margin: 0, fontSize: 14 }}>A dinner for each empty night: nothing you've had lately, quick ones on busy evenings, and dishes that share ingredients.</p>}
      {why && <p className="muted" style={{ margin: 0 }}>{why}</p>}
      {plan && plan.length > 0 && (
        <List className="items">
          {plan.map((p) => (
            <li key={p.date} className="item" style={{ alignItems: "flex-start" }}>
              <span className="item__text">
                <span className="item__title">{day(p.date)}: {p.title}{p.quick ? " ⚡" : ""}</span>
                {p.why && <span className="item__subtitle">{p.why}</span>}
              </span>
              <button type="button" className="button button--small" disabled={busy} onClick={() => void accept([p])}>Add</button>
            </li>
          ))}
        </List>
      )}
      <div className="row" style={{ gap: 6, marginTop: 6 }}>
        {plan && plan.length > 0
          ? <button type="button" className="button button--small button--primary" disabled={busy} onClick={() => void accept(plan)}>Accept all</button>
          : null}
        <button type="button" className="button button--small" disabled={busy} onClick={() => void suggest()}>{plan ? "Suggest again" : "Suggest the week"}</button>
      </div>
      {error && <div className="error-banner" role="alert">{error}</div>}
    </Glass>
  );
}
