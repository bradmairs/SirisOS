import { useEffect, useLayoutEffect, useRef } from "react";
import { useRemoved } from "./FeatureTracker";
import { Link, useLocation, useNavigationType } from "react-router-dom";
import { usage as homeUsage, type Usage } from "../api/assist";
import { inPrepFrame } from "../api/prepare";
import {
  Brain, BriefcaseBusiness, Dumbbell, Footprints, HeartPulse, House, HousePlug, LayoutGrid, ListTodo, MoonStar, Server, Sparkles, Wallet, FileText,
} from "lucide-react";

/** 10.5: the side menu's groups. Screens that belong together share one entry and a row of tabs; every screen keeps its own
 * address, so links, notifications and Shortcuts still work. The phone tab bar and search still list every screen (NAV). */

export interface SectionTab { to: string; label: string; end?: boolean }
export interface Section { id: string; label: string; Icon: typeof House; tabs: SectionTab[]; /** Pages in it with no tab of their own. */ also?: string[] }
export interface SectionGroup { heading: string | null; sections: Section[] }

export const SECTIONS: SectionGroup[] = [
  { heading: null, sections: [
    { id: "home", label: "Home", Icon: House, tabs: [{ to: "/", label: "Home", end: true }, { to: "/sections", label: "Sections you use" }] },
  ] },
  { heading: "Daily", sections: [
    { id: "tasks", label: "Tasks", Icon: ListTodo, tabs: [{ to: "/tasks", label: "Tasks" }, { to: "/projects", label: "Projects" }] },
    { id: "gym", label: "SETSTRA", Icon: Dumbbell, tabs: [{ to: "/gym", label: "SETSTRA" }] },
    { id: "reviews", label: "Reviews", Icon: MoonStar, also: ["/review"], tabs: [{ to: "/wrapup", label: "Tonight" }, { to: "/timeline", label: "Timeline" }, { to: "/year", label: "This year" }] },
  ] },
  { heading: "You", sections: [
    { id: "health", label: "Health", Icon: HeartPulse, tabs: [{ to: "/health", label: "Health" }] },
    // 12.55: Fitness and SirisTrail on their own, so Health always opens on Health
    { id: "fitness", label: "Fitness", Icon: Footprints, tabs: [{ to: "/fitness", label: "Fitness" }, { to: "/trails", label: "SirisTrail" }, { to: "/shoes", label: "Shoes" }] },
    { id: "budget", label: "Budget", Icon: Wallet, tabs: [{ to: "/budget", label: "Budget" }, { to: "/costs", label: "Running costs" }, { to: "/tax", label: "Tax" }] },
  ] },
  { heading: "Home & life", sections: [
    { id: "household", label: "Household", Icon: HousePlug, tabs: [{ to: "/week", label: "Around the week" }, { to: "/meals", label: "Meals" }, { to: "/plants", label: "Plants" }, { to: "/house", label: "Smart Home" }] },
    { id: "life", label: "Life Admin", Icon: FileText, tabs: [{ to: "/life", label: "Life Admin" }, { to: "/travel", label: "Trips" }, { to: "/car", label: "Car" }, { to: "/things", label: "Things & People" }, { to: "/gifts", label: "Gift ideas" }] },
  ] },
  { heading: "Work", sections: [
    { id: "work", label: "Work", Icon: BriefcaseBusiness, tabs: [{ to: "/work", label: "Work" }, { to: "/site-visit", label: "Site visit" }, { to: "/engineering", label: "Engineering" }, { to: "/career", label: "Career" }] },
  ] },
  { heading: "Siris", sections: [
    { id: "assistant", label: "SirisAI", Icon: Sparkles, tabs: [{ to: "/assistant", label: "SirisAI" }] },
    { id: "brain", label: "Siris", Icon: Brain, tabs: [{ to: "/brain", label: "Siris" }] },
    { id: "links", label: "Links", Icon: LayoutGrid, tabs: [{ to: "/links", label: "Links" }] },
  ] },
  { heading: "Server", sections: [
    { id: "server", label: "Server", Icon: Server, tabs: [{ to: "/status", label: "Status" }, { to: "/jobs", label: "Jobs" }, { to: "/cron", label: "Cron" }, { to: "/changes", label: "Changes" }, { to: "/speed", label: "Speed" }, { to: "/done-for-you", label: "Done for you" }, { to: "/homelab", label: "Home Lab" }, { to: "/terminal", label: "Terminal" }, { to: "/handbook", label: "Handbook" }, { to: "/security", label: "Security" }] },
  ] },
];

/** 12.67: pages inside a section with no tab of their own, counted like one (Sections you use). */
export const SUBPAGES: { to: string; label: string; section: string }[] = [
  { to: "/brief", label: "Daily brief", section: "Home" },
  { to: "/year/review", label: "Year in review", section: "Reviews" },
  { to: "/review", label: "Weekly review", section: "Reviews" },
  { to: "/tax/car", label: "Car logbook", section: "Tax" },
  { to: "/engineering/hydro", label: "SirisHydro", section: "Engineering" },
  { to: "/engineering/calculators", label: "Calculators", section: "Engineering" },
  { to: "/engineering/standards", label: "Standards library", section: "Engineering" },
  { to: "/engineering/minutes", label: "Meeting minutes", section: "Engineering" },
  { to: "/engineering/projects", label: "Engineering projects", section: "Engineering" },
];

