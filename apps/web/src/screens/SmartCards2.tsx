import { SirisStar } from "../components/SirisStar";
import { List } from "../components/List";
import { useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { BadgeCheck, BookOpen, CalendarClock, CircleHelp, Gamepad2, HandCoins, History, Link2, MessageCircleQuestion, Moon, Plane,
  Popcorn, Scale, Undo2, Zap } from "lucide-react";
import { refreshResource, useResource } from "../api/resource";
import { plan } from "../api/assist";
import { ago } from "../api/jobs";
import { smart2, type CheckResult, type DecisionDue, type LifeAnswer, type SmartHome } from "../api/smart2";
import { Glass } from "../components/Glass";
import { RankBars } from "../components/Charts";
import { NotLoaded } from "../components/NotLoaded";

/** SirisOS 12.14's cards and screens. */

const card = { minHeight: 0, marginTop: 14 } as const;
const message = (e: unknown, fallback: string) => (e instanceof Error ? e.message : fallback);
const money = (v: number) => `$${v.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const day = (iso: string) => new Date(`${iso.slice(0, 10)}T12:00`).toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" });

export function useSmartHome() {
  return useResource<SmartHome>("smart:home", () => smart2.home(), { staleMs: 10 * 60_000 });
}

/** All of Home's 12.14 cards, each shown only when it has something. */
export function SmartHomeCards() {
  const res = useSmartHome();
  const d = res.data;
  if (!d) return null;
  return (
    <>
      <SpendingChecksCard items={d.spending} />
      <TogetherCard items={d.together} />
      <DecisionsCard items={d.decisions} />
      {d.trip_recap && <TripRecapCard recap={d.trip_recap} />}
      {d.energy && <EnergyCard story={d.energy} />}
      {d.year_ago && <YearAgoCard y={d.year_ago} />}
    </>
  );
}

// -- 9. an early night --------------------------------------------------------------------------------------------------

export function EarlyNightCard() {
  const res = useResource("assist:plan", () => plan.today(), { staleMs: 5 * 60_000 });
  const s = res.data?.sleep;
  if (!s) return null;
  return (
    <Glass as="section" className="widget smart-card" style={card} aria-label="An early night">
      <header className="widget__head"><Moon aria-hidden="true" /><span>An early night</span></header>
      <p style={{ margin: 0 }}>You're {s.debt_h} hours short on sleep this week, so today's plan winds down at {s.winddown}{s.bedtime ? `, for bed by ${s.bedtime}` : ""}.</p>
      {s.late.length > 0 && (
        <p className="muted" style={{ margin: "4px 0 0", fontSize: 14 }}>
          {s.late.map((e) => `${e.title} (${e.start}–${e.end})`).join(", ")} run{s.late.length === 1 ? "s" : ""} past that: move {s.late.length === 1 ? "it" : "them"} if you can.
        </p>
      )}
    </Glass>
  );
}

// -- 7. did you mean to? ---------------------------------------------------------------------------------------------------

export function SpendingChecksCard({ items }: { items: SmartHome["spending"] }) {
  const [gone, setGone] = useState<string[]>([]);
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const shown = items.filter((i) => !gone.includes(i.id));
  if (!shown.length && !note) return null;
  async function act(id: string, how: "fine" | "cancel") {
    setError(null);
    try {
      setNote((await (how === "fine" ? smart2.fine(id) : smart2.cancel(id))).text);
      setGone((g) => [...g, id]);
      refreshResource("smart:home");
    } catch (e) {
      setError(message(e, "That didn't save."));
    }
  }
  return (
    <Glass as="section" className="widget smart-card" style={card} aria-label="Did you mean to?" id="checks">
      <header className="widget__head"><HandCoins aria-hidden="true" className="tone-warning" /><span>Did you mean to?</span></header>
      {note && <p className="tone-good" role="status" style={{ margin: 0 }}>{note}</p>}
      <List className="items">
        {shown.map((f) => (
          <li key={f.id} style={{ display: "grid", gap: 6, padding: "8px 0" }}>
            <span className="item__text"><span className="item__title">{f.title}</span><span className="item__subtitle">{day(f.date)} · {f.why}</span></span>
            <div className="row" style={{ gap: 6 }}>
              <button type="button" className="button button--small" onClick={() => void act(f.id, "fine")}>That's fine</button>
              <button type="button" className="button button--small button--primary" onClick={() => void act(f.id, "cancel")}>Cancel it</button>
            </div>
          </li>
        ))}
      </List>
      {error && <div className="error-banner" role="alert">{error}</div>}
    </Glass>
  );
}

/** Budget: every check, not just Home's three. */
export function SpendingChecksBudget() {
  const res = useResource("spending:checks", () => smart2.spendingChecks(), { staleMs: 5 * 60_000 });
  return <SpendingChecksCard items={res.data?.items ?? []} />;
}

// -- 5. usually comes next -----------------------------------------------------------------------------------------------

export function TogetherCard({ items }: { items: SmartHome["together"] }) {
  const [gone, setGone] = useState<string[]>([]);
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const shown = items.filter((i) => !gone.includes(i.id));
  if (!shown.length && !note) return null;
  async function act(id: string, add: boolean) {
    setError(null);
    try {
      if (add) setNote((await smart2.togetherTask(id)).text);
      else await smart2.notRelated(id);
      setGone((g) => [...g, id]);
    } catch (e) {
      setError(message(e, "That didn't save."));
    }
  }
  return (
    <Glass as="section" className="widget smart-card" style={card} aria-label="Usually comes next" id="together">
      <header className="widget__head"><Link2 aria-hidden="true" /><span>Usually comes next</span></header>
      {note && <p className="tone-good" role="status" style={{ margin: 0 }}>{note}</p>}
      <List className="items">
        {shown.map((t) => (
          <li key={t.id} style={{ display: "grid", gap: 6, padding: "8px 0" }}>
            <span className="item__text"><span className="item__title">{t.task}?</span><span className="item__subtitle">{t.text}</span></span>
            <div className="row" style={{ gap: 6 }}>
              <button type="button" className="button button--small button--primary" onClick={() => void act(t.id, true)}>Add it as a task</button>
              <button type="button" className="button button--small" onClick={() => void act(t.id, false)}>Not related</button>
            </div>
          </li>
        ))}
      </List>
      {error && <div className="error-banner" role="alert">{error}</div>}
    </Glass>
  );
}

// -- 13. how did it turn out? ---------------------------------------------------------------------------------------------

export function DecisionsCard({ items }: { items: DecisionDue[] }) {
  const [gone, setGone] = useState<string[]>([]);
  const [text, setText] = useState("");
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const d = items.find((i) => !gone.includes(i.id));
  if (!d && !note) return null;
  async function save(e: FormEvent) {
    e.preventDefault();
    if (!d || !text.trim()) return;
    setBusy(true);
    setError(null);
    try {
      setNote((await smart2.answer(d.id, text.trim())).text);
      setGone((g) => [...g, d.id]);
      setText("");
    } catch (err) {
      setError(message(err, "That didn't save."));
    } finally {
      setBusy(false);
    }
  }
  async function later(skip: boolean) {
    if (!d) return;
    await smart2.later(d.id, skip).catch(() => undefined);
    setGone((g) => [...g, d.id]);
  }
  return (
    <Glass as="section" className="widget smart-card" style={card} aria-label="How did it turn out?">
      <header className="widget__head"><Scale aria-hidden="true" /><span>How did it turn out?</span></header>
      {note && <p className="tone-good" role="status" style={{ margin: 0 }}>{note}</p>}
      {d && (
        <form className="stack" style={{ gap: 6 }} onSubmit={save}>
          <p style={{ margin: 0 }}>{d.question}</p>
          <p className="muted" style={{ margin: 0, fontSize: 12 }}>Decided {day(d.date)} · from the Decision Log</p>
          <textarea className="field field--small" rows={2} value={text} onChange={(e) => setText(e.target.value)} aria-label="How it turned out" placeholder="It worked out because…" />
          <div className="row" style={{ gap: 6 }}>
            <button type="submit" className="button button--small button--primary" disabled={busy || !text.trim()}>Save to Siris</button>
            <button type="button" className="button button--small" onClick={() => void later(false)}>Not now</button>
            <button type="button" className="button button--small button--quiet" onClick={() => void later(true)}>Skip</button>
          </div>
        </form>
      )}
      {error && <div className="error-banner" role="alert">{error}</div>}
    </Glass>
  );
}

// -- 8. the week's power -----------------------------------------------------------------------------------------------------

export function EnergyCard({ story }: { story: NonNullable<SmartHome["energy"]> }) {
  const change = story.change_pct;
  return (
    <Glass as="section" className="widget smart-card" style={card} aria-label="Your week's power" id="energy">
      <header className="widget__head"><Zap aria-hidden="true" /><span>Your week's power</span></header>
      <p style={{ margin: 0 }}>
        <strong>{story.kwh} kWh</strong>{story.cost != null ? ` (${money(story.cost)})` : ""}
        {change != null && (change === 0 ? ", the same as last week." : `, ${Math.abs(change)}% ${change > 0 ? "more" : "less"} than last week.`)}
        {story.estimated ? " Some days were estimated." : ""}
      </p>
      {story.top.length > 0 && (
        <List className="items" aria-label="What used the most">
          {story.top.map((t) => (
            <li key={t.name} className="item">
              <span className="item__text"><span className="item__title">{t.name}</span>
                {(t.cost != null || t.last_kwh != null) && (
                  <span className="item__subtitle">{[t.cost != null ? money(t.cost) : null, t.last_kwh != null ? `${t.last_kwh.toFixed(1)} kWh last week` : null].filter(Boolean).join(" · ")}</span>
                )}</span>
              <strong>{t.kwh.toFixed(1)} kWh</strong>
            </li>
          ))}
        </List>
      )}
      {story.tip && <p className="muted" style={{ margin: "6px 0 0", fontSize: 14 }}>{story.tip}</p>}
      {story.whole_house === false && (
        <p className="muted" style={{ margin: "6px 0 0", fontSize: 13 }}>
          {story.devices === 1 ? "This covers the one device that measures its power" : `This covers the ${story.devices} devices that measure their power`}, not the whole house.
        </p>
      )}
    </Glass>
  );
}

// -- 11. a year ago ---------------------------------------------------------------------------------------------------------

export function YearAgoCard({ y }: { y: NonNullable<SmartHome["year_ago"]> }) {
  if (!y.lines.length && !y.notes.length && !y.decisions.length) return null;
  return (
    <Glass as="section" className="widget smart-card" style={card} aria-label="One year ago this week">
      <header className="widget__head"><History aria-hidden="true" /><span>One year ago this week</span></header>
      <List className="items">
        {y.lines.map((l, i) => (
          <li key={`l${i}`}><Link to={l.url} className="item item--button" style={{ textDecoration: "none", color: "inherit" }}>
            <span className="item__text"><span className="item__title">{l.text}</span><span className="item__subtitle">{day(l.day)}</span></span></Link></li>
        ))}
        {y.decisions.map((d, i) => (
          <li key={`d${i}`} className="item"><span className="item__text"><span className="item__title">You decided: {d.text.split(" *Why:*")[0]}</span><span className="item__subtitle">{day(d.date)}</span></span></li>
        ))}
        {y.notes.map((n) => (
          <li key={n.title}><Link to={`/brain?q=${encodeURIComponent(n.title)}`} className="item item--button" style={{ textDecoration: "none", color: "inherit" }}>
            <span className="item__text"><span className="item__title">{n.title}</span><span className="item__subtitle">{n.ago ?? ""}{n.text ? ` · ${n.text.slice(0, 140)}` : ""}</span></span></Link></li>
        ))}
      </List>
    </Glass>
  );
}

// -- 14. this weekend -----------------------------------------------------------------------------------------------------

/** 12.15.2: the picks as an ordinary Home widget, among the others in Today (Customise Home moves or hides it). */
export function PicksWidget() {
  const d = useSmartHome().data;
  return d?.picks ? <PicksCard p={d.picks} /> : null;
}

/** Compact: three to watch, two to play, two to read, each on one line; "More" shows the rest. */
export function PicksCard({ p }: { p: NonNullable<SmartHome["picks"]> }) {
  const [more, setMore] = useState(false);
  if (p.guest_mode || (!p.watch.length && !p.play.length && !p.read.length)) return null;
  const n = (k: number, all: number) => (more ? all : k);
  const hidden = Math.max(0, p.watch.length - 3) + Math.max(0, p.play.length - 2) + Math.max(0, p.read.length - 2);
  return (
    <Glass as="section" className="widget picks-card" aria-label="Watch, play and read" id="picks">
      <header className="widget__head"><Popcorn aria-hidden="true" /><span>Watch, play, read</span></header>
      {p.watch.length > 0 && <>
        <h3 className="smart-sub"><Popcorn size={14} aria-hidden="true" /> Watch</h3>
        <List className="items">{p.watch.slice(0, n(3, 5)).map((w) => (
          <li key={w.title} className="item"><span className="item__text"><span className="item__title">{w.title}{w.match ? " ★" : ""}</span>
            <span className="item__subtitle">{w.why}{w.when ? ` · ${day(w.when)}` : ""}</span></span></li>))}</List>
      </>}
      {p.play.length > 0 && <>
        <h3 className="smart-sub"><Gamepad2 size={14} aria-hidden="true" /> Play</h3>
        <List className="items">{p.play.slice(0, n(2, 3)).map((s) => (
          <li key={s.url}><a className="item item--button" href={s.url} target="_blank" rel="noreferrer" style={{ textDecoration: "none", color: "inherit" }}>
            <span className="item__text"><span className="item__title">{s.title}</span><span className="item__subtitle">{s.source}</span></span></a></li>))}</List>
      </>}
      {p.read.length > 0 && <>
        <h3 className="smart-sub"><BookOpen size={14} aria-hidden="true" /> Read</h3>
        <List className="items">{p.read.slice(0, n(2, 3)).map((s) => (
          <li key={s.url}><a className="item item--button" href={s.url} target="_blank" rel="noreferrer" style={{ textDecoration: "none", color: "inherit" }}>
            <span className="item__text"><span className="item__title">{s.title}</span><span className="item__subtitle">{s.source}</span></span></a></li>))}</List>
      </>}
      {hidden > 0 && <button type="button" className="show-more" style={{ alignSelf: "flex-start" }} onClick={() => setMore(!more)}>{more ? "Fewer" : "More"}</button>}
    </Glass>
  );
}

// -- 15. the trip, after ---------------------------------------------------------------------------------------------------

export function TripRecapCard({ recap }: { recap: NonNullable<SmartHome["trip_recap"]> }) {
  return (
    <Glass as="section" data-feature-skip className="widget smart-card" style={card} aria-label={`${recap.destination}, looking back`}>
      <header className="widget__head"><Plane aria-hidden="true" /><span>{recap.destination}, looking back</span></header>
      <p style={{ margin: 0 }}>
        {recap.days} days, {day(recap.start)} to {day(recap.end)}.
        {recap.walks.length ? ` ${recap.walks.length} walk${recap.walks.length === 1 ? "" : "s"}${recap.photos ? ` and ${recap.photos} photos` : ""}.` : ""}
        {recap.workouts ? ` ${recap.workouts} workout${recap.workouts === 1 ? "" : "s"}.` : ""}
        {recap.spent ? ` Spent ${money(recap.spent)}${recap.top_shops[0] ? `, most at ${recap.top_shops[0].shop}` : ""}.` : ""}
      </p>
      {recap.walks.length > 0 && <List className="items">{recap.walks.map((w) => (
        <li key={`${w.day}${w.title}`} className="item"><span className="item__text"><span className="item__title">{w.title}</span><span className="item__subtitle">{day(w.day)}{w.detail ? ` · ${w.detail}` : ""}</span></span></li>))}</List>}
      <p style={{ margin: "6px 0 0" }}><Link to="/trails">See the walks</Link> · <Link to="/budget">See the spending</Link></p>
    </Glass>
  );
}

// -- 1. check it live --------------------------------------------------------------------------------------------------------

const MARK: Record<CheckResult["state"], { text: string; cls: string }> = {
  ok: { text: "✓", cls: "tone-good" }, warn: { text: "!", cls: "tone-warning" }, fail: { text: "✗", cls: "tone-critical" }, skip: { text: "·", cls: "muted" },
};

export function LiveCheckCard() {
  const res = useResource("livecheck", () => smart2.liveCheck(), { staleMs: 60_000 });
  const [running, setRunning] = useState(false);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const d = res.data;
  async function run() {
    setRunning(true);
    setError(null);
    try {
      res.mutate?.(await smart2.runLiveCheck());
    } catch (e) {
      setError(message(e, "The checks didn't run."));
    } finally {
      setRunning(false);
    }
  }
  async function tick(id: string, ok: boolean) {
    try {
      res.mutate?.(await smart2.tick(id, ok, notes[id] ?? ""));
    } catch (e) {
      setError(message(e, "That didn't save."));
    }
  }
  return (
    <Glass as="section" className="widget smart-card" style={{ minHeight: 0, marginTop: 16 }} aria-label="Check it live" id="livecheck">
      <header className="widget__head"><BadgeCheck aria-hidden="true" /><span>Check it live</span></header>
      <p className="muted" style={{ margin: 0, fontSize: 14 }}>Everything that's only been tried with stand-ins, tried for real: on the server here, and on your phone below.</p>
      <div className="row" style={{ gap: 8, marginTop: 8, alignItems: "center" }}>
        <button type="button" className="button button--small button--primary" disabled={running} onClick={() => void run()}>{running ? "Checking… (up to a minute)" : "Run the checks"}</button>
        {d?.ran && <span className="muted" style={{ fontSize: 13 }}>Last run {ago(d.ran)}: {d.counts.ok ?? 0} fine, {d.counts.warn ?? 0} worth a look, {d.counts.fail ?? 0} broken</span>}
      </div>
      {d && d.results.length > 0 && (
        <List className="items" aria-label="Server checks">
          {d.results.map((r, i) => (
            <li key={`${r.name}${i}`} className="item" style={{ alignItems: "flex-start" }}>
              <span className={MARK[r.state].cls} aria-label={r.state} style={{ width: 16, fontWeight: 700 }}>{MARK[r.state].text}</span>
              <span className="item__text"><span className="item__title">{r.name}</span>{r.detail && <span className="item__subtitle">{r.detail}</span>}</span>
            </li>
          ))}
        </List>
      )}
      {d && (
        <>
          <h3 className="smart-sub">On your phone ({d.phone_done} of {d.phone.length} checked)</h3>
          <List className="items" aria-label="Phone checks">
            {d.phone.map((p) => (
              <li key={p.id} style={{ display: "grid", gap: 4, padding: "8px 0" }}>
                <span className="item__title">{p.ok === true ? "✓ " : p.ok === false ? "✗ " : ""}{p.title}</span>
                <span className="item__subtitle">{p.how}</span>
                {p.note && <span className="muted" style={{ fontSize: 12 }}>Note: {p.note}</span>}
                <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
                  <input className="field field--small" style={{ flex: "1 1 160px" }} placeholder="A note (optional)" aria-label={`Note for ${p.title}`}
                    value={notes[p.id] ?? ""} onChange={(e) => setNotes({ ...notes, [p.id]: e.target.value })} />
                  <button type="button" className="button button--small" onClick={() => void tick(p.id, true)}>Works</button>
                  <button type="button" className="button button--small" onClick={() => void tick(p.id, false)}>Doesn't</button>
                </div>
              </li>
            ))}
          </List>
        </>
      )}
      {error && <div className="error-banner" role="alert">{error}</div>}
    </Glass>
  );
}

// -- 3. done for you -------------------------------------------------------------------------------------------------------

export function DoneForYouScreen() {
  useEffect(() => { document.title = "Done for you · SirisOS"; }, []);
  const res = useResource("done-for-you", () => smart2.done(7), { staleMs: 60_000 });
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const d = res.data;
  async function undo(id: string) {
    setError(null);
    try {
      setNote((await smart2.undo(id)).text);
      void res.reload(true);
    } catch (e) {
      setError(message(e, "That couldn't be undone."));
    }
  }
  return (
    <>
      <header className="page-head">
        <div>
          <p className="page-head__eyebrow">{d ? d.summary : res.error ? "The last 7 days" : "Loading…"}</p>
          <h1 className="page-head__title">Done for you</h1>
        </div>
      </header>
      {note && <p className="tone-good" role="status">{note}</p>}
      {error && <div className="error-banner" role="alert">{error}</div>}
      <NotLoaded res={res} what="what was done for you" />
      {d && !d.sirisai && <p className="muted">SirisAI's part isn't here: it couldn't be reached, or it's older than 4.38.</p>}
      {d && d.learned.length > 0 && (
        <Glass as="section" className="widget smart-card" style={card} aria-label="Fixes SirisAI has learned">
          <header className="widget__head"><SirisStar aria-hidden="true" /><span>Fixes SirisAI has learned</span></header>
          <List className="items">{d.learned.map((l) => (
            <li key={l.target} className="item"><span className="item__text"><span className="item__title">{l.target}</span>
              <span className="item__subtitle">{l.how}{l.fixes_this_week ? ` · ${l.fixes_this_week} this week` : ""}</span></span></li>))}</List>
          <p className="muted" style={{ margin: 0, fontSize: 13 }}>Next time, these are tried by themselves, and a card says so.</p>
        </Glass>
      )}
      <Glass as="section" className="widget smart-card" style={card} aria-label="This week">
        <header className="widget__head"><CalendarClock aria-hidden="true" /><span>This week</span></header>
        {d && d.items.length === 0 && <p className="muted" style={{ margin: 0 }}>Nothing done on its own this week.</p>}
        <List className="items">
          {(d?.items ?? []).map((i) => (
            <li key={i.id} className="item" style={{ alignItems: "flex-start" }}>
              <span className="item__text">
                <span className="item__title">{i.what}</span>
                <span className="item__subtitle">{i.who} · {new Date(i.time).toLocaleString(undefined, { weekday: "short", hour: "numeric", minute: "2-digit" })}{i.why ? ` · ${i.why}` : ""}{i.outcome !== "done" ? ` · ${i.outcome}` : ""}</span>
              </span>
              {i.undo && <button type="button" className="button button--small" onClick={() => void undo(i.undo!)}><Undo2 size={14} aria-hidden="true" /> Undo</button>}
            </li>
          ))}
        </List>
      </Glass>
    </>
  );
}

// -- 12. ask your life ------------------------------------------------------------------------------------------------------

const EXAMPLES = ["How much did I spend on eating out in weeks I slept badly?", "Do I sleep less after drinking?", "Steps by month this year", "When did I last service the car?"];

/** A question answered from your own numbers. On Timeline since 12.83.0 (it had a page nobody opened). */
export function AskLife() {
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [out, setOut] = useState<LifeAnswer | null>(null);
  const [error, setError] = useState<string | null>(null);
  async function ask(question: string) {
    if (!question.trim()) return;
    setBusy(true);
    setError(null);
    try {
      setOut(await smart2.ask(question.trim()));
    } catch (e) {
      setError(message(e, "That didn't work."));
    } finally {
      setBusy(false);
    }
  }
  const unit = out?.chart?.unit ?? "";
  const fmt = (v: number) => (unit === "$" ? money(v) : `${v.toLocaleString(undefined, { maximumFractionDigits: 1 })}${unit ? ` ${unit}` : ""}`);
  return (
    <>
      <Glass as="form" shape="pill" className="ask-bar" style={{ marginTop: 16 }} onSubmit={(e: FormEvent) => { e.preventDefault(); void ask(q); }}>
        <MessageCircleQuestion aria-hidden="true" />
        <input className="ask-bar__input" placeholder="Ask about your spending, sleep, steps, walks…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Your question" />
        <button type="submit" className="button button--small button--primary" disabled={busy || !q.trim()}>{busy ? "Looking…" : "Ask"}</button>
      </Glass>
      <div className="row" style={{ gap: 6, flexWrap: "wrap", marginTop: 10 }}>
        {EXAMPLES.map((e) => <button key={e} type="button" className="chip chip--button" onClick={() => { setQ(e); void ask(e); }}>{e}</button>)}
      </div>
      {error && <div className="error-banner" role="alert">{error}</div>}
      {out && (
        <Glass as="section" className="widget smart-card" style={card} aria-label="The answer">
          <header className="widget__head"><CircleHelp aria-hidden="true" /><span>The answer</span></header>
          <p style={{ margin: 0 }} role="status">{out.answer}</p>
          {out.event && <p style={{ margin: "6px 0 0" }}><Link to={out.event.url}>Open it</Link></p>}
          {out.chart && out.chart.points.length > 0 && (
            <RankBars data={out.chart.points.map((p, i) => ({ key: `${i}`, label: p.label, value: p.value, color: "var(--accent, #60a5fa)" }))} format={fmt} />
          )}
        </Glass>
      )}
    </>
  );
}

