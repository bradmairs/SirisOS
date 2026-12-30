import { Suspense, lazy, useEffect, useMemo, useState, type ComponentType, type FormEvent, type ReactNode } from "react";
import { WorkTripCard } from "./WorkTrip";
import { PicksWidget } from "./SmartCards2";
import { sectionFor } from "../components/Sections";
import { Cards, WidgetBoundary } from "../components/WidgetBoundary";
import { Link, useNavigate } from "react-router-dom";
import { Activity, CalendarClock, Clock3, CloudSun, Cpu, House, RefreshCw, ShieldCheck, SlidersHorizontal, Sunrise, WifiOff } from "lucide-react";
import { hub } from "../api/hub";
import { DAY_HIDDEN, EMPTY_LAYOUT, adaptive, arrange, hiddenNow, home, homeContext, localPhase, sectionOrder, setAdaptive, type DeviceLayout, type HomeContext, type HomeLayout } from "../api/home";
import { oldestUpdate, useResource } from "../api/resource";
import { useOnline } from "../api/online";
import { session } from "../api/client";
import type { HubApp, Hud, SirisCar } from "../api/types";
import { isWidget } from "../api/types";
import { AppIcon } from "../components/AppIcon";
import { Glass } from "../components/Glass";
import { SirisStar } from "../components/SirisStar";
import { HomeCore } from "./HomeCore";
import { LoadingWidget, WidgetCard } from "../components/WidgetCard";
import { AppSheet } from "./AppSheet";
import { HomeCustomise, type SectionInfo } from "./HomeCustomise";
import { HomeTimes } from "./HomeTimes";
import { TasksWidget } from "./TasksWidget";
import { TodayTimeline } from "./TodayTimeline";
import { FocusCard } from "./FocusCard";
import { GoalsPromptCard } from "./GoalsPrompt";
import { DebriefCard } from "./DebriefCard";
import { ReviewCard } from "./ReviewCard";
import { HereCard, HomeWatchCard, NotWorkingCard, TakeItEasyCard, leadFirst } from "./SmartCards";
import { EarlyNightCard, SmartHomeCards } from "./SmartCards2";
import { RegisterDrafts } from "../components/RegisterDrafts";
import { WhatsNewCard, hasNews, useWhatsNew } from "./WhatsNewCard";
import { SleepHomeCard, restedDue, useRestedToday } from "./SleepPlan";
import { SiteVisitHomeCard } from "./SiteVisit";
import { UnusedCard } from "../components/UnusedCard";
import { LinksStrip } from "../components/LinksStrip";
import { BrainTodayWidget, CaptureWidget, ResurfaceWidget } from "./DayWidgets";
import { FitnessWidget } from "./FitnessWidget";
import { CareerWidget } from "./CareerWidget";
import { ActivityWidget, AppHealthWidget, ClockWidget, ComingUpWidget, ServerWidget, WeatherWidget, useHud } from "./HudWidgets";
import { CamerasWidget, CarWidget, EnergyWidget, ProtocolsWidget, SirisParcelsWidget, useSirisWidgets } from "./SirisControls";
import { HabitsHomeWidget } from "./HabitsWidget";
import { PayDayCard } from "./PayDayCard";
import { MoneyTightCard } from "./BudgetAhead";
import { TonightCard } from "./Meals";
import { TripHomeCard } from "./Travel";
import { RecapCard } from "./RecapCard";
import { AwayCard, GoalsPaceCard, PatternsCard, PlanCard } from "./Assist";
import { usage as homeUsage, type Usage } from "../api/assist";
import { inPrepFrame } from "../api/prepare";
import { PlantsHomeCard } from "./Plants";
import { ServerPowerCard } from "./ServerPowerCard";
import { BedroomCard, BinsCard, CatchupsCard, FuelCard, GardenCard, HotDayCard, WatchTonightCard, WeekendCard } from "./Routines";

/** 9.4: cards from big screens load when Home shows them, not with the app: Home used to pull in all of Health
 * (with Mental health), Training, Work, Maintenance, SETSTRA's cards and the inbox just for their Home cards. */
