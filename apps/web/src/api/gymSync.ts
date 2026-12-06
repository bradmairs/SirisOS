/** The workout in progress, kept in step with SirisOS (12.26).
 *
 * It used to live only in the browser that started it. Now every change is also put on the server, and each screen
 * asks for it every few seconds, so a workout started on the iPhone shows on the PC, and sets ticked on the Watch
 * show on the phone. A correction to a saved workout ("editing") stays on this device.
 */
import { useEffect, useState } from "react";
import { api, ApiError } from "./client";
import { loadActive, loadPlan, loadRest, onActiveChange, saveActive, savePlan, saveRest, type Plan, type Rest, type Session } from "./gym";

export interface Vitals { hr: number | null; kcal: number | null; at?: string }
interface Doc { session: Session | null; plan: Plan | null; rest: Rest | null; rev: number; by: string;
  ended: { id: string; how: "finished" | "discarded" } | null; vitals: Vitals | null }

const URL = "/api/v1/gym/active";
const REV = "sirisos.gym.active.rev";
export const ACTIVE_EVENT = "sirisos:gym-active";
const VITALS_EVENT = "sirisos:vitals";
const VITALS_FRESH_MS = 20_000;

let applying = false;
let busy = false;
let dirty = false;
let timer: number | undefined;
let vitals: (Vitals & { seen: number }) | null = null;
let ending: string | null = null;  // finished here, and the server's still being told: don't take it back

const rev = (): number => { try { return Number(window.localStorage.getItem(REV)) || 0; } catch { return 0; } };
const setRev = (n: number) => { try { window.localStorage.setItem(REV, String(n)); } catch { /* storage off */ } };
const changed = () => window.dispatchEvent(new Event(ACTIVE_EVENT));
/** In the iPhone app: tell it at once, so the Watch hears without waiting for its next look. */
const tellApp = () => { try { (window as unknown as { webkit?: { messageHandlers?: { sirisos?: { postMessage: (m: unknown) => void } } } }).webkit?.messageHandlers?.sirisos?.postMessage({ type: "gym" }); } catch { /* not the app */ } };

function setVitals(v: Vitals | null) {
  if (!v || (v.hr == null && v.kcal == null)) return;
  vitals = { ...v, seen: Date.now() };
  window.dispatchEvent(new Event(VITALS_EVENT));
}

/** Take the server's copy as this device's. */
function adopt(doc: Doc) {
  applying = true;
  try {
    if (doc.session) {
      if (doc.plan) savePlan(doc.session.id, doc.plan);
      saveActive(doc.session);
      saveRest(doc.rest && doc.rest.session === doc.session.id ? doc.rest : null);
    } else {
      const mine = loadActive();
      if (mine) savePlan(mine.id, null);
      saveActive(null);
      saveRest(null);
    }
  } finally { applying = false; }
  setRev(doc.rev);
  changed();
}

/** Both changed it: keep this device's, plus any set the other one ticked (or added) meanwhile. */
export function mergeActive(mine: Session, theirs: Session): Session {
  const used = new Set<number>();
  const entries = mine.entries.map((e) => {
    const ti = theirs.entries.findIndex((t, i) => !used.has(i) && t.exercise === e.exercise);
    if (ti < 0) return e;
    used.add(ti);
    const t = theirs.entries[ti];
    const sets = e.sets.map((x, i) => (t.sets[i]?.done && !x.done ? t.sets[i] : x));
    return { ...e, sets: [...sets, ...t.sets.slice(e.sets.length)] };
  });
  return { ...mine, entries: [...entries, ...theirs.entries.filter((_, i) => !used.has(i))] };
}

