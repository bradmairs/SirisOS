import { useCallback, useEffect, useLayoutEffect, useRef, useState, type PointerEvent as ReactPointerEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { Sunrise } from "lucide-react";
import { brain } from "../api/hub";
import { adaptive, homeContext, localPhase, type DayPhase, type HomeContext } from "../api/home";
import { useResource } from "../api/resource";
import type { InboxItem } from "../api/types";
import { Glass } from "./Glass";
import { useInbox } from "./Inbox";
import { NAV } from "./Sidebar";
import { openHref, sectionFor } from "./Sections";
import { nativeTabBar, onNativeTab, sendTabs, type NativeTab } from "../api/nativeApp";

type Tab = (typeof NAV)[number];

function reducedMotion(): boolean {
  return !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
}

/** Every screen a tab can be, with the short labels the bar has room for. */
const SCREENS: Record<string, Tab> = {
  ...Object.fromEntries(NAV.map((n) => [n.to, n])),
  "/brief": { to: "/brief", label: "Brief", Icon: Sunrise, end: false },
};
const SHORT: Record<string, string> = { "/review": "Review", "/year": "Year", "/status": "Status", "/engineering": "Engineering" };
const tab = (to: string): Tab => ({ ...SCREENS[to], label: SHORT[to] ?? SCREENS[to].label });

/**
 * The tab bar follows where you are and the part of the day (4.94, 4.95). The first three are
 * always Home, SirisAI and Siris. Unless you've picked them in Times of day:
 * - the fourth is the brief in the morning, Wrap Up from wind down, and Links otherwise;
 * - the fifth is Work in work hours (8:00 to 4:30 on weekdays; 7.2), Smart Home when you're home,
 *   Tasks when you're out, and Career when SirisAI can't tell.
 * - at the gym the fifth is SETSTRA, and at work it's Work, whatever the time (12.55);
 * - from 6 to 8 am, SETSTRA takes the fifth (or the fourth, if you've picked the fifth; 6.97).
 * With "Changes with the time of day" off it's Links and Career all day.
 */
export function dockItems(ctx: Pick<HomeContext, "phase" | "home" | "dock" | "where"> | null, adapt = true, at = new Date()): Tab[] {
  const fixed = NAV.filter((n) => n.dock !== false && n.to !== "/links" && n.to !== "/career");
  if (!adapt) return [...fixed, tab("/links"), tab("/career")];
  const phase: DayPhase = ctx?.phase ?? localPhase();
  const fourth = ctx?.dock?.fourth && ctx.dock.fourth !== "auto" ? ctx.dock.fourth
    : phase === "morning" ? "/brief" : phase === "winddown" || phase === "night" ? "/wrapup" : "/links";
  const fifth = ctx?.dock?.fifth && ctx.dock.fifth !== "auto" ? ctx.dock.fifth
    : ctx?.where?.place === "gym" ? "/gym" : ctx?.where?.place === "work" || phase === "work" ? "/work" : ctx?.home === true ? "/house" : ctx?.home === false ? "/tasks" : "/career";
  const slots = [fourth, fifth];
  if (gymTime(at) && !slots.includes("/gym")) {
    const free = ctx?.dock?.fifth && ctx.dock.fifth !== "auto" ? (ctx.dock.fourth && ctx.dock.fourth !== "auto" ? -1 : 0) : 1;
    if (free >= 0) slots[free] = "/gym";
  }
  return [...fixed, ...slots.filter((to) => SCREENS[to]).map(tab)];
}

/** Gym time on the tab bar: 6:00 to 7:59 am, by this device's clock. */
export function gymTime(at: Date): boolean {
  return at.getHours() >= 6 && at.getHours() < 8;
}

// Inbox items about the house: the intruder and presence checks, Home Assistant, cameras, protocols.
const HOME_SOURCE = /intruder|presence|departure|home_assistant|camera|frigate|protocol|doorbell|garage|lock/i;

/** Which tabs have something waiting (4.95): Siris when the brain's inbox has notes to sort or a
 *  brain item is open, Smart Home when the house wants you. */
export function dockBadges(items: Pick<InboxItem, "source" | "app">[], brainInbox: number): Record<string, string> {
  const badges: Record<string, string> = {};
  const brainItems = items.filter((i) => i.source === "second-brain").length;
  if (brainItems + brainInbox > 0) badges["/brain"] = `${brainItems + brainInbox} waiting in the brain`;
  const house = items.filter((i) => HOME_SOURCE.test(`${i.source} ${i.app}`)).length;
  if (house > 0) badges["/house"] = `${house} thing${house === 1 ? "" : "s"} at home need${house === 1 ? "s" : ""} you`;
  return badges;
}

/** 12.47: the SF Symbol for each screen, for the iPhone app's own tab bar (its fallback is a grid). */
export const SYMBOLS: Record<string, string> = {
  "/": "house", "/assistant": "sparkles", "/brain": "brain", "/links": "square.grid.2x2", "/career": "rosette",
  "/brief": "sunrise", "/wrapup": "moon.stars", "/work": "briefcase", "/house": "homekit", "/tasks": "checklist",
  "/gym": "dumbbell", "/projects": "folder", "/review": "calendar", "/year": "chart.bar", "/health": "heart.text.square",
  "/life": "doc.text", "/budget": "wallet.bifold", "/tax": "doc.text.magnifyingglass", "/meals": "fork.knife", "/plants": "leaf", "/shoes": "shoe",
  "/week": "calendar.badge.clock", "/travel": "airplane", "/things": "shippingbox", "/gifts": "gift",
  "/fitness": "figure.walk", "/timeline": "clock.arrow.circlepath", "/ask": "questionmark.bubble", "/trails": "mountain.2",
  "/site-visit": "hammer", "/register": "list.bullet.clipboard", "/engineering": "ruler", "/status": "waveform.path.ecg", "/jobs": "timer", "/cron": "clock.badge.checkmark",
  "/costs": "bolt.house", "/car": "car", "/year/review": "book.pages",
  "/changes": "arrow.uturn.backward", "/speed": "gauge.with.needle",
  "/done-for-you": "hands.sparkles", "/homelab": "network", "/terminal": "terminal", "/security": "checkmark.shield",
};

/** The tabs as the app's bar wants them. */
export function nativeTabs(tabs: Pick<Tab, "to" | "label">[], badges: Record<string, string>): NativeTab[] {
  return tabs.map(({ to, label }) => ({ to, label, symbol: SYMBOLS[to] ?? "square.grid.2x2", ...(badges[to] ? { badge: badges[to] } : {}) }));
}

/** Open overlays the app's bar would sit on top of: sheets and dialogs, the menu. */
export const COVERS = '[role="dialog"], [aria-modal="true"], .sidebar--open';

/** The tabs, the one you're on and what's waiting, on the clock as well as on data. */
function useDockTabs() {
  // The same context Home reads (shared and cached), so the two agree.
  const ctx = useResource<HomeContext>("home:context", () => homeContext(), { refreshMs: 2 * 60_000, persist: true });
  const brainInbox = useResource("brain:inbox:count", () => brain.inboxCount(), { staleMs: 600_000, persist: true });
  const { items } = useInbox();
  const badges = dockBadges(items, brainInbox.data?.count ?? 0);
  // The bar changes on the clock, not only when data does; back from the background counts too.
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const tick = () => setNow(new Date());
    const timer = window.setInterval(tick, 30_000);
    document.addEventListener("visibilitychange", tick);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", tick);
    };
  }, []);
  const location = useLocation();
  const navigate = useNavigate();
  const tabs = dockItems(ctx.data ?? null, adaptive(), now);
  const active = activeTab(tabs, location.pathname);
  // 12.89.3: a tab opens where you last were in it, since the app was opened; the one you're on goes back to its start.
  const hrefs = tabs.map((t, i) => (i === active ? t.to : openHref(t.to, t.label, tabs.map((o) => o.to))));
  return { tabs, active, badges, hrefs, location, navigate };
}