function lazyCard<P extends object>(load: () => Promise<ComponentType<P>>): (props: P) => JSX.Element {
  const Card = lazy(() => load().then((c) => ({ default: c as ComponentType<object> })));
  return function LazyCard(props: P) { return <Suspense fallback={null}><Card {...(props as object)} /></Suspense>; };
}
const MorningGymCard = lazyCard(() => import("./GymCards").then((m) => m.MorningGymCard));
const WorkHomeCard = lazyCard(() => import("./Work").then((m) => m.WorkHomeCard));
const HomeJobsWidget = lazyCard(() => import("./Maintenance").then((m) => m.HomeJobsWidget));
const TodaysRunWidget = lazyCard(() => import("./Training").then((m) => m.TodaysRunWidget));
const ReadinessWidget = lazyCard(() => import("./Health").then((m) => m.ReadinessWidget));
const BodyRingsWidget = lazyCard(() => import("./Health").then((m) => m.BodyRingsWidget));
const TrailsHomeCard = lazyCard(() => import("./TrailsHome").then((m) => m.TrailsHomeCard));
const InboxPanel = lazyCard(() => import("../components/Inbox").then((m) => m.InboxPanel));

const REFRESH_MS = 60_000;

export function greeting(date = new Date()): string {
  const h = date.getHours();
  if (h < 5) return "Good night";
  if (h < 12) return "Good morning";
  if (h < 18) return "Good afternoon";
  return "Good evening";
}

/** What the card with Today's brief is called, by the clock, as the greeting is. */
export function partOfDay(date = new Date()): string {
  const h = date.getHours();
  return h < 5 || h >= 21 ? "Tonight" : h < 12 ? "This morning" : h < 18 ? "This afternoon" : "This evening";
}

/** Every app tile with its widget. One shared, polled request serves the
 * sidebar, Home and Engineering (see api/resource.ts). */
// eslint-disable-next-line @typescript-eslint/no-unused-vars
export function useApps(_widgets = true) {
  const { data, error, loading, reload } = useResource("hub:apps", (fresh) => hub.appsWithGuest({ widgets: true, fresh }), { refreshMs: REFRESH_MS, persist: true });
  return {
    apps: data?.apps ?? null,
    // SirisAI's guest mode (ADR 110): personal widgets are already left out by the hub.
    guest: !!data?.guest_mode,
    testMode: !!data?.test_mode,
    error: data ? null : error,
    /** Showing the last good list because the latest refresh failed. */
    stale: !!data && !!error,
    refreshing: loading,
    reload: (fresh = false) => reload(fresh).catch(() => undefined),
  };
}

/** True on phone-width screens (where the dock replaces the sidebar). */
export function useIsPhone(): boolean {
  const query = "(max-width: 959px)";
  const supported = typeof window !== "undefined" && typeof window.matchMedia === "function";
  const [phone, setPhone] = useState(() => supported && window.matchMedia(query).matches);
  useEffect(() => {
    if (!supported) return;
    const mq = window.matchMedia(query);
    const onChange = () => setPhone(mq.matches);
    mq.addEventListener?.("change", onChange);
    return () => mq.removeEventListener?.("change", onChange);
  }, [supported]);
  return phone;
}

/** The saved Home layout (order and hidden widgets per device), shared and
 * saved optimistically: the change shows at once and is written behind. */
export function useHomeLayout(device: "phone" | "desktop") {
  const { data, mutate, reload } = useResource<HomeLayout>("home:layout", () => home.layout(), { staleMs: 60_000, persist: true });
  const layout = data ?? EMPTY_LAYOUT;
  const save = (next: DeviceLayout) => {
    if (!data) { reload(true).catch(() => undefined); return; }  // 12.67.5: never over a layout that hasn't loaded
    const doc = { ...layout, [device]: next };
    mutate(doc);
    home.saveLayout(doc).catch(() => reload(true).catch(() => undefined));
  };
  return { layout: layout[device], save };
}

/** One widget's place on Home: `node` is null when it has nothing to show. */
interface Slot {
  id: string;
  label: string;
  node: ReactNode;
}

/** Server health worth a look: a busy CPU, full memory or a full disk, or running hot. */
function serverNeedsYou(system: Hud["system"] | undefined): boolean {
  if (!system) return false;
  const disks = Object.values(system.disk ?? {}).some((d) => d.percent_used >= 90);
  const hot = Object.values(system.temperatures_celsius ?? {}).some((t) => t >= 80);
  return system.cpu_percent >= 85 || (system.memory?.percent_used ?? 0) >= 90 || disks || hot;
}