async function push(): Promise<void> {
  if (busy) { dirty = true; return; }
  const s = loadActive();
  dirty = false;
  if (!s || s.editing) return;
  busy = true;
  try {
    const doc = await api<Doc>(URL, { method: "PUT", body: JSON.stringify({ session: s, plan: loadPlan(s.id), rest: loadRest(s.id), base: rev(), by: "web" }) });
    setRev(doc.rev);
    tellApp();
  } catch (e) {
    if (e instanceof ApiError && e.status === 409) {
      try {
        const doc = await api<Doc>(URL);
        if (!doc.session || doc.session.id !== s.id) adopt(doc);  // finished or discarded elsewhere, or another workout's going
        else { adopt({ ...doc, session: mergeActive(loadActive() ?? s, doc.session) }); dirty = true; }
      } catch { /* offline: next time */ }
    }
    // Anything else (offline, an older SirisOS): it stays on this device, and goes up with the next change or look.
  } finally {
    busy = false;
    if (dirty) schedule();
  }
}

function schedule() {
  dirty = true;
  window.clearTimeout(timer);
  timer = window.setTimeout(() => { timer = undefined; void push(); }, 250);
}

/** Ask SirisOS for the workout in progress, and take it if it's newer. */
export async function pullActive(): Promise<void> {
  if (busy || dirty) return;
  let doc: Doc;
  try { doc = await api<Doc>(URL); } catch { return; }
  setVitals(doc.vitals);
  if (busy || dirty) return;  // changed here while asking: that goes up first
  const mine = loadActive();
  if (mine?.editing) return;
  if (doc.session) {
    if (doc.session.id === ending) return;
    if (!mine || doc.rev !== rev()) adopt(doc);
  } else if (mine) {
    if (doc.ended?.id === mine.id) adopt(doc);
    else schedule();  // started before 12.26, or with no signal: put it up
  } else if (doc.rev !== rev()) setRev(doc.rev);
}

/** Finished or discarded here: it's over everywhere (the Watch's workout ends too). */
export function endActive(id: string, how: "finished" | "discarded"): void {
  window.clearTimeout(timer); timer = undefined; dirty = false;
  ending = id;
  void api<Doc>(`${URL}?id=${encodeURIComponent(id)}&how=${how}&by=web`, { method: "DELETE" }).then((doc) => { setRev(doc.rev); tellApp(); }).catch(() => {});
}

let started = 0;
/** Keep in step while the app's open: every 3 s on the workout itself, every 10 s elsewhere. */
export function startActiveSync(fast: () => boolean): () => void {
  started += 1;
  const off = onActiveChange(() => { if (!applying) schedule(); });
  let last = 0;
  const look = () => {
    if (document.visibilityState !== "visible") return;
    const every = fast() || loadActive() ? 3000 : 10_000;
    if (Date.now() - last < every - 100) return;
    last = Date.now();
    void pullActive();
  };
  const now = () => { last = 0; look(); };
  const fromApp = (e: Event) => { const d = (e as CustomEvent<Vitals>).detail; if (d) setVitals(d); };
  const id = window.setInterval(look, 1000);
  document.addEventListener("visibilitychange", now);
  window.addEventListener("sirisos:gym-pull", now);
  window.addEventListener("sirisos:app-vitals", fromApp);
  look();
  return () => {
    started -= 1;
    off(); window.clearInterval(id);
    document.removeEventListener("visibilitychange", now);
    window.removeEventListener("sirisos:gym-pull", now);
    window.removeEventListener("sirisos:app-vitals", fromApp);
  };
}

/** Redraw when the workout in progress changes from somewhere else. */
export function useActiveWorkout(): Session | null {
  const [, tick] = useState(0);
  useEffect(() => {
    const on = () => tick((n) => n + 1);
    window.addEventListener(ACTIVE_EVENT, on);
    return () => window.removeEventListener(ACTIVE_EVENT, on);
  }, []);
  return loadActive();
}

/** Live heart rate and calories from the Watch, while they're fresh. */
export function useVitals(): Vitals | null {
  const [, tick] = useState(0);
  useEffect(() => {
    const on = () => tick((n) => n + 1);
    window.addEventListener(VITALS_EVENT, on);
    const id = window.setInterval(on, 5000);
    return () => { window.removeEventListener(VITALS_EVENT, on); window.clearInterval(id); };
  }, []);
  return vitals && Date.now() - vitals.seen < VITALS_FRESH_MS ? vitals : null;
}

export function resetActiveSyncForTests() { applying = false; busy = false; dirty = false; window.clearTimeout(timer); timer = undefined; vitals = null; ending = null; }