const ALL = SECTIONS.flatMap((g) => g.sections);

const matches = (tab: SectionTab, path: string) => (tab.end ? path === tab.to : path === tab.to || path.startsWith(`${tab.to}/`));

/** The section (and tab) a path belongs to. */
export function sectionFor(path: string): { section: Section; tab: SectionTab } | null {
  for (const section of ALL) {
    const tab = section.tabs.find((t) => matches(t, path));
    if (tab) return { section, tab };
    if (section.also?.includes(path)) return { section, tab: section.tabs[0] };
  }
  return null;
}

/** How many sections stay in view in the side menu, besides Home. */
export const MENU_SHOWS = 6;
const LEARN_DAYS = 7;

/** The sections opened on the most days over the last four weeks. Null until a week has been counted and there are enough. */
export function mostUsed(u: Usage | null, hidden: Set<string> = new Set(), now: Date = new Date()): Set<string> | null {
  if (!u?.sections || !u.counting_since || (now.getTime() - new Date(`${u.counting_since}T00:00:00`).getTime()) / 86_400_000 < LEARN_DAYS) return null;
  const days = (path: string) => u.sections?.[path] ?? 0;
  const counted = ALL.filter((s) => s.id !== "home" && !hidden.has(s.id))
    .map((s) => ({ id: s.id, days: Math.max(...[...s.tabs.map((t) => t.to), ...(s.also ?? [])].map(days)) })).filter((s) => s.days > 0);
  if (counted.length < 3) return null;
  return new Set(["home", ...counted.sort((a, b) => b.days - a.days).slice(0, MENU_SHOWS).map((s) => s.id)]);
}

const KEY = "sirisos.section.";

/** Where a section's menu entry goes: the tab last used in it on this device, else its first. */
export function sectionHref(section: Section): string {
  try {
    const last = localStorage.getItem(KEY + section.id);
    if (last && section.tabs.some((t) => t.to === last)) return last;
  } catch { /* private mode */ }
  return section.tabs[0].to;
}

export function rememberTab(path: string) {
  const hit = sectionFor(path);
  if (!hit || hit.section.tabs.length < 2) return;
  try { localStorage.setItem(KEY + hit.section.id, hit.tab.to); } catch { /* private mode */ }
}

/** The row of tabs above a screen that shares its section with others. */
export function SectionTabs() {
  const { pathname } = useLocation();
  const hit = sectionFor(pathname);
  useEffect(() => rememberTab(pathname), [pathname]);
  const removed = useRemoved();
  const tabs = hit ? hit.section.tabs.filter((t) => !removed.has(t.to) || t === hit.tab) : [];  // 12.19: not pages you removed
  if (!hit || tabs.length < 2) return null;
  return (
    <nav className="section-tabs" aria-label={hit.section.label}>
      {tabs.map((t) => (
        <Link key={t.to} to={t.to} className={`section-tabs__tab${t === hit.tab ? " section-tabs__tab--on" : ""}`} aria-current={t === hit.tab ? "page" : undefined}>
          {t.label}
        </Link>
      ))}
    </nav>
  );
}

/** 10.61: every screen opens at its top. Moving between screens (the menu, the tab bar, a section's tabs, a link)
 * used to keep the last screen's scroll, so Health could open part-way down with its title and tabs out of sight.
 * Back and forward keep where you were; a link to a spot on a page (#id) goes there; tabs within a screen
 * (?view=) don't jump. */
/** 11.10: which sections you open, for Home's "Usually now" and for seeing what goes unused. Each tab counts once a day
 * per part of the day (the server works out which part); not while getting ready for offline. */
export function VisitTracker() {
  const { pathname } = useLocation();
  useEffect(() => {
    const hit = sectionFor(pathname);
    if (!hit || hit.tab.to === "/" || inPrepFrame()) return;
    const hour = new Date().getHours();
    const key = `sirisos.visit.${new Date().toLocaleDateString("en-CA")}.${Math.floor(hour / 3)}.${hit.tab.to}`;
    try { if (localStorage.getItem(key)) return; localStorage.setItem(key, "1"); } catch { /* still send */ }
    homeUsage.send([{ phase: "", widget: hit.tab.to, kind: "visit" }]).catch(() => undefined);
  }, [pathname]);
  return null;
}

export function ScrollToTop() {
  const { pathname, hash } = useLocation();
  const type = useNavigationType();
  const first = useRef(true);
  useLayoutEffect(() => {
    if (first.current) { first.current = false; return; }
    if (type === "POP" || hash) return;
    window.scrollTo(0, 0);
  }, [pathname]);  // eslint-disable-line react-hooks/exhaustive-deps
  return null;
}
