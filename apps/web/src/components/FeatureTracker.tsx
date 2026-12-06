import { useEffect, useMemo } from "react";
import { useLocation } from "react-router-dom";
import { features, type FeatureUse } from "../api/features";
import { useResource } from "../api/resource";
import { SECTIONS, sectionFor } from "./Sections";

/** 12.19: which sections and cards you've removed (Sections you use), for the menu, the tabs and the pages. */
export function useRemoved(): Set<string> {
  const res = useResource<FeatureUse>("features", () => features.get(), { staleMs: 30 * 60_000, persist: true });
  const ids = res.data?.removed_ids;
  return useMemo(() => new Set(ids ?? []), [ids]);
}

const today = () => new Date().toLocaleDateString("en-CA");
const IN_VIEW_MS = 3000;

/** Once a day per id on this device (each day's keys replace the last). */
function fresh(kind: "present" | "used", ids: string[]): string[] {
  const key = `sirisos.features.${kind}`;
  let doc: { day: string; ids: string[] } = { day: today(), ids: [] };
  try { const saved = JSON.parse(localStorage.getItem(key) || "null"); if (saved?.day === today()) doc = saved; } catch { /* private mode */ }
  const known = new Set(doc.ids);
  const out = ids.filter((id) => !known.has(id));
  if (out.length) { try { localStorage.setItem(key, JSON.stringify({ day: doc.day, ids: [...doc.ids, ...out].slice(-600) })); } catch { /* still send */ } }
  return out;
}

function send(present: { id: string; kind: "section" | "sub"; label: string; section?: string }[], used: string[]) {
  const p = present.filter((x) => fresh("present", [x.id]).length);
  const u = fresh("used", used);
  if (p.length || u.length) features.seen(p, u).catch(() => undefined);
}

/** The page's cards: the outermost labelled sections in the page, not ones marked data-feature-skip (names that change). */
function cards(root: Element): HTMLElement[] {
  return [...root.querySelectorAll<HTMLElement>("section[aria-label]")].filter((el) =>
    !el.closest("[data-feature-skip]") && !el.parentElement?.closest("section[aria-label]") && !el.closest(".dock, .sidebar, .section-tabs, .sheet, [role=\"dialog\"]"));
}

function outermost(el: Element | null): HTMLElement | null {
  let hit: HTMLElement | null = null;
  for (let e = el?.closest<HTMLElement>("section[aria-label]") ?? null; e; e = e.parentElement?.closest<HTMLElement>("section[aria-label]") ?? null) hit = e;
  return hit && !hit.closest("[data-feature-skip]") ? hit : null;
}

function quote(s: string): string {
  return `"${s.replace(/\\/g, "\\\\").replace(/"/g, '\\"')}"`;
}

/**
 * 12.19: tells SirisOS what's here and what you use, for "not used in three months" on Home.
 * - every section in the menu, once a day;
 * - on a page, its cards (found by name) and the ones you use: a tap or typing in it, or 3 seconds on screen.
 * Home's own cards aren't counted here (Home learns from those itself). Removed cards are hidden on their page.
 */
export function FeatureTracker() {
  const { pathname } = useLocation();
  const removed = useRemoved();
  useEffect(() => {
    send(SECTIONS.flatMap((g) => g.sections.flatMap((s) => s.tabs.filter((t) => t.to !== "/").map((t) => ({ id: t.to, kind: "section" as const, label: t.label, section: s.label })))), []);
  }, []);
  // Removed cards: hidden on their page, by name.
  const page = sectionFor(pathname)?.tab.to ?? null;
  useEffect(() => {
    const rules = [...removed].filter((id) => id.includes("#") && id.startsWith(`${page}#`))
      .map((id) => `main.shell section[aria-label=${quote(id.slice(id.indexOf("#") + 1))}] { display: none !important; }`);
    let style = document.getElementById("sirisos-removed") as HTMLStyleElement | null;
    if (!style) { style = document.createElement("style"); style.id = "sirisos-removed"; document.head.appendChild(style); }
    style.textContent = rules.join("\n");
  }, [removed, page]);
  useEffect(() => {
    const hit = sectionFor(pathname);
    const main = document.querySelector("main.shell");
    if (!hit || hit.tab.to === "/" || !main) return;
    const base = hit.tab.to;
    const idOf = (el: HTMLElement) => `${base}#${el.getAttribute("aria-label")}`;
    const timers = new Map<Element, number>();
    const io = typeof IntersectionObserver === "undefined" ? null : new IntersectionObserver((entries) => {
      for (const e of entries) {
        if (e.isIntersecting && e.intersectionRatio >= 0.5) {
          if (!timers.has(e.target)) timers.set(e.target, window.setTimeout(() => send([], [idOf(e.target as HTMLElement)]), IN_VIEW_MS));
        } else {
          window.clearTimeout(timers.get(e.target)); timers.delete(e.target);
        }
      }
    }, { threshold: [0, 0.5] });
    const watched = new Set<Element>();
    let pending = 0;
    const scan = () => {
      const found = cards(main);
      send(found.map((el) => ({ id: idOf(el), kind: "sub" as const, label: el.getAttribute("aria-label") || "", section: hit.tab.label })), []);
      for (const el of found) if (!watched.has(el)) { watched.add(el); io?.observe(el); }
    };
    const later = () => { window.clearTimeout(pending); pending = window.setTimeout(scan, 800); };
    const mo = typeof MutationObserver === "undefined" ? null : new MutationObserver(later);
    mo?.observe(main, { childList: true, subtree: true });
    later();
    const use = (ev: Event) => { const el = outermost(ev.target as Element); if (el && main.contains(el)) send([], [idOf(el)]); };
    document.addEventListener("pointerdown", use, true);
    document.addEventListener("keydown", use, true);
    return () => {
      window.clearTimeout(pending); mo?.disconnect(); io?.disconnect();
      timers.forEach((t) => window.clearTimeout(t));
      document.removeEventListener("pointerdown", use, true); document.removeEventListener("keydown", use, true);
    };
  }, [pathname]);
  return null;
}
