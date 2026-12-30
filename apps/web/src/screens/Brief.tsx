import { SirisBrain } from "../components/SirisBrain";
import { List } from "../components/List";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { today as seenToday, useSeenPage } from "../components/Smart";
import { figure } from "./GoalsViews";
import { EnergyMeter, ReadinessRing, WithoutSleep } from "./Health";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import {
  Target,
  ArrowUpRight,
  Award,
  CalendarDays,
  CloudSun,
  Dumbbell,
  Footprints,
  Gauge,
  HeartPulse,
  History,
  House,
  ListChecks,
  Mail,
  Newspaper,
  RefreshCw,
  Sparkles,
  Sunrise,
  TrendingUp,
  TriangleAlert,
  X,
} from "lucide-react";
import { brief as briefApi, type Brief, type BriefGoals, type BriefStory, type PastBrief } from "../api/brief";
import { useResource } from "../api/resource";
import { Glass } from "../components/Glass";
import { ReadLaterCard, SaveForLater } from "../components/ReadLater";
import { Sheet } from "../components/Sheet";

const BRIEF_REFRESH_MS = 10 * 60_000;

/** The day's brief, shared by the morning overlay and the /brief screen. */
export function useBrief() {
  const { data, error, loading, reload } = useResource<Brief>("brief", (fresh) => briefApi.get(fresh), {
    refreshMs: BRIEF_REFRESH_MS,
    staleMs: 60_000,
    persist: true,
  });
  return { brief: data ?? null, error: data ? null : error, refreshing: loading, reload: () => reload(true).catch(() => undefined) };
}

export function ago(iso: string | null, now = Date.now()): string {
  if (!iso) return "";
  const minutes = Math.round((now - new Date(iso).getTime()) / 60_000);
  if (!Number.isFinite(minutes)) return "";
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  return hours < 24 ? `${hours} h ago` : `${Math.round(hours / 24)} d ago`;
}

function Card({ title, Icon, wide, delay = 0, children }: { title: string; Icon: typeof Sunrise; wide?: boolean; delay?: number; children: ReactNode }) {
  return (
    <Glass as="section" className={`widget ${wide ? "widget--wide" : ""}`} style={{ animationDelay: `${delay}ms` }} aria-label={title}>
      <header className="widget__head">
        <Icon aria-hidden="true" />
        <span>{title}</span>
      </header>
      {children}
    </Glass>
  );
}

function Row({ title, subtitle, tone = "neutral" }: { title: string; subtitle?: string | null; tone?: string }) {
  return (
    <li className="item">
      <span className={`item__dot dot-${tone}`} aria-hidden="true" />
      <span className="item__text">
        <span className="item__title" style={{ display: "block" }}>{title}</span>
        {subtitle && <span className="item__subtitle" style={{ display: "block" }}>{subtitle}</span>}
      </span>
    </li>
  );
}

/** 12.15: counted once per story per visit, however it's opened (a tap, a middle-click, a long-press to open). */
const counted = new Set<string>();
function opened(story: BriefStory) {
  if (counted.has(story.url)) return;
  counted.add(story.url);
  void briefApi.opened(story).catch(() => counted.delete(story.url));
}

/** What the brief has learned from the stories you open, each one with × to forget it. */
export function LearnedInterests() {
  const [data, setData] = useState<{ opened: number; interests: string[] } | null>(null);
  useEffect(() => { briefApi.learned().then(setData).catch(() => setData(null)); }, []);
  if (!data || !Array.isArray(data.interests) || !data.interests.length) return null;
  return (
    <div className="brief-learned" aria-label="What the brief has learned">
      <p className="muted" style={{ margin: "0 0 6px", fontSize: 13 }}>Learned from the {data.opened} stories you've opened: these come first, and are searched for.</p>
      <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
        {data.interests.map((t) => (
          <span key={t} className="chip">{t}
            <button type="button" className="icon-link" aria-label={`Forget ${t}`} onClick={() => { briefApi.forget(t).then(setData).catch(() => undefined); }}>×</button>
          </span>
        ))}
      </div>
    </div>
  );
}