/** Phone tab bar. Wide screens use the sidebar instead (hidden in CSS). 12.47: in the iPhone app on iOS 26 the app
 *  draws it natively instead, and this tells it what to show. `hidden` during a workout. */
export function Dock({ hidden = false }: { hidden?: boolean }) {
  if (nativeTabBar()) return <NativeDock hidden={hidden} />;
  return hidden ? null : <WebDock />;
}

/** Whether a sheet, a dialog or the menu is open over the page. */
export function useCovered(by = COVERS): boolean {
  const [covered, setCovered] = useState(() => !!document.querySelector(by));
  useEffect(() => {
    let frame = 0;
    const look = () => {
      if (frame) return;
      frame = requestAnimationFrame(() => { frame = 0; setCovered(!!document.querySelector(by)); });
    };
    const watch = new MutationObserver(look);
    watch.observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ["class", "role", "aria-modal"] });
    look();
    return () => { watch.disconnect(); if (frame) cancelAnimationFrame(frame); };
  }, [by]);
  return covered;
}

/** 12.47: no bar on the page: the app's Liquid Glass bar shows these tabs, and a tap there comes back here. */
function NativeDock({ hidden }: { hidden: boolean }) {
  const { tabs, active, badges, hrefs, location, navigate } = useDockTabs();
  const covered = useCovered();
  // 12.59.2: marks the page, so what sits above the bar (the chat's composer) goes by Apple's bar, not the web dock.
  useEffect(() => {
    document.documentElement.classList.add("native-tabs");
    return () => document.documentElement.classList.remove("native-tabs");
  }, []);
  const payload = JSON.stringify([nativeTabs(tabs, badges), active, hidden || covered, location.pathname + location.search]);
  useEffect(() => {
    const [t, a, h, path] = JSON.parse(payload) as [NativeTab[], number, boolean, string];
    sendTabs(t, a, h, path);
  }, [payload]);
  // Gone when the page goes (signed out): the app takes its bar away.
  useEffect(() => () => sendTabs([], -1, true), []);
  const here = useRef(location);
  here.current = location;
  const goes = useRef<Record<string, string>>({});
  goes.current = Object.fromEntries(tabs.map((t, i) => [t.to, hrefs[i]]));
  useEffect(() => onNativeTab((to) => {
    // As on the web bar: the tab you're on goes back to the top.
    if (here.current.pathname === to && !here.current.search) window.scrollTo({ top: 0, behavior: reducedMotion() ? "auto" : "smooth" });
    else navigate(goes.current[to] ?? to);
  }), [navigate]);
  return null;
}