/** The car wants plugging in tonight: low, or under half and not on charge. */
function carNeedsCharge(car: SirisCar | null | undefined): boolean {
  if (!car) return false;
  return car.low_battery || (car.battery_percent != null && car.battery_percent < 50 && !car.plugged_in && !car.charging);
}

/** Coming up for the part of the day (4.9): this morning, the rest of the work day, tonight and
 *  tomorrow morning, or today on a weekend. The context's events, else the HUD's next few. */
function dayEvents(phase: string, ctx: HomeContext | null, hud: Hud["next_events"] | undefined, now: Date): NonNullable<Hud["next_events"]> | undefined {
  if (!ctx?.events) return hud;
  const day = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  const today = day(now), tomorrow = day(new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1));
  const hour = (iso: string) => (iso.includes("T") ? new Date(iso).getHours() : 0);
  const ahead = (iso: string) => !iso.includes("T") || new Date(iso).getTime() > now.getTime() - 15 * 60_000;
  const keep = ctx.events.filter((e) => {
    const on = e.start.slice(0, 10);
    if (phase === "morning") return on === today && ahead(e.start) && hour(e.start) < 12;
    if (phase === "work" || phase === "weekend") return on === today && ahead(e.start);
    return (on === today && ahead(e.start)) || (on === tomorrow && hour(e.start) < 12);
  });
  return keep.map((e) => ({ summary: e.title, start: e.start }));
}

function arrangeSlots(slots: Slot[], layout: DeviceLayout) {
  const present = slots.filter((s) => s.node);
  const byId = new Map(present.map((s) => [s.id, s]));
  const ordered = arrange(present.map((s) => s.id), layout.order).map((id) => byId.get(id)!);
  const hidden = new Set(layout.hidden);
  return { all: ordered, shown: ordered.filter((s) => !hidden.has(s.id)) };
}

/** 12.8: sort by use, but pinned widgets keep their own places. */
export function keepPinned<T extends { id: string }>(slots: T[], by: ((a: T, b: T) => number) | null, pins: Set<string>): T[] {
  if (!by) return slots;
  const moving = slots.filter((s) => !pins.has(s.id)).sort(by);
  return slots.map((s) => (pins.has(s.id) ? s : moving.shift()!));
}

export function AppGrid({ apps, onOpen, layout = "grid" }: { apps: HubApp[]; onOpen: (app: HubApp) => void; layout?: "grid" | "strip" }) {
  return (
    <div className={`app-grid${layout === "strip" ? " app-grid--strip" : ""}`}>
      {apps.map((app, i) => (
        <button
          key={app.id}
          className={`app-tile ${app.status.state === "unconfigured" ? "app-tile--dim" : ""}`}
          style={{ animationDelay: `${i * 30}ms` }}
          onClick={() => onOpen(app)}
          aria-label={`${app.name}: ${app.status.state}`}
          title={app.name}
        >
          <AppIcon app={app} size={layout === "strip" ? 56 : undefined} />
          {layout === "grid" && <span className="app-tile__name">{app.name}</span>}
        </button>
      ))}
    </div>
  );
}

/** 11.3: tell SirisOS which Home cards showed (once a day per part of the day) and which you tapped. A card counts as
 * shown only if it drew something; it's "interactive" if it has a button, link or field. */