function Story({ story }: { story: BriefStory }) {
  const meta = [story.part, story.source, ago(story.published)].filter(Boolean).join(" · ");
  return (
    <li className="brief-story-row">
      <a className="item brief-story" href={story.url} target="_blank" rel="noreferrer" onClick={() => opened(story)} onAuxClick={() => opened(story)}
        onContextMenu={() => opened(story)}>
        <span className="item__text">
          <span className="brief-story__title">{story.title}</span>
          <span className="item__subtitle" style={{ display: "block" }}>
            {meta}
            {story.matches.length > 0 && <span className="brief-story__match"> · {story.matches.join(", ")}</span>}
          </span>
        </span>
        <ArrowUpRight size={15} className="brief-story__out" aria-hidden="true" />
      </a>
      <SaveForLater story={{ url: story.url, title: story.title, source: story.source, topic: story.topic }} />
    </li>
  );
}

/** "2 behind, 3 on track, 1 done · 97% of the year gone" */
function goalsLine(g: BriefGoals): string {
  const counts = [g.behind && `${g.behind} behind`, g.on_track && `${g.on_track} on track`, g.done && `${g.done} done`].filter(Boolean).join(", ");
  return [counts, `${g.through_year}% of the year gone`].filter(Boolean).join(" · ");
}

function Skeleton() {
  return (
    <div className="widget-grid" aria-busy="true" aria-label="Loading the brief">
      {[0, 1, 2, 3].map((i) => (
        <Glass key={i} className="widget">
          <div className="skeleton" style={{ height: 14, width: "40%" }} />
          <div className="skeleton" style={{ height: 30, width: "75%" }} />
          <div className="skeleton" style={{ height: 14, width: "90%" }} />
        </Glass>
      ))}
    </div>
  );
}

/**
 * The daily brief. `onClose` turns it into the morning overlay: a close
 * button up top and "Start my day" at the end, both of which dismiss it
 * for the rest of the day.
 */