function WebDock() {
  const { tabs, active, badges, hrefs, location, navigate } = useDockTabs();

  // 10.3: one bubble (the "lens") that slides to the tab you're on, and follows your finger when you drag along the
  // bar, like iOS's Liquid Glass tab bar. Let go over a tab to open it.
  // 10.31: the lens is moved straight on the element (no re-render per finger move), measured again whenever the bar
  // changes size, and swells on an inner layer with its own spring, so it lines up and stays smooth on iPhone.
  const bar = useRef<HTMLElement>(null);
  const lens = useRef<HTMLSpanElement>(null);
  const spots = useRef<{ x: number; w: number }[]>([]);
  const [dragging, setDragging] = useState(false);
  const [over, setOver] = useState(-1);
  const gesture = useRef({ id: -1, startX: 0, moved: false, over: -1, swallowClick: false, frame: 0, x: 0 });

  const place = useCallback((x: number, w: number, instant: boolean) => {
    const el = lens.current;
    if (!el) return;
    el.style.transition = instant ? "width 0.18s ease, opacity 0.2s ease" : "";
    el.style.transform = `translate3d(${x}px, 0, 0)`;
    el.style.width = `${w}px`;
    el.style.opacity = "1";
  }, []);
  // The tab you're on, read through a ref so the size watcher below never has to be rebuilt (10.32: rebuilding it on
  // every tab change fired it at once, which jumped the lens instead of sliding it).
  const activeRef = useRef(active);
  activeRef.current = active;
  const settle = useCallback((instant = false) => {
    const s = spots.current[activeRef.current];
    const el = lens.current;
    if (!el) return;
    if (!s) { el.style.opacity = "0"; return; }
    place(s.x, s.w, instant);
  }, [place]);
  const measure = useCallback(() => {
    const el = bar.current;
    if (!el) return;
    const left = el.getBoundingClientRect().left;
    spots.current = Array.from(el.querySelectorAll<HTMLElement>(".dock__item")).map((i) => {
      const r = i.getBoundingClientRect();
      return { x: r.left - left - el.clientLeft, w: r.width };
    });
  }, []);
  // When the bar's size really changes (fonts, rotation, the safe area settling), the lens jumps to the right place.
  const width = useRef(0);
  const remeasure = useCallback(() => {
    const w = bar.current?.getBoundingClientRect().width ?? 0;
    if (Math.abs(w - width.current) < 0.5) return;
    width.current = w;
    measure();
    if (!gesture.current.moved) settle(true);
  }, [measure, settle]);

  const placed = useRef(false);
  const lastActive = useRef(active);
  const moving = useRef(0);
  useLayoutEffect(() => {
    // The first placement doesn't slide in from the left; a change of tab after that (a tap, or the page changing
    // some other way) slides the lens across, like iOS.
    measure();
    width.current = bar.current?.getBoundingClientRect().width ?? 0;
    settle(!placed.current);
    // A tap (not a drag): the glass swells a little while it travels and settles as it lands.
    const el = bar.current;
    if (placed.current && el && !gesture.current.moved && lastActive.current !== active && lastActive.current >= 0 && active >= 0) {
      el.classList.add("dock--moving");
      window.clearTimeout(moving.current);
      moving.current = window.setTimeout(() => el.classList.remove("dock--moving"), 260);
    }
    lastActive.current = active;
    placed.current = true;
  }, [measure, settle, active, tabs.map((t) => t.to).join("|")]);
  useEffect(() => () => window.clearTimeout(moving.current), []);
  useEffect(() => {
    const el = bar.current;
    if (!el) return;
    const ro = typeof ResizeObserver !== "undefined" ? new ResizeObserver(() => remeasure()) : null;
    ro?.observe(el);
    window.addEventListener("resize", remeasure);
    document.fonts?.ready.then(remeasure).catch(() => undefined);
    return () => { ro?.disconnect(); window.removeEventListener("resize", remeasure); };
  }, [remeasure]);

  const overAt = (x: number): number => {
    let best = 0;
    spots.current.forEach((s, i) => { if (x >= s.x) best = i; });
    return best;
  };
  const down = (e: ReactPointerEvent<HTMLElement>) => {
    if (e.pointerType === "mouse" && e.button !== 0) return;
    const left = bar.current?.getBoundingClientRect().left ?? 0;
    gesture.current = { ...gesture.current, id: e.pointerId, startX: e.clientX, moved: false, over: overAt(e.clientX - left), swallowClick: false };
  };
  const move = (e: ReactPointerEvent<HTMLElement>) => {
    const g = gesture.current;
    const el = bar.current;
    if (g.id !== e.pointerId || !el || !spots.current.length) return;
    if (!g.moved && Math.abs(e.clientX - g.startX) < 8) return;
    if (!g.moved) {
      g.moved = true;
      el.setPointerCapture?.(e.pointerId);  // only once it's a drag, so a plain tap still taps the tab
      setDragging(true);
    }
    g.x = e.clientX - el.getBoundingClientRect().left;
    const o = overAt(g.x);
    if (o !== g.over) {
      g.over = o;
      setOver(o);
      navigator.vibrate?.(8);
    }
    if (!g.frame) {
      g.frame = requestAnimationFrame(() => {
        g.frame = 0;
        const s = spots.current;
        const w = s[g.over]?.w ?? s[0].w;
        const x = Math.min(s[s.length - 1].x, Math.max(s[0].x, g.x - w / 2));
        place(x, w, true);
      });
    }
  };
  const finish = (e: ReactPointerEvent<HTMLElement>, go: boolean) => {
    const g = gesture.current;
    if (g.id !== e.pointerId) return;
    g.id = -1;
    if (g.frame) { cancelAnimationFrame(g.frame); g.frame = 0; }
    if (!g.moved) return;
    g.moved = false;
    g.swallowClick = true;
    window.setTimeout(() => { g.swallowClick = false; }, 80);
    setDragging(false);
    setOver(-1);
    const to = hrefs[g.over];
    const s = spots.current[g.over];
    if (go && to && g.over !== active) {
      if (s) place(s.x, s.w, false);  // land on the tab now; the page follows
      navigate(to);
    } else {
      settle(false);
    }
  };

  return (
    <Glass as="nav" shape="pill" className={`dock${dragging ? " dock--dragging" : ""}`} aria-label="Main" ref={bar}
      onPointerDown={down} onPointerMove={move} onPointerUp={(e: ReactPointerEvent<HTMLElement>) => finish(e, true)}
      onPointerCancel={(e: ReactPointerEvent<HTMLElement>) => finish(e, false)}
      onClickCapture={(e: React.MouseEvent) => { if (gesture.current.swallowClick) { e.preventDefault(); e.stopPropagation(); } }}>
      <span className="dock__lens" ref={lens} aria-hidden="true" style={{ opacity: 0 }}><span className="dock__lens-glass" /></span>
      {tabs.map(({ to, label, Icon }, i) => (
        <Link key={to} to={hrefs[i]} aria-current={i === active ? "page" : undefined} className={`dock__item${dragging && over === i ? " dock__item--over" : ""}`} aria-label={badges[to] ? `${label}: ${badges[to]}` : undefined}
          onClick={(e) => {
            // 9.8: tapping the tab you're already on goes back to the top of the page, as in iOS apps.
            if (location.pathname === to && !location.search) {
              e.preventDefault();
              window.scrollTo({ top: 0, behavior: reducedMotion() ? "auto" : "smooth" });
            }
          }}>
          <span className="dock__icon">
            <Icon size={22} strokeWidth={2} aria-hidden="true" />
            {badges[to] && <span className="dock__dot" aria-hidden="true" />}
          </span>
          <span>{label}</span>
        </Link>
      ))}
    </Glass>
  );
}

/** Which tab is the page you're on, or -1. 12.89.3: a page with no tab of its own lights the one that goes by its
 *  section's name (Site visit lights Work), as that tab can now open it. */
export function activeTab(tabs: (Pick<Tab, "to" | "end"> & { label?: string })[], pathname: string): number {
  const own = tabs.findIndex((t) => (t.end ? pathname === t.to : pathname === t.to || pathname.startsWith(`${t.to}/`)));
  if (own >= 0) return own;
  const section = sectionFor(pathname)?.section;
  return section && section.id !== "home" ? tabs.findIndex((t) => t.to === section.tabs[0].to && t.label === section.label) : -1;
}