function useHomeUsage(phase: string) {
  useEffect(() => {
    if (inPrepFrame()) return undefined;
    const queue: { phase: string; widget: string; kind: "seen" | "tap"; interactive?: boolean }[] = [];
    const flush = () => { if (queue.length) homeUsage.send(queue.splice(0, queue.length)).catch(() => undefined); };
    const onClick = (e: MouseEvent) => {
      const el = (e.target as HTMLElement | null)?.closest?.("[data-home-widget]");
      const id = el?.getAttribute("data-home-widget");
      if (id && (e.target as HTMLElement).closest("a, button, input, select, [role=button]")) queue.push({ phase, widget: id, kind: "tap" });
    };
    document.addEventListener("click", onClick, true);
    const seen = window.setTimeout(() => {
      const key = `sirisos.home.seen.${new Date().toLocaleDateString("en-CA")}.${phase}`;
      let done: string[] = [];
      try { done = JSON.parse(localStorage.getItem(key) ?? "[]"); } catch { /* none */ }
      document.querySelectorAll<HTMLElement>("[data-home-widget]").forEach((el) => {
        const id = el.getAttribute("data-home-widget")!;
        if (id.startsWith("loading-")) return;  // 11.10: a placeholder isn't a card
        const drew = Array.from(el.children).some((c) => (c as HTMLElement).getBoundingClientRect?.().height > 0 || c.childElementCount > 0);
        if (!drew || done.includes(id)) return;
        done.push(id);
        queue.push({ phase, widget: id, kind: "seen", interactive: !!el.querySelector("a, button, input, select, [role=button]") });
      });
      try { localStorage.setItem(key, JSON.stringify(done)); } catch { /* fine */ }
      flush();
    }, 2500);
    const timer = window.setInterval(flush, 15_000);
    return () => { document.removeEventListener("click", onClick, true); window.clearTimeout(seen); window.clearInterval(timer); flush(); };
  }, [phase]);
}

/** 11.10: where you usually go at this part of the day (opened on 3 or more days in four weeks), one tap away. */
function UsuallyNow({ places }: { places: { path: string; days: number }[] }) {
  const shown = places.map((p) => ({ ...p, hit: sectionFor(p.path) })).filter((p) => p.hit);
  if (!shown.length) return null;
  return (
    <nav className="usually-now" aria-label="Usually now">
      <span className="usually-now__label">Usually now</span>
      {shown.map(({ path, days, hit }) => {
        const Icon = hit!.section.Icon;
        return (
          <Link key={path} to={path} className="chip chip--button usually-now__chip" title={`Opened at this time on ${days} days lately`}>
            <Icon size={14} aria-hidden="true" /> {hit!.section.tabs.length === 1 ? hit!.section.label : hit!.tab.label}
          </Link>
        );
      })}
    </nav>
  );
}