export function BriefView({ onClose, day }: { onClose?: () => void; day?: string }) {
  const live = useBrief();
  const past = useResource<Brief>(`brief:${day ?? ""}`, () => briefApi.past(day!), { enabled: !!day, staleMs: 3_600_000 });
  const { brief, error, refreshing, reload } = day
    ? { brief: past.data ?? null, error: past.data ? null : past.error, refreshing: false, reload: () => undefined }
    : live;
  const [browsing, setBrowsing] = useState(false);
  const today = brief ? new Date(`${brief.date}T12:00:00`) : new Date();
  const wx = brief?.weather;
  const news = brief?.news.topics ?? [];

  return (
    <div className="brief-view">
      <header className="page-head">
        <div style={{ minWidth: 0 }}>
          <p className="page-head__eyebrow">
            <Sunrise size={16} className="brief-eyebrow-icon" aria-hidden="true" />
            {day ? "Past brief" : "Today's brief"} · {today.toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" })}
          </p>
          <h1 className="page-head__title">{brief?.greeting ?? "Your day"}</h1>
        </div>
        <div className="row">
          {!onClose && (
            <Glass as="button" shape="pill" interactive className="button button--icon" onClick={() => setBrowsing(true)} aria-label="Past briefs">
              <History aria-hidden="true" />
            </Glass>
          )}
          {!day && (
            <Glass as="button" shape="pill" interactive className="button button--icon" onClick={reload} aria-label="Refresh the brief">
              <RefreshCw className={refreshing ? "spin" : ""} aria-hidden="true" />
            </Glass>
          )}
          {onClose && (
            <Glass as="button" shape="pill" interactive className="button button--icon" onClick={onClose} aria-label="Close the brief">
              <X aria-hidden="true" />
            </Glass>
          )}
        </div>
      </header>

      {error && <div className="error-banner" role="alert">{error}</div>}
      {!brief && !error && <Skeleton />}

      {brief && (
        <>
          <Glass as="section" className="brief-hero" aria-label="At a glance">
            <header className="widget__head">
              <Sparkles aria-hidden="true" />
              <span>At a glance</span>
            </header>
            <List className="brief-hero__lines">
              {brief.headline.map((line) => (
                <li key={line}>{line}</li>
              ))}
            </List>
          </Glass>

          {brief.changes && brief.changes.lines.length > 0 && (
            <Glass as="section" data-feature-skip className="widget brief-changes" style={{ minHeight: 0, marginTop: 14 }} aria-label={`Since ${brief.changes.label}`}>
              <header className="widget__head">
                <TrendingUp aria-hidden="true" />
                <span>Since {brief.changes.label}</span>
              </header>
              <List className="brief-hero__lines">
                {brief.changes.lines.map((line) => <li key={line}>{line}</li>)}
              </List>
            </Glass>
          )}

          <h2 className="section-title">Your day</h2>
          <div className="widget-grid">
            {brief.readiness && (
              <Card title="Readiness" Icon={Gauge}>
                <div className="row readiness-row"><ReadinessRing r={brief.readiness} size={96} /><p style={{ margin: 0, fontSize: 14 }}>{brief.readiness.advice}</p></div>
                <WithoutSleep r={brief.readiness} />
                {brief.energy && <EnergyMeter e={brief.energy} compact />}
                <List className="items">
                  {brief.readiness.contributors.slice(0, 3).map((c) => <Row key={c.key} title={c.text} tone={c.score >= 60 ? "good" : c.score >= 40 ? "warning" : "critical"} />)}
                </List>
                <Link to="/health" className="brief-link">Health</Link>
              </Card>
            )}
            {brief.gym && (
              <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="The gym today">
                <header className="widget__head"><Dumbbell aria-hidden="true" /><span>The gym today</span></header>
                <p style={{ margin: 0, fontSize: 15 }}>{brief.gym.title}{brief.gym.days_since != null && !brief.gym.done ? <span className="muted"> · last workout {brief.gym.days_since === 0 ? "today" : `${brief.gym.days_since} day${brief.gym.days_since === 1 ? "" : "s"} ago`}</span> : null}</p>
                {brief.gym.lifts && <p className="muted" style={{ margin: 0, fontSize: 13 }}>{brief.gym.lifts.map((l) => `${l.name} ${l.sets}×${l.reps}${l.weight ? ` at ${l.weight} kg` : ""}`).join(" · ")}{brief.gym.more ? ` and ${brief.gym.more} more` : ""}</p>}
                {brief.gym.note && <p className="tone-warning" style={{ margin: 0, fontSize: 13 }}>{brief.gym.note}</p>}
                <Link to="/gym" className="brief-link">SETSTRA</Link>
              </Glass>
            )}
            {brief.training && (
              <Card title="Fitness" Icon={Footprints}>
                <p style={{ margin: 0, fontSize: 15 }}>{brief.training.title}</p>
                {brief.training.why && <p className={brief.training.changed ? "tone-warning" : "muted"} style={{ margin: 0, fontSize: 13 }}>{brief.training.changed ? "Changed because: " : ""}{brief.training.why}</p>}
                <Link to="/fitness?view=running" className="brief-link">Fitness</Link>
              </Card>
            )}
            {brief.year_goals && (
              <Card title={`${brief.year_goals.year} goals`} Icon={Target}>
                <p className="muted" style={{ margin: 0, fontSize: 13 }}>{goalsLine(brief.year_goals)}</p>
                <List className="items">
                  {brief.year_goals.goals.map((g) => (
                    <Row key={g.id} title={g.title} tone={g.state === "behind" ? "warning" : g.state === "done" || g.state === "on_track" ? "good" : "neutral"}
                      subtitle={[g.state === "unknown" ? "No figure yet" : figure(g), g.step].filter(Boolean).join(" · ")} />
                  ))}
                </List>
                <Link to="/year" className="brief-link">{brief.year_goals.more ? `${brief.year_goals.more} more on Your year` : "Your year"}</Link>
              </Card>
            )}
            {(wx?.today || wx?.now) && (
              <Card title="Weather" Icon={CloudSun}>
                <div className="row" style={{ alignItems: "baseline", gap: 12 }}>
                  {wx.now?.temperature_c != null && <span className="hud-big">{Math.round(wx.now.temperature_c)}°</span>}
                  <span className="hud-cond">{wx.now?.conditions ?? wx.today?.conditions}</span>
                </div>
                {wx.today?.conditions && wx.now && <p className="muted" style={{ margin: 0 }}>Today: {wx.today.conditions.toLowerCase()}</p>}
                {wx.today && (
                  <div className="metrics metrics--compact">
                    {wx.today.high_c != null && <Metric label="High" value={`${Math.round(wx.today.high_c)}°`} />}
                    {wx.today.low_c != null && <Metric label="Low" value={`${Math.round(wx.today.low_c)}°`} />}
                    {wx.today.rain_chance_percent != null && <Metric label="Rain" value={`${wx.today.rain_chance_percent}%`} />}
                  </div>
                )}
              </Card>
            )}

            <Card title="Schedule" Icon={CalendarDays} delay={40}>
              {brief.schedule.length ? (
                <List className="items">
                  {brief.schedule.map((e, i) => (
                    <Row key={`${e.title}-${i}`} title={e.title} subtitle={[e.time, e.calendar, e.location].filter(Boolean).join(" · ")} />
                  ))}
                </List>
              ) : (
                <p className="muted" style={{ margin: 0 }}>Nothing on the calendar today.</p>
              )}
            </Card>

            {(brief.top3?.length ?? 0) > 0 && (
              <Card title="Your top 3" Icon={Target} delay={60}>
                <ol className="brief-top3">
                  {brief.top3!.map((t) => <li key={t}>{t}</li>)}
                </ol>
              </Card>
            )}

            {(brief.tasks.length > 0 || brief.todo.length > 0) && (
              <Card title="Tasks" Icon={ListChecks} delay={80}>
                <List className="items">
                  {brief.tasks.map((t, i) => (
                    <Row key={`${t.title}-${i}`} title={t.title} subtitle={[t.detail, t.source].filter(Boolean).join(" · ")} tone={t.tone} />
                  ))}
                  {brief.todo.map((t) => (
                    <Row key={`todo-${t}`} title={t} subtitle="To-do list" />
                  ))}
                </List>
              </Card>
            )}

            {brief.email && (
              <Card title="Email" Icon={Mail} delay={120}>
                <p className="muted" style={{ margin: 0 }}>
                  {brief.email.unread ? `${brief.email.unread} unread since yesterday` : "No unread email."}
                </p>
                {brief.email.important.length > 0 && (
                  <List className="items">
                    {brief.email.important.map((m, i) => (
                      <Row key={`${m.subject}-${i}`} title={m.subject} subtitle={m.from} tone="warning" />
                    ))}
                  </List>
                )}
              </Card>
            )}

            {(brief.home.length > 0 || brief.health.length > 0) && (
              <Card title="Home & health" Icon={brief.home.length ? House : HeartPulse} delay={160}>
                <List className="items">
                  {brief.home.map((h) => (
                    <Row key={h} title={h} />
                  ))}
                  {brief.health.map((h) => (
                    <Row key={h} title={h} tone="good" />
                  ))}
                </List>
              </Card>
            )}

            {brief.apps_attention.length > 0 && (
              <Card title="Needs a look" Icon={TriangleAlert} delay={200}>
                <List className="items">
                  {brief.apps_attention.map((a) => (
                    <Row key={a.name} title={a.name} subtitle={a.detail || a.state} tone={a.state === "down" ? "critical" : "warning"} />
                  ))}
                </List>
              </Card>
            )}

            {brief.career && (brief.career.cpd.records > 0 || brief.career.next_steps.length > 0) && (
              <Card title="Career" Icon={Award} delay={220}>
                {brief.career.cpd.records > 0 && (
                  <p className="muted" style={{ margin: 0 }}>
                    {Math.round(brief.career.cpd.total)} of {brief.career.cpd.required} CPD hours in the last 3 years
                    {brief.career.cpd.expiring_90_days > 0 ? `; ${Math.round(brief.career.cpd.expiring_90_days)} h drop out within 90 days` : ""}.
                  </p>
                )}
                <List className="items">
                  {brief.career.next_steps.map((s, i) => (
                    <Row key={`${s.title}-${i}`} title={s.title} subtitle={s.detail} tone={s.kind === "cpd" ? "warning" : "neutral"} />
                  ))}
                </List>
                <Link to="/career" className="brief-link" onClick={onClose}>Open Career</Link>
              </Card>
            )}

            <Card title="Siris" Icon={SirisBrain} delay={240}>
              <div className="metrics metrics--compact">
                <Metric label="In the inbox" value={String(brief.brain.inbox)} />
                <Metric label="Auto-linked" value={String(brief.brain.auto_linked)} />
                <Metric label="To check" value={String(brief.brain.unsure_links)} />
              </div>
              {brief.brain.highlights.length > 0 && (
                <List className="items">
                  {brief.brain.highlights.map((h) => (
                    <Row key={h} title={h} />
                  ))}
                </List>
              )}
              <Link to="/brain" className="brief-link" onClick={onClose}>Open Brain</Link>
            </Card>
          </div>

          <h2 className="section-title">
            <Newspaper size={14} className="brief-eyebrow-icon" aria-hidden="true" />
            News for you
          </h2>
          {news.length ? (
            <div className="widget-grid">
              {news.map((group, i) => (
                <Card key={group.topic} title={group.topic} Icon={Newspaper} delay={i * 40}>
                  <List className="items">
                    {group.stories.map((s) => (
                      <Story key={s.url} story={s} />
                    ))}
                  </List>
                </Card>
              ))}
            </div>
          ) : (
            <p className="muted" style={{ margin: "0 6px" }}>No news right now. The feeds may be unreachable; try refreshing later.</p>
          )}
          {brief.news.interests_from && (
            <p className="muted brief-footnote">
              Picked from your {brief.news.interests_from.startsWith("default") ? brief.news.interests_from : `“${brief.news.interests_from}” note`} and the interests linked from your own note.
            </p>
          )}
          {!brief.guest_mode && <div style={{ marginTop: 12 }}><ReadLaterCard /></div>}
          {!brief.guest_mode && <LearnedInterests />}

          {brief.guest_mode && (
            <p className="muted brief-footnote">Guest mode is on, so your calendar, email, health and notes are left out.</p>
          )}
          {brief.unavailable.length > 0 && (
            <p className="muted brief-footnote">Couldn't reach: {brief.unavailable.join(", ")}. Those sections are left out.</p>
          )}
          <p className="muted brief-footnote">
            Updated {new Date(brief.generated_at).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" })}
          </p>

          {onClose && (
            <div className="brief-done">
              <Glass as="button" variant="tint" shape="pill" interactive className="button" onClick={onClose}>
                <Sunrise aria-hidden="true" /> Start my day
              </Glass>
            </div>
          )}
        </>
      )}
      {browsing && <PastBriefs onClose={() => setBrowsing(false)} />}
    </div>
  );
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <div className="metric__value">{value}</div>
      <div className="metric__label">{label}</div>
    </div>
  );
}

/** The kept briefs (60 days), newest first; picking one opens it read-only. */
function PastBriefs({ onClose }: { onClose: () => void }) {
  const [days, setDays] = useState<PastBrief[] | null>(null);
  const navigate = useNavigate();
  useEffect(() => {
    briefApi.history().then((r) => setDays(r.days)).catch(() => setDays([]));
  }, []);
  const open = (day: string | null) => {
    onClose();
    navigate(day ? `/brief?date=${day}` : "/brief");
  };
  return (
    <Sheet label="Past briefs" onClose={onClose}>
      <h2 className="sheet__title">Past briefs</h2>
      {days === null && <div className="skeleton" style={{ height: 120 }} />}
      {days?.length === 0 && <p className="muted">No briefs kept yet. Each day's brief is kept for 60 days from now on.</p>}
      <List className="items">
        {days?.map((d) => (
          <li key={d.date}>
            <button type="button" className="item brief-past" onClick={() => open(d.date)}>
              <span className="item__text">
                <span className="item__title" style={{ display: "block" }}>
                  {new Date(`${d.date}T12:00:00`).toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" })}
                </span>
                <span className="item__subtitle" style={{ display: "block" }}>{d.headline[0] ?? ""}</span>
              </span>
            </button>
          </li>
        ))}
      </List>
    </Sheet>
  );
}

/** /brief: the brief any time of day, without dismissing anything; /brief?date= a past one. */
export function BriefScreen() {
  const [params] = useSearchParams();
  const day = params.get("date") ?? undefined;
  useSeenPage(!day || day === seenToday() ? `brief:${seenToday()}` : null);  // 10.6: here already, so no notification about it
  return <BriefView key={day ?? "today"} day={day} />;
}

/** The morning overlay: full screen over the shell until closed. */
export function BriefOverlay({ onClose }: { onClose: () => void }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    document.body.classList.add("no-scroll");
    ref.current?.focus();
    return () => {
      window.removeEventListener("keydown", onKey);
      document.body.classList.remove("no-scroll");
    };
  }, [onClose]);
  return (
    <div ref={ref} className="brief-overlay" role="dialog" aria-modal="true" aria-label="Today's brief" tabIndex={-1}>
      <div className="brief-overlay__inner">
        <BriefView onClose={onClose} />
      </div>
    </div>
  );
}