export function Home() {
  const { apps, guest, testMode, error, stale, refreshing, reload } = useApps(true);
  const online = useOnline();
  const { hud, loading: hudLoading } = useHud();
  const { widgets: siris, loading: sirisLoading, reload: reloadSiris } = useSirisWidgets();
  const appsLoading = apps === null && !error;
  const hideMine = guest || !!siris?.guest_mode;
  const [open, setOpen] = useState<HubApp | null>(null);
  const [ask, setAsk] = useState("");
  const phone = useIsPhone();
  const device = phone ? "phone" : "desktop";
  const { layout, save: saveLayout } = useHomeLayout(device);
  const [customising, setCustomising] = useState(false);
  const [timing, setTiming] = useState(false);
  const [adapt, setAdapt] = useState(adaptive);
  const ctxRes = useResource<HomeContext>("home:context", () => homeContext(), { refreshMs: 5 * 60_000, persist: true });
  const ctx = ctxRes.data ?? null;
  const navigate = useNavigate();
  // 11.10: back in the app after a while, the part of the day may have moved on: ask at once, not at the next 5 minutes.
  useEffect(() => {
    const back = () => {
      if (document.visibilityState !== "visible") return;
      void ctxRes.reload?.(true).catch(() => undefined);
      void restedRes.reload?.(true).catch(() => undefined);  // 12.51: a new morning asks again
    };
    document.addEventListener("visibilitychange", back);
    return () => document.removeEventListener("visibilitychange", back);
  }, []);  // eslint-disable-line react-hooks/exhaustive-deps
  const now = new Date();

  const widgets = useMemo(() => (apps ?? []).filter((a) => a.widget && (isWidget(a.widget) || a.status.state !== "unconfigured")), [apps]);
  const phase = ctx?.phase ?? localPhase();
  const [showAll, setShowAll] = useState(false);
  const usageRes = useResource<Usage>("home:usage", () => homeUsage.get(), { staleMs: 30 * 60_000, persist: true });
  const restedRes = useRestedToday();
  const newsRes = useWhatsNew();  // 12.75.0
  useHomeUsage(phase);
  // Tasks and Coming up follow the part of the day (4.9): work tasks in work hours, yours after.
  const taskArea = phase === "work" ? "work" : phase === "morning" ? undefined : "personal";
  const comingUp = dayEvents(phase, ctx, hud?.next_events, now);
  const attention = (apps ?? []).filter((a) => a.status.state === "degraded" || a.status.state === "down").length;

  // Until a source answers, its widgets hold their place with a "Loading…" card.
  const nowSlots: Slot[] = [
    { id: "clock", label: "Local time", node: <ClockWidget /> },
    { id: "weather", label: "Outside", node: hud?.weather ? <WeatherWidget weather={hud.weather} delay={40} /> : hudLoading && <LoadingWidget title="Outside" Icon={CloudSun} delay={40} /> },
    { id: "server", label: "Home server", node: hud?.system ? <ServerWidget system={hud.system} delay={80} /> : hudLoading && <LoadingWidget title="Home server" Icon={Cpu} delay={80} /> },
    { id: "app-health", label: "Siris apps", node: apps ? <AppHealthWidget apps={apps} delay={120} /> : appsLoading && <LoadingWidget title="Siris apps" Icon={ShieldCheck} delay={120} /> },
  ];
  const today: Slot[] = [
    { id: "whats-new", label: "What's new after an update", node: hasNews(newsRes.data) && <WhatsNewCard /> },
    { id: "work-trip", label: "Work trip odometer", node: !hideMine && <WorkTripCard /> },
    { id: "plan", label: "Your plan for today", node: !hideMine && <PlanCard /> },
    { id: "sleep-plan", label: "How rested, and the caffeine cut-off", node: !hideMine && <SleepHomeCard /> },
    { id: "pay-day", label: "Pay day", node: !hideMine && <PayDayCard /> },
    { id: "goals-pace", label: "Goals off pace", node: !hideMine && <GoalsPaceCard /> },
    { id: "patterns", label: "Patterns in your days", node: !hideMine && <PatternsCard /> },
    { id: "money-tight", label: "Money before pay", node: !hideMine && <MoneyTightCard /> },
    { id: "trip", label: "Trip", node: !hideMine && <TripHomeCard /> },
    { id: "recap", label: "Last month in short", node: !hideMine && <RecapCard /> },
    { id: "fuel", label: "Fuel on the way", node: !hideMine && <FuelCard /> },
    { id: "bins", label: "Bin night", node: !hideMine && <BinsCard /> },
    { id: "hot-day", label: "Hot day plan", node: !hideMine && <HotDayCard /> },
    { id: "garden", label: "Garden", node: !hideMine && <GardenCard /> },
    { id: "plants", label: "Plants to water", node: !hideMine && <PlantsHomeCard /> },
    { id: "dinner", label: "Dinner tonight", node: !hideMine && <TonightCard /> },
    { id: "watch", label: "Watch tonight", node: !hideMine && <WatchTonightCard /> },
    { id: "bedroom", label: "Bedroom before bed", node: !hideMine && <BedroomCard /> },
    { id: "weekend", label: "This weekend", node: !hideMine && <WeekendCard /> },
    { id: "picks", label: "Watch, play and read", node: !hideMine && <PicksWidget /> },
    { id: "catchups", label: "Catch-ups", node: !hideMine && <CatchupsCard /> },
    { id: "timeline", label: "Today timeline", node: !hideMine && <TodayTimeline events={comingUp} /> },
    { id: "tasks", label: "Tasks", node: !hideMine && <TasksWidget delay={20} area={adapt ? taskArea : undefined} /> },
    { id: "coming-up", label: "Coming up", node: !hideMine && (comingUp ? <ComingUpWidget events={comingUp} /> : hudLoading && <LoadingWidget title="Coming up" Icon={CalendarClock} />) },
    { id: "career", label: "Career", node: !hideMine && <CareerWidget delay={30} /> },
    { id: "fitness", label: "Fitness", node: !hideMine && <FitnessWidget delay={40} /> },
    { id: "body-rings", label: "Readiness, strain and battery", node: !hideMine && <BodyRingsWidget /> },
    { id: "readiness", label: "Readiness", node: !hideMine && <ReadinessWidget /> },
    { id: "habits", label: "Habits", node: !hideMine && <HabitsHomeWidget /> },
    { id: "training", label: "Today's run", node: !hideMine && <TodaysRunWidget /> },
    { id: "trails", label: "Walks", node: !hideMine && <TrailsHomeCard /> },
    ...(appsLoading
      ? [0, 1].map((i) => ({ id: `loading-app-${i}`, label: "Loading apps", node: <LoadingWidget title="Loading apps" delay={60 + i * 50} /> }))
      : widgets.map((app, i) => ({ id: `app:${app.id}`, label: app.name, node: <WidgetCard app={app} delay={i * 50} /> }))),
    { id: "activity", label: "SirisAI activity", node: hud?.autonomy ? <ActivityWidget entries={hud.autonomy} /> : hudLoading && <LoadingWidget title="SirisAI activity" Icon={Activity} /> },
    { id: "parcels", label: "Parcels", node: siris?.parcels && siris.parcels.length > 0 && <SirisParcelsWidget parcels={siris.parcels} /> },
    { id: "brain", label: "Learned today", node: !hideMine && hud?.brain && <BrainTodayWidget items={hud.brain} /> },
    { id: "resurface", label: "From your notes", node: !hideMine && <ResurfaceWidget /> },
    { id: "capture", label: "Quick capture", node: !hideMine && <CaptureWidget /> },
  ];
  // Lights and scenes are left to Siri and the Home app (4.8); protocols show while you're home
  // (or when SirisAI can't tell).
  const atHome = ctx?.home !== false;
  const homeControls: Slot[] = sirisLoading
    ? [{ id: "loading-home", label: "Home", node: <LoadingWidget title="Home" Icon={House} wide /> }]
    : [
        { id: "protocols", label: "Protocols (while you're home)", node: atHome && siris && siris.protocols.some((p) => p.active !== false) && <ProtocolsWidget protocols={siris.protocols.filter((p) => p.active !== false)} lastRun={siris.last_protocol} onChanged={reloadSiris} /> },
        { id: "cameras", label: "Cameras", node: siris && siris.cameras.length > 0 && <CamerasWidget cameras={siris.cameras} /> },
        { id: "car", label: "Car", node: siris?.car && <CarWidget car={siris.car} /> },
        { id: "upkeep", label: "Around the house", node: !hideMine && <HomeJobsWidget /> },
        { id: "server-buttons", label: "Server buttons", node: !hideMine && <ServerPowerCard home /> },
        { id: "energy", label: "Power", node: siris?.energy && <EnergyWidget energy={siris.energy} /> },
      ];
  const sectionList = [
    { title: "Now", slots: arrangeSlots(nowSlots, layout) },
    { title: "Today", slots: arrangeSlots(today, layout) },
    { title: "Home", slots: arrangeSlots(homeControls, layout) },
  ];
  // What this part of the day leaves out (4.9), unless you asked for everything; some widgets only
  // show when they need you. Customise Home's own hiding applies on top, on every part of the day.
  const dayHidden = ctx?.hidden ?? DAY_HIDDEN[phase];
  const quiet = (id: string) => {
    if (id === "server") return phase !== "weekend" && !serverNeedsYou(hud?.system);
    if (id === "app-health") return attention === 0;
    if (id === "energy") return !(siris?.energy && (siris.energy.cheap_now || siris.energy.waiting_jobs > 0));
    if (id === "car") return phase === "evening" && !carNeedsCharge(siris?.car);
    return false;
  };
  // 11.3: Home learns what you use: cards you never tap are tucked away, ones you tap rise (assist/homeuse.py).
  const learned = usageRes.data?.on ? usageRes.data.phases?.[phase] ?? {} : {};
  const tucked = (id: string) => !!learned[id]?.tucked;
  const pins = new Set(layout.pinned ?? []);  // 12.8: pinned cards are never tucked away or moved by the adapting
  // 12.12: where you are leads: at the gym, at work or driving, those cards come first and aren't tucked away.
  // 12.46.1: so does the morning's "how rested?" until you answer it: as a new card it sank below the ones you tap,
  // under Smart Home on a weekend morning, and was easy to miss.
  const lead = [...(!hideMine && restedDue(restedRes.data) ? ["sleep-plan"] : []), ...(hasNews(newsRes.data) ? ["whats-new"] : []), ...(adapt ? ctx?.where?.lead ?? [] : [])];
  const leftOut = (id: string) => adapt && !showAll && !id.startsWith("loading-") && !pins.has(id) && !lead.includes(id) && (hiddenNow(id, dayHidden) || quiet(id) || tucked(id));
  const byUse = (a: Slot, b: Slot) => (learned[b.id]?.score ?? 0) - (learned[a.id]?.score ?? 0);
  const daySections = sectionList.map((sec) => ({ ...sec, slots: { ...sec.slots, shown: leadFirst(keepPinned(sec.slots.shown.filter((slot) => !leftOut(slot.id)), adapt ? byUse : null, pins), lead) } }));
  const leftOutCount = sectionList.reduce((n, sec) => n + sec.slots.shown.filter((slot) => leftOut(slot.id)).length, 0);
  // The part of the day decides which section leads (3.1); widgets inside keep your order.
  const order = sectionOrder(phase, ctx);
  const leads = (sec: (typeof daySections)[number]) => sec.slots.shown.some((slot) => lead.includes(slot.id)) ? 0 : 1;
  const sections = adapt ? [...daySections].sort((a, b) => (lead.length ? leads(a) - leads(b) : 0) || order.indexOf(a.title) - order.indexOf(b.title)) : daySections;
  const editableSource = sectionList;
  // Placeholders aren't widgets you can arrange.
  const editable: SectionInfo[] = editableSource.map(({ title, slots }) => ({
    title,
    slots: slots.all.filter((slot) => !slot.id.startsWith("loading-")).map(({ id, label }) => ({ id, label })),
  })).filter((section) => section.slots.length > 0);

  function submitAsk(e: FormEvent) {
    e.preventDefault();
    if (ask.trim()) navigate(`/assistant?q=${encodeURIComponent(ask.trim())}`);
  }

  const focus = adapt && ctx && !hideMine ? <FocusCard ctx={ctx} events={hud?.next_events} parcels={siris?.parcels?.length ?? 0} inbox={siris?.attention?.open ?? 0} /> : null;
  const morning = !!focus && phase === "morning";

  return (
    <div className={`home${adapt && (phase === "winddown" || phase === "night") ? " home--quiet" : ""}`}>
      <header className="page-head">
        <div>
          <p className="page-head__eyebrow">
            {now.toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" })}
          </p>
          <h1 className="page-head__title">
            {greeting(now)}
            {session.user() ? `, ${capitalise(session.user()!)}` : ""}
          </h1>
        </div>
        <div className="row">
          <Glass as="button" shape="pill" interactive className="button button--icon" onClick={() => reload(true)} aria-label="Refresh">
            <RefreshCw className={refreshing ? "spin" : ""} aria-hidden="true" />
          </Glass>
        </div>
      </header>

      <HomeCore hud={hud} energy={siris?.energy} hideMine={hideMine} still={adapt && (phase === "winddown" || phase === "night")} area={adapt ? taskArea : undefined} />

      <Glass as="form" shape="pill" className="ask-bar" onSubmit={submitAsk} role="search">
        <SirisStar aria-hidden="true" />
        <input className="ask-bar__input" placeholder="Ask SirisAI anything…" value={ask} onChange={(e) => setAsk(e.target.value)} aria-label="Ask SirisAI" />
      </Glass>
      {!phone && <LinksStrip />}

      {phone && apps && apps.length > 0 && (
        <section className="app-suite" aria-label="Siris App Suite">
          <h2 className="sr-only">Siris App Suite</h2>
          <AppGrid apps={apps} onOpen={setOpen} layout="strip" />
        </section>
      )}

      {/* The morning's own card already holds Today's brief, so it takes this place; the rest of the day has this one. */}
      {morning ? <div className="now-focus"><WidgetBoundary name="focus">{focus}</WidgetBoundary></div> : <Glass as="section" className="now-card" aria-label="Your day">
        <div className="now-card__text">
          <h2 className="now-card__title">{partOfDay(now)}</h2>
          <p className="muted">{hideMine ? "The weather and the news." : "Weather, calendar, tasks and news."}</p>
        </div>
        <Glass as={Link} to="/brief" shape="pill" interactive className="button button--small now-card__brief" aria-label="Today's brief">
          <Sunrise aria-hidden="true" /> <span>Today's brief</span>
        </Glass>
      </Glass>}

      {testMode && <p className="guest-banner" role="status">Test mode: this copy reads live services but sends them nothing.</p>}
      {hideMine && (
        <p className="guest-banner" role="status">Guest mode is on: your calendar, email, health and notes are hidden.</p>
      )}
      {!hideMine && <AwayCard />}
      {adapt && !hideMine && <UsuallyNow places={usageRes.data?.usually?.[phase] ?? []} />}
      <InboxPanel />

      {(!online || stale) && apps && <OfflineNote online={online} />}
      {error && <div className="error-banner" role="alert" style={{ marginTop: 16 }}>{error}</div>}
      {attention > 0 && (
        <p className="muted" style={{ margin: "14px 6px 0" }}>
          {attention} app{attention === 1 ? " needs" : "s need"} attention: tap a badged icon for details.
        </p>
      )}

      <div className="home__alerts"><Cards>
      {!hideMine && <GoalsPromptCard />}
      {!hideMine && <DebriefCard />}
      {!hideMine && <NotWorkingCard />}
      {!hideMine && <SiteVisitHomeCard />}
      {!hideMine && <HomeWatchCard />}
      {!hideMine && <TakeItEasyCard />}
      {!hideMine && <EarlyNightCard />}
      {!hideMine && <SmartHomeCards />}
      {!hideMine && <RegisterDrafts home />}
      {adapt && !hideMine && <HereCard where={ctx?.where ?? null} />}
      {!hideMine && <ReviewCard />}
      {!hideMine && <UnusedCard />}
      {adapt && !hideMine && <MorningGymCard />}
      {adapt && phase === "work" && !hideMine && <WorkHomeCard />}
      {!morning && focus}
      </Cards></div>

      {sections.map(({ title, slots }) =>
        slots.shown.length > 0 && (
          <section key={title} aria-label={title === "Today" ? "Today's cards" : title}>
            <h2 className="section-title">{title}</h2>
            <div className="widget-grid">
              {slots.shown.map((slot) => (
                <div key={slot.id} data-home-widget={slot.id} style={{ display: "contents" }}>
                  <WidgetBoundary name={slot.id}>{slot.node}</WidgetBoundary>
                </div>
              ))}
            </div>
          </section>
        ),
      )}
      {adapt && (leftOutCount > 0 || showAll) && (
        <button type="button" className="show-more home__everything" onClick={() => setShowAll(!showAll)}>
          {showAll ? "Show less" : `Show everything (${leftOutCount} more)`}
        </button>
      )}
      <div className="customise-entry">
        <Glass as="button" shape="pill" interactive className="button button--small" onClick={() => setCustomising(true)}>
          <SlidersHorizontal aria-hidden="true" /> <span>Customise Home</span>
        </Glass>
        <button type="button" className="show-more" onClick={() => { setAdaptive(!adapt); setAdapt(!adapt); }}>
          {adapt ? "Changes with the time of day · turn off" : "Same order all day · let it change with the time of day"}
        </button>
        {adapt && (
          <button type="button" className="show-more" onClick={() => setTiming(true)}>
            <Clock3 size={13} aria-hidden="true" /> Times of day
          </button>
        )}
      </div>
      {!phone && apps && apps.length > 0 && (
        <>
          <h2 className="section-title">Siris App Suite</h2>
          <AppGrid apps={apps} onOpen={setOpen} />
        </>
      )}
      {open && <AppSheet appId={open.id} initial={open} onClose={() => setOpen(null)} />}
      {timing && <HomeTimes onClose={() => setTiming(false)} onSaved={() => ctxRes.reload(true).catch(() => undefined)} />}
      {customising && <HomeCustomise device={device} sections={editable} layout={layout} onChange={saveLayout} onClose={() => setCustomising(false)} />}
    </div>
  );
}

const HOME_KEYS = ["hub:apps", "sirisai:hud", "sirisai:widgets", "career:overview"];

/** "Offline · as of 7:42": Home is showing what it last fetched. */
function OfflineNote({ online }: { online: boolean }) {
  const at = oldestUpdate(HOME_KEYS);
  const when = at ? new Date(at).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" }) : null;
  const day = at && new Date(at).toDateString() !== new Date().toDateString() ? new Date(at).toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" }) + " " : "";
  return (
    <p className="offline-note" role="status">
      <WifiOff size={15} aria-hidden="true" /> {online ? "Can't reach SirisOS" : "Offline"}
      {when ? ` · showing what it had at ${day}${when}` : ""}
    </p>
  );
}

function capitalise(s: string): string {
  return s.charAt(0).toUpperCase() + s.slice(1);
}
