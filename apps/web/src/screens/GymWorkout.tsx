import { List } from "../components/List";
import { useEffect, useMemo, useRef, useState } from "react";
import { undoable } from "../components/Undo";
import { Link, useNavigate } from "react-router-dom";
import { ArrowDown, ArrowLeftRight, ArrowUp, BellRing, Check, ChevronLeft, ChevronRight, GalleryHorizontal, Link2, List as ListIcon, Mic, MoreHorizontal, Plus, StickyNote, Timer, Trash2, Trophy, X } from "lucide-react";
import { type Compare, type NoteAction, changeSet, chime, gym, loadActive, loadPlan, loadRest, moveEntry, parseSpoken, plates, saveActive, setE1rm, savePlan, saveRest, shortcuts, type Exercise, type GymRecord, type Plan, type Rest, type Session, type SetLog, type Summary } from "../api/gym";
import { keep, unreachable } from "../api/outbox";
import { brain } from "../api/hub";
import { micUnavailableReason, startRecording } from "../api/voice";
import { DecimalInput } from "../components/DecimalInput";
import { ShareWorkout } from "../components/WorkoutCard";
import { ExerciseImage } from "../components/ExerciseImage";
import { Glass } from "../components/Glass";
import { ExercisePicker, ExerciseSheet, fmtDay, kg, useGym } from "./Gym";
import { FeelPicker } from "./GymReview";
import { DoneNote } from "./GymNotes";
import { setsOf } from "./GymShared";

type Done = { summary?: Summary; records?: GymRecord[]; offline?: boolean; ai_pending?: boolean; compare?: Compare | null; note_actions?: NoteAction[] };
import { Sheet } from "../components/Sheet";
import { useResource } from "../api/resource";
import { FilmButton } from "./GymCards";
import { ACTIVE_EVENT, endActive } from "../api/gymSync";
import { LiveVitals } from "../components/LiveVitals";

/** The workout in progress (6.5): log each set against last time, a rest timer after each one,
 * plates for the bar, and finish (it waits on the phone if there's no signal). */
export function GymWorkoutScreen() {
  const navigate = useNavigate();
  const g = useGym().data;
  const [s, setS] = useState<Session | null>(() => loadActive());
  const [picking, setPicking] = useState(false);
  const [openEx, setOpenEx] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  // The rest timer is kept on the phone (8.6), so a reload doesn't lose it.
  const [rest, setRestState] = useState<Rest | null>(() => { const a = loadActive(); return a ? loadRest(a.id) : null; });
  const setRest = (r: Rest | null) => { setRestState(r); saveRest(r); };
  const [over, setOver] = useState<string | null>(null);  // "rest's over", on screen until the next tap (8.6)
  const [done, setDone] = useState<Done | null>(null);
  const [menu, setMenu] = useState<number | null>(null);  // the exercise whose ⋯ is open (8.7)
  const [notes, setNotes] = useState<Set<number>>(new Set());  // exercises whose note box is open
  const [removing, setRemoving] = useState<number | null>(null);  // 11.9: the exercise whose sets show a remove button
  const [rirAsk, setRirAsk] = useState<{ ei: number; name: string } | null>(null);  // 12.15: "How many more could you have done?"
  const [cheer, setCheer] = useState<string | null>(null);  // 12.15: a new best at a rep count
  const [listening, setListening] = useState(false);
  const [more, setMore] = useState(false);  // 11.14: RPE and set types for this workout, when Settings keeps them tucked away
  const [swapping, setSwapping] = useState<number | null>(null);
  // 11.7: the whole workout as a list, or one exercise at a time (kept on this phone).
  const [view, setViewState] = useState<View>(() => readView());
  const setView = (v: View) => { setViewState(v); try { localStorage.setItem(VIEW_KEY, v); } catch { /* private mode */ } };
  const [cur, setCur] = useState(() => { const a = loadActive(); return a ? firstUndone(a.entries) : 0; });
  const touchAt = useRef<{ x: number; y: number } | null>(null);
  const plan = useMemo<Plan | null>(() => (s ? loadPlan(s.id) : null), [s?.id]);
  // Last time for exercises the plan doesn't cover (9.0): an empty workout, one added or swapped in. Kept on the phone.
  const unplanned = [...new Set((s?.entries ?? []).map((e) => e.exercise).filter((id) => !(plan?.exercises.find((p) => p.exercise === id)?.last ?? []).length))].sort();
  const lastRes = useResource(`gym:last:${unplanned.join(",")}:${s?.editing ? s.id : ""}`, () => gym.last(unplanned, s?.editing ? s.id : undefined),
    { enabled: unplanned.length > 0, persist: true, staleMs: 300_000 });
  const lastFor = (id: string): { date?: string; sets: SetLog[] } => {
    const planned = plan?.exercises.find((p) => p.exercise === id)?.last ?? [];
    return planned.length ? { sets: planned } : (lastRes.data?.last?.[id] ?? { sets: [] });
  };
  useEffect(() => { document.title = "Workout · SirisOS"; }, []);
  // 12.26: changed on the Watch or another screen: show theirs. Finished or discarded there: it's over here too.
  useEffect(() => {
    const on = () => {
      const a = loadActive();
      if (!a && sRef.current && !sRef.current.editing) { setS(null); setRestState(null); navigate("/gym"); return; }
      if (a && !a.editing) {
        const before = sRef.current;
        setS(a);
        setRestState(loadRest(a.id));
        // 12.29: a set ticked on the Watch moves this page on too, as ticking it here does.
        if (before && before.id === a.id) setCur((c) => (doneIn(a.entries[c]) > doneIn(before.entries[c]) ? nextUp(a.entries, c) : c));
      }
    };
    window.addEventListener(ACTIVE_EVENT, on);
    return () => window.removeEventListener(ACTIVE_EVENT, on);
  }, [navigate]);
  // 8.8: the screen stays on while a workout's going (Settings can turn it off). iOS lets it go when the app's hidden,
  // so it's asked for again on coming back.
  const awake = !!s && !s.editing && (g?.settings.keep_awake ?? true);
  useEffect(() => {
    if (!awake || !("wakeLock" in navigator)) return;
    let lock: { release: () => Promise<void> } | null = null;
    let gone = false;
    const ask = async () => {
      if (document.visibilityState !== "visible" || gone) return;
      try { lock = await (navigator as Navigator & { wakeLock: { request: (t: "screen") => Promise<{ release: () => Promise<void> }> } }).wakeLock.request("screen"); } catch { /* low battery mode, or not allowed */ }
    };
    void ask();
    document.addEventListener("visibilitychange", ask);
    return () => { gone = true; document.removeEventListener("visibilitychange", ask); void lock?.release().catch(() => {}); };
  }, [awake]);
  // 8.8: sets said to Siri wait on SirisOS; they come in here every few seconds while the workout's on screen.
  const sRef = useRef(s);
  sRef.current = s;
  const byIdRef = useRef(new Map<string, Exercise>());
  byIdRef.current = new Map((g?.exercises ?? []).map((e) => [e.id, e] as const));
  const siri = !!s && !s.editing && !!g?.settings.voice_key;
  useEffect(() => {
    if (!siri) return;
    let busy = false;
    const pull = async () => {
      if (busy || document.visibilityState !== "visible") return;
      busy = true;
      try {
        const { items } = await gym.voiceLog();
        if (!items.length) return;
        let cur = sRef.current;
        const taken: string[] = [];
        const said: string[] = [];
        let last: { ei: number; si: number } | null = null;
        for (const it of items) {
          if (!cur) break;
          const r = applySaid(cur, { ...it.parsed, weight: it.parsed.weight ?? undefined }, byIdRef.current);
          taken.push(it.id);
          if ("error" in r) { said.push(r.error); continue; }
          cur = r.session; last = { ei: r.ei, si: r.si }; said.push(r.text);
        }
        if (cur && cur !== sRef.current) { setS(cur); saveActive(cur); }
        await gym.voiceAck(taken);
        setInfo(`From Siri: ${said.join(" ")}`);
        if (cur && last) { const t = restAfterRef.current(cur.entries, last.ei); if (t) startRestRef.current(t, nextTextRef.current(last.ei, last.si)); }
      } catch { /* offline: they wait on SirisOS */ } finally { busy = false; }
    };
    void pull();
    const id = window.setInterval(pull, 5000);
    return () => window.clearInterval(id);
  }, [siri]);
  const restAfterRef = useRef<(entries: Session["entries"], ei: number) => number>(() => 0);
  const startRestRef = useRef<(t: number, next: string) => void>(() => {});
  const nextTextRef = useRef<(ei: number, si: number) => string>(() => "");
  // 11.8.0: the screen no longer redraws every second (only the clock and the rest timer tick), so the end of a rest is
  // timed, and checked again on coming back to the app.
  const [restCheck, recheckRest] = useState(0);
  useEffect(() => {
    if (!rest) return;
    const t = window.setTimeout(() => recheckRest((n) => n + 1), Math.max(0, rest.until - Date.now()) + 50);
    const back = () => { if (document.visibilityState === "visible") recheckRest((n) => n + 1); };
    document.addEventListener("visibilitychange", back);
    return () => { window.clearTimeout(t); document.removeEventListener("visibilitychange", back); };
  }, [rest]);
  useEffect(() => {
    if (rest && Date.now() >= rest.until) {
      // Over while you're looking (8.6): a chime and a banner, as the push isn't shown while the app's open. One that ran
      // out a long while ago (the app was shut) just goes.
      setRest(null);
      if (Date.now() - rest.until < 60_000) { setOver(rest.next || "Next set."); if (document.visibilityState === "visible") chime.play(); }
    }
  }, [rest, restCheck]);  // eslint-disable-line react-hooks/exhaustive-deps
  if (done) return <Finished done={done} unit={g?.settings.unit ?? "kg"} extras={!!g?.settings.show_extras} />;
  const extras = !!g?.settings.show_extras || more;
  if (!s) {
    return (
      <Glass className="widget" style={{ marginTop: 16, minHeight: 0 }}>
        <p style={{ margin: 0 }}>No workout in progress.</p>
        <Link to="/gym" className="button button--primary" style={{ alignSelf: "flex-start" }}>Start one</Link>
      </Glass>
    );
  }
  const unit = g?.settings.unit ?? "kg";
  const byId = new Map((g?.exercises ?? []).map((e) => [e.id, e] as const));
  const update = (next: Session) => { setS(next); saveActive(next); };
  const restFor = (exercise: string) => plan?.exercises.find((p) => p.exercise === exercise)?.rest_s ?? g?.settings.rest_s ?? 90;
  const restBetween = g?.settings.rest_between_s ?? 120;
  /** The rest after ticking a set (8.6): the exercise's between sets, or the longer one between exercises once it's
   * (or its superset's) last set is done; none once everything is. `entries` is the workout with the set ticked. */
  const restAfter = (entries: Session["entries"], ei: number): number => {
    if (entries.every((e) => e.sets.every((x) => x.done))) return 0;
    const grp = entries[ei].group;
    // A superset's warm-ups go one exercise at a time, so there's a rest before the next of its own sets.
    const warming = !!grp && warmedUpLast(entries[ei]) && nextUp(entries, ei) === ei;
    if (!warming && !lastInGroup(ei)) return 0;
    const mine = entries.filter((e, i) => i === ei || (grp && e.group === grp));
    return mine.every((e) => e.sets.every((x) => x.done)) ? restBetween : restFor(entries[ei].exercise);
  };
  const here = g?.settings.gyms?.find((x) => x.id === s.gym) ?? (g ? { bar: g.settings.bar, plates: g.settings.plates } : undefined);
  /** In a superset, rest comes after the last exercise of the group (6.7). */
  const lastInGroup = (ei: number) => { const grp = s.entries[ei].group; return !grp || s.entries.map((e) => e.group).lastIndexOf(grp) === ei; };
  const link = (ei: number) => {
    const used = new Set(s.entries.map((e) => e.group).filter(Boolean));
    const letter = s.entries[ei].group ?? s.entries[ei + 1]?.group ?? ["A", "B", "C", "D", "E", "F"].find((l) => !used.has(l)) ?? "A";
    update({ ...s, entries: s.entries.map((e, i) => (i === ei || i === ei + 1 ? { ...e, group: letter } : e)) });
  };
  /** What comes after this set, for the rest-over notification. */
  const nextText = (ei: number, si: number) => {
    for (let i = ei; i < s.entries.length; i++) {
      const sets = s.entries[i].sets;
      const j = sets.findIndex((x, k) => !x.done && (i > ei || k > si));
      if (j >= 0) { const x = sets[j]; const w = x.weight ?? x.hint?.weight; return `${byId.get(s.entries[i].exercise)?.name ?? s.entries[i].exercise}, set ${j + 1}${w ? `: ${w} kg` : ""}`; }
    }
    return "That was the last set: finish when you're ready.";
  };
  /** Rest, with a push to the lock screen when it's over (6.9). */
  const startRest = (t: number, next: string) => {
    setOver(null);
    setRest(t ? { until: Date.now() + t * 1000, total: t, next, session: s.id } : null);
    if (!t) return;
    gym.rest(t, next).catch(() => {});  // the push to the lock screen; offline, the timer here still runs
    // A Shortcut given the seconds (8.6), e.g. one that starts a Clock timer, which shows on the lock screen as a Live Activity.
    shortcuts.run(g?.settings.shortcut_rest, "/gym/workout", String(t));
  };
  const stopRest = () => { setRest(null); gym.stopRest().catch(() => {}); };
  /** Log the next set by voice (6.9): "100 by 5", "bench 82.5 for 8 RPE 8". */
  async function voice() {
    if (!s) return;
    const why = micUnavailableReason();
    if (why) { setInfo(why); return; }
    setListening(true);
    try {
      const rec = await startRecording({ stopOnSilence: true, maxSeconds: 8, sampleRate: 16000 });
      const { text } = await brain.transcribe(await rec.done);
      const said = parseSpoken(text ?? "");
      if (!said) { setInfo(`Didn't catch a set in "${text}". Try "100 by 5".`); return; }
      const r = applySaid(s, said, byId);
      if ("error" in r) { setInfo(r.error); return; }
      update(r.session);
      setInfo(r.text);
      const t = restAfter(r.session.entries, r.ei);
      if (t) startRest(t, nextText(r.ei, r.si));
    } catch (e) {
      setInfo(e instanceof Error ? e.message : "Couldn't listen.");
    } finally { setListening(false); }
  }
  /** One at a time: go to an exercise and back to the top of the page. */
  const goTo = (i: number) => {
    setCur(Math.max(0, Math.min(i, s.entries.length - 1)));
    setMenu(null);
    window.scrollTo?.({ top: 0, behavior: "smooth" });
  };
  /** A swipe left or right on the card turns the page; one that starts on the sets (swipe a set to delete it) or a box doesn't. */
  const swipeStart = (e: React.TouchEvent) => {
    const el = e.target as HTMLElement;
    touchAt.current = el.closest(".gym-sets, input, textarea, .gym-entry__menu") ? null : { x: e.touches[0].clientX, y: e.touches[0].clientY };
  };
  const swipeEnd = (e: React.TouchEvent) => {
    const from = touchAt.current;
    touchAt.current = null;
    if (!from) return;
    const dx = e.changedTouches[0].clientX - from.x, dy = e.changedTouches[0].clientY - from.y;
    if (Math.abs(dx) > 60 && Math.abs(dx) > 2 * Math.abs(dy)) goTo(cur + (dx < 0 ? 1 : -1));
  };
  restAfterRef.current = restAfter;
  startRestRef.current = startRest;
  nextTextRef.current = nextText;
  /** Move an exercise up or down (8.6). */
  const move = (ei: number, by: number) => {
    update({ ...s, entries: moveEntry(s.entries, ei, ei + by) });
    if (view === "focus") setCur(ei + by);   // one at a time, the page follows the exercise
  };
  const unlink = (ei: number) => update({ ...s, entries: s.entries.map((e, i) => (i === ei ? { ...e, group: null } : e)) });
  const doneSets = s.entries.reduce((n, e) => n + e.sets.filter((x) => x.done).length, 0);

  /** Discarding stops the Watch too (7.61): the finish Shortcut runs, told "discarded", then comes back to SETSTRA. */
  function discard() {
    if (s?.editing) {
      if (!window.confirm("Stop editing? The saved workout stays as it was.")) return;
      clear();
      navigate("/gym?view=history");
      return;
    }
    if (!window.confirm("Discard this workout?")) return;
    gym.stopRest().catch(() => {});
    clear("discarded");
    navigate("/gym");
    shortcuts.run(g?.settings.shortcut_finish, "/gym", "discarded");
  }

  /** The workout's done with: it, its plan and its rest timer leave the phone. */
  function clear(how?: "finished" | "discarded") {
    if (s) savePlan(s.id, null);
    saveActive(null); setRest(null);
    if (s && how && !s.editing) endActive(s.id, how);  // 12.26: over on every screen, and on the Watch
  }

  async function finish() {
    if (!s) return;
    const { editing, ...rest } = s;
    const final: Session = { ...rest, ended_at: editing ? (s.ended_at ?? new Date().toISOString()) : new Date().toISOString(), entries: s.entries.map((e) => ({ ...e, sets: e.sets.filter((x) => x.done).map(({ hint: _hint, ...x }) => x) })).filter((e) => e.sets.length) };
    if (!final.entries.length) { setInfo("Tick at least one set first, or discard it."); return; }
    const undone = s.entries.reduce((n, e) => n + e.sets.filter((x) => !x.done).length, 0);
    if (undone && !window.confirm(`${undone} set${undone === 1 ? " isn't" : "s aren't"} ticked, and won't be saved. Finish anyway?`)) return;
    if (!editing) gym.stopRest().catch(() => {});
    try {
      const r = await gym.finish(final);
      clear("finished");
      setDone(r);
      if (!editing) shortcuts.run(g?.settings.shortcut_finish, "/gym", "finished");  // a correction has no Watch to stop
    } catch (e) {
      // SirisOS can't be reached (8.6): kept on the phone, sent (and so analysed by SirisAI) as soon as it's back.
      if (unreachable(e) && keep({ kind: "gym", session: final })) {
        clear("finished");
        setDone({ offline: true });
        if (!editing) shortcuts.run(g?.settings.shortcut_finish, "/gym", "finished");
      } else {
        setInfo(e instanceof Error ? e.message : "Couldn't save it.");
      }
    }
  }

  /** One exercise's card (11.7: the list and One at a time share it; `focus` is the full-page one). */
  const renderEntry = (entry: Session["entries"][number], ei: number, focus: boolean) => {
    const ex = byId.get(entry.exercise);
    const p = plan?.exercises.find((x) => x.exercise === entry.exercise);
    return (
      <Glass key={`${entry.exercise}-${ei}`} as="section" className={`widget gym-entry ${entry.group ? "gym-entry--grouped" : ""}${focus ? " gym-focus__card" : ""}`} style={{ minHeight: 0 }} aria-label={ex?.name ?? entry.exercise}
        {...(focus ? { onTouchStart: swipeStart, onTouchEnd: swipeEnd } : {})}>
        {focus && ex?.image && (
          <button type="button" className="gym-focus__hero" aria-label={`Picture of ${ex.name}`} onClick={() => setOpenEx(entry.exercise)}>
            <ExerciseImage id={entry.exercise} name={ex.name} />
          </button>
        )}
        {entry.group && <span className="gym-group">SUPERSET {entry.group}<button type="button" className="icon-link" aria-label={`Take ${ex?.name} out of the superset`} onClick={() => unlink(ei)}><X size={10} aria-hidden="true" /></button></span>}
        <header className="widget__head">
          <span className="gym-entry__name-row">
            {!focus && ex?.image && <button type="button" className="gym-entry__thumb" aria-label={`Picture of ${ex.name}`} onClick={() => setOpenEx(entry.exercise)}><ExerciseImage id={entry.exercise} name={ex.name} size="thumb" /></button>}
            <button type="button" className={`icon-link gym-entry__name${focus ? " gym-focus__name" : ""}`} onClick={() => setOpenEx(entry.exercise)}>{ex?.name ?? entry.exercise}</button>
          </span>
          <button type="button" className="widget__source icon-link gym-entry__more" aria-label={`More for ${ex?.name ?? entry.exercise}`} aria-expanded={menu === ei}
            onClick={() => setMenu(menu === ei ? null : ei)}><MoreHorizontal size={18} aria-hidden="true" /></button>
        </header>
        {menu === ei && (
          <div className="gym-entry__menu" role="group" aria-label={`${ex?.name ?? entry.exercise}: more`}>
            {ei > 0 && <button type="button" className="chip chip--button" aria-label={`Move ${ex?.name ?? entry.exercise} up`} onClick={() => move(ei, -1)}><ArrowUp size={12} aria-hidden="true" /> Up</button>}
            {ei < s.entries.length - 1 && <button type="button" className="chip chip--button" aria-label={`Move ${ex?.name ?? entry.exercise} down`} onClick={() => move(ei, 1)}><ArrowDown size={12} aria-hidden="true" /> Down</button>}
            <button type="button" className="chip chip--button" aria-label={`Swap ${ex?.name ?? entry.exercise}`} onClick={() => { setMenu(null); setSwapping(ei); }}><ArrowLeftRight size={12} aria-hidden="true" /> Swap</button>
            {ei < s.entries.length - 1 && !(entry.group && entry.group === s.entries[ei + 1].group) && (
              <button type="button" className="chip chip--button" onClick={() => { link(ei); setMenu(null); }}><Link2 size={12} aria-hidden="true" /> Superset with the next</button>
            )}
            <button type="button" className="chip chip--button" aria-pressed={removing === ei}
              onClick={() => { setRemoving(removing === ei ? null : ei); setMenu(null); }}><Trash2 size={12} aria-hidden="true" /> Remove sets</button>
            {entry.sets.some((x) => x.type === "warmup" && !x.done) && (
              <button type="button" className="chip chip--button" onClick={() => {
                setMenu(null);
                update({ ...s, entries: s.entries.map((e, i) => (i === ei ? { ...e, sets: e.sets.filter((x) => x.type !== "warmup" || x.done) } : e)) });
              }}><X size={12} aria-hidden="true" /> Remove warm-ups</button>
            )}
            <button type="button" className="chip chip--button" onClick={() => setNotes((n) => new Set(n).add(ei))}><StickyNote size={12} aria-hidden="true" /> Note</button>
            {(() => {
              // Filmed during the set it's for: the next one to tick (or the last, once they're all done).
              const work = entry.sets.filter((x) => x.type !== "warmup");
              const k = work.findIndex((x) => !x.done);
              const at = k >= 0 ? work[k] : work.at(-1);
              return <FilmButton exercise={entry.exercise} session={s.id} set={k >= 0 ? k + 1 : work.length || undefined} weight={at?.weight ?? null}
                reps={at?.reps ?? null} name={ex?.name ?? entry.exercise} />;
            })()}
            <button type="button" className="chip chip--button tone-critical" aria-label={`Remove ${ex?.name ?? entry.exercise}`}
              onClick={() => {
                setMenu(null);
                const removed = entry;
                undoable({ text: `Removed ${ex?.name ?? entry.exercise}`, run: () => undefined,
                  hide: () => update({ ...s, entries: s.entries.filter((_, i) => i !== ei) }),
                  restore: () => { const now = sRef.current; if (now) update({ ...now, entries: [...now.entries.slice(0, ei), removed, ...now.entries.slice(ei)] }); } });
              }}>
              <X size={12} aria-hidden="true" /> Remove</button>
          </div>
        )}
        {(ex?.assisted || ex?.per_side) && (
          <p className="muted" style={{ margin: 0, fontSize: 12 }}>
            {ex.assisted ? "Assisted: the weight is the help, so less is harder." : "One side at a time: log one side's weight and reps; the volume counts both."}
          </p>
        )}
        {p && (focus
          ? <p className="gym-focus__target"><strong>{p.sets} × {p.reps}</strong><span className="muted"> · {p.suggest.why}</span></p>
          : <p className="muted" style={{ margin: 0, fontSize: 12 }}>{p.sets} × {p.reps} · {p.suggest.why}</p>)}
        <LastTime last={lastFor(entry.exercise)} kind={ex?.kind ?? "weight"} />
        {p?.cues && <p className="gym-cues" style={{ margin: 0, fontSize: 12 }}>{p.cues}</p>}
        {p?.gym_swap && <p className="muted" style={{ margin: 0, fontSize: 12 }}>Instead of {byId.get(p.gym_swap.from)?.name ?? p.gym_swap.from}, as always at this gym.</p>}
        {p?.suggest.last_note && <p className="muted" style={{ margin: 0, fontSize: 12 }}>Last time's note: {p.suggest.last_note}</p>}
        {p?.niggle && <p className="tone-warning" style={{ margin: 0, fontSize: 12 }}>{p.niggle.why}{p.niggle.from ? ` (instead of ${byId.get(p.niggle.from)?.name ?? p.niggle.from})` : ""}</p>}
        {p?.rest_learned && <p className="muted" style={{ margin: 0, fontSize: 12 }}>Rest {p.rest_learned.seconds} s, not {p.rest_learned.planned}: {p.rest_learned.why}</p>}
        {p?.breaker && <p className="tone-good" style={{ margin: 0, fontSize: 12 }}>{p.breaker}</p>}
        {removing === ei && (
          <div className="row gym-removing" role="status">
            <span className="muted" style={{ fontSize: 13 }}>Tap a set's bin to remove it.</span>
            <button type="button" className="chip chip--button" onClick={() => setRemoving(null)}><Check size={12} aria-hidden="true" /> Done</button>
          </div>
        )}
        <SetTable ex={ex} sets={entry.sets} last={lastFor(entry.exercise).sets} unit={unit} settings={here} removing={removing === ei} extras={extras}
          guard={p?.recent_max ?? g?.recent_max?.[entry.exercise] ?? null} best={p?.best_e1rm ?? null} bodyweight={s.bodyweight ?? g?.settings.bodyweight_kg ?? null}
          onChange={(si, patch) => {
            const entries = s.entries.map((e, i) => (i === ei ? { ...e, sets: changeSet(e.sets, si, patch) } : e));
            update({ ...s, entries });
            if (patch.done) {
              const done = entries[ei].sets[si];
              const rec = newRepRecord(p?.rep_records, done.weight, done.reps);  // 12.15: a new best at this many reps
              if (rec && done.type !== "warmup") {
                setCheer(`Best ${rec.reps}-rep ${ex?.name ?? entry.exercise} ever: ${done.weight} ${unit}`);
                window.setTimeout(() => setCheer(null), 6000);
              }
              if (p?.ask_rir && allWorkingDone(entries[ei].sets) && !entries[ei].sets.some((x) => x.rir != null)) {
                setRirAsk({ ei, name: ex?.name ?? entry.exercise });
              }
              chime.prime();  // a tap, so the end of the rest can make a sound
              const t = restAfter(entries, ei);
              if (t) startRest(t, nextText(ei, si)); else { setRest(null); setOver(null); }
              // 11.7: one at a time, the next exercise (or the superset's other half) comes up by itself.
              if (view === "focus") { const n = nextUp(entries, ei); if (n !== ei) window.setTimeout(() => goTo(n), 600); }
            }
          }}
          onRemove={(si) => {
            const gone = entry.sets[si];
            undoable({ text: `Removed set ${si + 1} of ${ex?.name ?? entry.exercise}`, run: () => undefined,
              hide: () => update({ ...s, entries: s.entries.map((e, i) => (i === ei ? { ...e, sets: e.sets.filter((_, j) => j !== si) } : e)) }),
              restore: () => { const now = sRef.current; if (now) update({ ...now, entries: now.entries.map((e, i) => (i === ei ? { ...e, sets: [...e.sets.slice(0, si), gone, ...e.sets.slice(si)] } : e)) }); } });
          }} />
        <button type="button" className="chip chip--button" style={{ alignSelf: "flex-start" }}
          onClick={() => {
            // 11.9: a new set shows the last one's numbers faintly, like the rest.
            const prev = entry.sets.at(-1);
            const hint = { weight: prev?.weight ?? prev?.hint?.weight ?? null, reps: prev?.reps ?? prev?.hint?.reps ?? null };
            update({ ...s, entries: s.entries.map((e, i) => (i === ei ? { ...e, sets: [...e.sets, { weight: null, reps: null, hint, done: false, type: "normal" }] } : e)) });
          }}>
          <Plus size={12} aria-hidden="true" /> Set
        </button>
        {(entry.note || notes.has(ei)) && (
          <input className="field" style={{ fontSize: 13 }} placeholder="Note for this exercise (a niggle, the setup, the seat height)" aria-label={`Note for ${ex?.name ?? entry.exercise}`}
            value={entry.note ?? ""} onChange={(e) => update({ ...s, entries: s.entries.map((x, i) => (i === ei ? { ...x, note: e.target.value } : x)) })} />
        )}
      </Glass>
    );
  };

  return (
    <>
      <div className="gym-top">
        <div style={{ minWidth: 0 }}>
          {/* 8.7: "Anytime Fitness - November 2026: Lower" took four lines on a phone. The day's name, with the routine small. */}
          {(() => {
            const cut = s.routine_id ? s.title.lastIndexOf(": ") : -1;
            return cut > 0 ? <><h1 className="gym-top__title">{s.title.slice(cut + 2)}</h1><span className="muted gym-top__routine">{s.title.slice(0, cut)}</span></>
              : <h1 className="gym-top__title">{s.title}</h1>;
          })()}
          {s.editing ? <span className="muted">Editing a saved workout · {setsOf(doneSets)}</span> : <span className="muted"><Elapsed since={s.started_at} /> · {setsOf(doneSets)}</span>}
          {!s.editing && <LiveVitals className="live-vitals--top" />}
        </div>
        <div className="row" style={{ gap: 8 }}>
          <button type="button" className="button" aria-label="Log a set by voice" aria-pressed={listening} disabled={listening} onClick={voice}><Mic size={16} aria-hidden="true" />{listening ? " Listening…" : ""}</button>
          <button type="button" className="button button--primary" onClick={finish}>{s.editing ? "Save" : "Finish"}</button>
        </div>
      </div>
      <div className="gym-view" role="group" aria-label="Show">
        <button type="button" className={`gym-view__btn${view === "list" ? " gym-view__btn--on" : ""}`} aria-pressed={view === "list"} onClick={() => setView("list")}>
          <ListIcon size={14} aria-hidden="true" /> All exercises</button>
        <button type="button" className={`gym-view__btn${view === "focus" ? " gym-view__btn--on" : ""}`} aria-pressed={view === "focus"}
          onClick={() => { setView("focus"); goTo(firstUndone(s.entries)); }}>
          <GalleryHorizontal size={14} aria-hidden="true" /> One at a time</button>
        {!g?.settings.show_extras && (
          <button type="button" className={`gym-view__btn${more ? " gym-view__btn--on" : ""}`} aria-pressed={more} onClick={() => setMore(!more)}
            title="RPE and set types (warm-up, drop, AMRAP, rest-pause)">More</button>
        )}
      </div>
      {info && <p className="tone-warning" role="status">{info}</p>}
      {cheer && <p className="gym-cheer" role="status">🏆 {cheer}</p>}
      {rirAsk && (
        <div className="gym-rir" role="group" aria-label="Reps left">
          <span>{rirAsk.name}: how many more could you have done?</span>
          <div className="row" style={{ gap: 6 }}>
            {[0, 1, 2, 3, 4].map((n) => (
              <button key={n} type="button" className="chip chip--button" onClick={() => {
                const e = s.entries[rirAsk.ei];
                const last = lastWorkingIndex(e.sets);
                if (last >= 0) update({ ...s, entries: s.entries.map((x, i) => (i === rirAsk.ei ? { ...x, sets: changeSet(x.sets, last, { rir: n }) } : x)) });
                setRirAsk(null);
              }}>{n === 4 ? "4+" : n}</button>
            ))}
            <button type="button" className="chip chip--button button--quiet" onClick={() => setRirAsk(null)}>Skip</button>
          </div>
        </div>
      )}
      {plan?.mode_note && <p className="muted" role="status" style={{ margin: "4px 0 0", fontSize: 13 }}>{plan.mode_note}</p>}
      <div className="stack" style={{ marginTop: 12 }}>
        {view === "list" ? s.entries.map((entry, ei) => renderEntry(entry, ei, false)) : s.entries.length > 0 && (
          <FocusPager s={s} byId={byId} cur={Math.min(cur, s.entries.length - 1)} onGo={goTo}>
            {renderEntry(s.entries[Math.min(cur, s.entries.length - 1)], Math.min(cur, s.entries.length - 1), true)}
          </FocusPager>
        )}
        <button type="button" className="button" onClick={() => setPicking(true)}><Plus size={14} aria-hidden="true" /> Add an exercise</button>
        <textarea className="field" rows={2} placeholder="Notes (how it felt, the gym, anything)" aria-label="Workout notes" value={s.note ?? ""} onChange={(e) => update({ ...s, note: e.target.value })} />
        <div className="row" style={{ gap: 12, justifyContent: "space-between" }}>
          <button type="button" className="icon-link" onClick={discard}>
            {s.editing ? <><X size={14} aria-hidden="true" /> Stop editing</> : <><Trash2 size={14} aria-hidden="true" /> Discard</>}
          </button>
          {/* Finish down here too (8.6): after the last set, that's where you are. */}
          <button type="button" className="button button--primary" aria-label={s.editing ? "Save the workout" : "Finish the workout"} onClick={finish}>{s.editing ? "Save" : "Finish"}</button>
        </div>
      </div>
      {over && !rest && (
        <div className="gym-rest gym-rest--over" role="alert">
          <BellRing size={16} aria-hidden="true" />
          <span className="gym-rest__next">Rest's over · {over}</span>
          <button type="button" className="chip chip--button" onClick={() => setOver(null)}>OK</button>
        </div>
      )}
      {rest && (
        <div className="gym-rest" role="timer" aria-label="Rest">
          <Timer size={16} aria-hidden="true" />
          <RestLeft rest={rest} />
          <button type="button" className="chip chip--button" onClick={() => { const left = Math.ceil((rest.until - Date.now()) / 1000) + 15; setRest({ ...rest, until: rest.until + 15_000, total: rest.total + 15 }); gym.rest(left, rest.next).catch(() => {}); }}>+15</button>
          <button type="button" className="chip chip--button" onClick={stopRest}>Skip</button>
        </div>
      )}
      {picking && g && (
        <ExercisePicker exercises={g.exercises} onClose={() => setPicking(false)}
          onPick={(ex) => { update({ ...s, entries: [...s.entries, { exercise: ex.id, sets: [{ weight: null, reps: null, done: false, type: "normal" }] }] }); setPicking(false); }} />
      )}
      {swapping != null && s.entries[swapping] && (
        <SwapSheet exercise={s.entries[swapping].exercise} gymId={s.gym ?? null} gymName={g?.settings.gyms.find((x) => x.id === s.gym)?.name} onClose={() => setSwapping(null)}
          onPick={(id, weight) => {
            update({ ...s, entries: s.entries.map((e, i) => (i === swapping ? { ...e, exercise: id, sets: e.sets.map((x) => (x.done ? x : { ...x, weight: x.type === "warmup" ? null : weight, reps: null })) } : e)) });
            setSwapping(null);
          }} />
      )}
      {openEx && <ExerciseSheet id={openEx} unit={unit} onClose={() => setOpenEx(null)} />}
    </>
  );
}

/** The workout's clock (11.8.0): only this ticks each second, not the whole screen. */
function Elapsed({ since }: { since: string }) {
  const [, tick] = useState(0);
  useEffect(() => { const t = window.setInterval(() => tick((n) => n + 1), 1000); return () => window.clearInterval(t); }, []);
  const elapsed = Math.max(0, Math.floor((Date.now() - new Date(since).getTime()) / 1000));
  return <>{Math.floor(elapsed / 3600) ? `${Math.floor(elapsed / 3600)}:` : ""}{String(Math.floor(elapsed / 60) % 60).padStart(2, "0")}:{String(elapsed % 60).padStart(2, "0")}</>;
}

/** The rest timer's time left and bar (11.8.0: they tick on their own). */
function RestLeft({ rest }: { rest: Rest }) {
  const [, tick] = useState(0);
  useEffect(() => { const t = window.setInterval(() => tick((n) => n + 1), 1000); return () => window.clearInterval(t); }, []);
  const left = Math.max(0, Math.ceil((rest.until - Date.now()) / 1000));
  return (
    <>
      <span className="gym-rest__time">{left >= 60 ? `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}` : `${left} s`}</span>
      <span className="gym-rest__bar"><span style={{ width: `${Math.max(0, (rest.until - Date.now()) / (rest.total * 1000)) * 100}%` }} /></span>
    </>
  );
}

type View = "list" | "focus";
const VIEW_KEY = "sirisos.gym.view";

function readView(): View {
  try { return localStorage.getItem(VIEW_KEY) === "focus" ? "focus" : "list"; } catch { return "list"; }
}

const allDone = (e: Session["entries"][number]) => e.sets.length > 0 && e.sets.every((x) => x.done);

/** The first exercise with a set still to do (or the first, when they're all done). */
/** 12.15: the highest rep count (1, 3, 5, 8, 10, 12) this set beats your best at, or null. */
export function newRepRecord(records: Record<string, number> | undefined, weight?: number | null, reps?: number | null): { reps: number } | null {
  if (!records || !weight || !reps) return null;
  for (const n of [12, 10, 8, 5, 3, 1]) {
    if (reps >= n && weight > (records[String(n)] ?? 0) && records[String(n)] != null) return { reps: n };
  }
  return null;
}

export function allWorkingDone(sets: SetLog[]): boolean {
  const working = sets.filter((x) => x.type !== "warmup");
  return working.length > 0 && working.every((x) => x.done);
}

function lastWorkingIndex(sets: SetLog[]): number {
  for (let i = sets.length - 1; i >= 0; i--) if (sets[i].type !== "warmup" && sets[i].done) return i;
  return -1;
}

/** How many sets of an exercise are ticked. */
export function doneIn(entry: Session["entries"][number] | undefined): number {
  return entry ? entry.sets.filter((x) => x.done).length : 0;
}

export function firstUndone(entries: Session["entries"]): number {
  const i = entries.findIndex((e) => !allDone(e));
  return i < 0 ? 0 : i;
}

/** Whether an exercise's last ticked set was a warm-up. */
export function warmedUpLast(entry: Session["entries"][number]): boolean {
  return entry.sets.filter((x) => x.done).at(-1)?.type === "warmup";
}

/** The exercise of a superset to go to after a set of `ei`: its warm-ups first, one exercise at a time, then back and
 * forth from the top (NEXT_VERSION: warm-ups went back and forth with the other's working sets). As in SETSTRA 0.111.2. */
export function supersetNext(entries: Session["entries"], ei: number, members: number[]): number | null {
  const at = members.indexOf(ei);
  const toDo = (i: number) => entries[i].sets.find((x) => !x.done);
  const warmed = warmedUpLast(entries[ei]);
  const started = members.some((i) => entries[i].sets.some((x) => x.done && x.type !== "warmup"));
  const warm = members.map((_, k) => members[(at + k) % members.length]).find((i) => (!started || (i === ei && warmed)) && toDo(i)?.type === "warmup");
  if (warm != null) return warm;
  if (warmed) return started && toDo(ei) ? ei : members.find((i) => toDo(i)) ?? null;
  return members.map((_, k) => members[(at + k + 1) % members.length]).find((i) => toDo(i)) ?? null;
}

/** Where One at a time goes after a set's ticked (11.7). In a superset it's the group's next exercise with a set to do
 * (you go back and forth), after its warm-ups; once an exercise (or its whole superset) is done, the next one that isn't, wrapping round to
 * any skipped earlier. Otherwise it stays put. */
export function nextUp(entries: Session["entries"], ei: number): number {
  const grp = entries[ei]?.group;
  if (grp) {
    const members = entries.map((e, i) => (e.group === grp ? i : -1)).filter((i) => i >= 0);
    const i = supersetNext(entries, ei, members);
    if (i != null) return i;
  } else if (!allDone(entries[ei])) {
    return ei;
  }
  for (let k = 1; k < entries.length; k++) {
    const i = (ei + k) % entries.length;
    if (!allDone(entries[i]) && !(grp && entries[i].group === grp)) return i;
  }
  return ei;
}

/** One at a time (11.7): a strip of the workout's exercises to jump between, the current one as a full page, and
 * Previous / Next under it. Swiping the card turns the page too. */
function FocusPager({ s, byId, cur, onGo, children }: {
  s: Session; byId: Map<string, Exercise>; cur: number; onGo: (i: number) => void; children: React.ReactNode;
}) {
  const strip = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = strip.current?.querySelector<HTMLElement>("[aria-current='step']");
    el?.scrollIntoView?.({ inline: "center", block: "nearest", behavior: "smooth" });
  }, [cur]);
  const n = s.entries.length;
  const name = (i: number) => byId.get(s.entries[i]?.exercise)?.name ?? s.entries[i]?.exercise ?? "";
  const doneCount = s.entries.filter(allDone).length;
  return (
    <div className="gym-focus">
      <div className="gym-focus__strip" ref={strip} role="tablist" aria-label="Exercises">
        {s.entries.map((e, i) => {
          const done = allDone(e);
          const ticked = e.sets.filter((x) => x.done).length;
          return (
            <button key={`${e.exercise}-${i}`} type="button" role="tab" aria-selected={i === cur} aria-current={i === cur ? "step" : undefined}
              className={`gym-focus__step${i === cur ? " gym-focus__step--on" : ""}${done ? " gym-focus__step--done" : ""}`}
              aria-label={`${i + 1}. ${name(i)}${done ? ", done" : ""}`} onClick={() => onGo(i)}>
              <span className="gym-focus__num">{done ? <Check size={12} aria-hidden="true" /> : i + 1}</span>
              <span className="gym-focus__label">{name(i)}</span>
              <span className="gym-focus__bar" aria-hidden="true"><span style={{ width: `${e.sets.length ? (ticked / e.sets.length) * 100 : 0}%` }} /></span>
            </button>
          );
        })}
      </div>
      <p className="muted gym-focus__count">Exercise {cur + 1} of {n} · {doneCount} done</p>
      {children}
      <div className="gym-focus__nav">
        <button type="button" className="button gym-focus__navbtn" disabled={cur <= 0} onClick={() => onGo(cur - 1)}
          aria-label={cur > 0 ? `Previous: ${name(cur - 1)}` : "Previous"}>
          <ChevronLeft size={18} aria-hidden="true" /><span className="gym-focus__navtext">{cur > 0 ? name(cur - 1) : "Previous"}</span>
        </button>
        <button type="button" className="button button--primary gym-focus__navbtn" disabled={cur >= n - 1} onClick={() => onGo(cur + 1)}
          aria-label={cur < n - 1 ? `Next: ${name(cur + 1)}` : "Next"}>
          <span className="gym-focus__navtext">{cur < n - 1 ? name(cur + 1) : "Last one"}</span><ChevronRight size={18} aria-hidden="true" />
        </button>
      </div>
    </div>
  );
}

/** A set's types, in the order a tap on its number goes through them (8.8 added AMRAP and rest-pause). */
const NEXT_TYPE: Record<string, SetLog["type"]> = { normal: "warmup", warmup: "drop", drop: "amrap", amrap: "restpause", restpause: "normal", failure: "normal" };
const TYPE_NAME: Record<string, string> = { normal: "Normal", warmup: "Warm-up", drop: "Drop set", amrap: "As many reps as possible", restpause: "Rest-pause", failure: "To failure" };

/** Put a set said aloud (or to Siri) into the workout: into the exercise it names, else the one you're on; the next set
 * not ticked, else a new one. */
export function applySaid(s: Session, said: { weight?: number | null; reps?: number; rpe?: number; name?: string }, byId: Map<string, Exercise>):
  { session: Session; ei: number; si: number; text: string } | { error: string } {
  if (!said.reps) return { error: "Didn't catch the reps." };
  const words = (said.name ?? "").toLowerCase().split(" ").filter((w) => w.length > 2);
  const named = words.length ? s.entries.findIndex((e) => words.some((w) => (byId.get(e.exercise)?.name ?? e.exercise).toLowerCase().includes(w))) : -1;
  const ei = named >= 0 ? named : s.entries.findIndex((e) => e.sets.some((x) => !x.done));
  if (ei < 0) return { error: "Every set's done: add one first." };
  const entry = s.entries[ei];
  let si = entry.sets.findIndex((x) => !x.done && x.type !== "warmup");
  if (si < 0) si = entry.sets.findIndex((x) => !x.done);
  const patch = { reps: said.reps, done: true, at: new Date().toISOString(), ...(said.weight != null ? { weight: said.weight } : {}), ...(said.rpe ? { rpe: said.rpe } : {}) };
  const sets = si >= 0 ? entry.sets.map((x, j) => (j === si ? { ...x, ...patch } : x)) : [...entry.sets, { type: "normal" as const, weight: said.weight ?? entry.sets.at(-1)?.weight ?? null, ...patch }];
  const name = byId.get(entry.exercise)?.name ?? entry.exercise;
  return { session: { ...s, entries: s.entries.map((e, i) => (i === ei ? { ...e, sets } : e)) }, ei, si: si < 0 ? entry.sets.length : si,
    text: `Logged ${name}: ${said.weight != null ? `${said.weight} × ` : ""}${said.reps}${said.rpe ? ` at RPE ${said.rpe}` : ""}.` };
}

/** Sets for one exercise. On the phone (8.7): swipe a set right to tick it, left to delete it; under a barbell weight,
 * the plates for each side; beside what you typed, how it compares with last time; and a check on a weight far above
 * anything you've lifted lately before it's ticked. */
/** What you did last time, set by set, before you fill this one in (9.0), as in JEFIT. */
function LastTime({ last, kind }: { last: { date?: string; sets: SetLog[] }; kind: string }) {
  if (!last.sets.length) return null;
  const one = (x: SetLog) => (kind === "time" ? `${x.seconds ?? "–"} s` : kind === "cardio" ? `${x.seconds != null ? Math.round(x.seconds / 60) : "–"} min${x.km ? ` ${x.km} km` : ""}`
    : x.weight ? `${x.weight}×${x.reps ?? "–"}` : `${x.reps ?? "–"} reps`);
  return (
    <p className="gym-last" style={{ margin: 0, fontSize: 12 }} aria-label="Last time">
      <span className="muted">Last time{last.date ? ` (${fmtDay(last.date)})` : ""}:</span> {last.sets.map(one).join(", ")}
    </p>
  );
}

function SetTable({ ex, sets, last, unit, settings, guard, best, bodyweight, onChange, onRemove, removing = false, extras = true }: {
  ex?: Exercise; sets: SetLog[]; last: SetLog[]; unit: string; settings?: { bar: number; plates: number[] };
  guard?: number | null; best?: number | null; bodyweight?: number | null; removing?: boolean; extras?: boolean;
  onChange: (i: number, patch: Partial<SetLog>) => void; onRemove: (i: number) => void;
}) {
  const kind = ex?.kind ?? "weight";
  const barbell = kind === "weight" && ["barbell", "smith", "ez bar", "trap bar"].includes(ex?.equipment ?? "");
  const [swiped, setSwiped] = useState<number | null>(null);  // a set swiped left: Delete shows
  const touch = useRef<{ i: number; x: number; y: number } | null>(null);

  /** Tick (or untick) a set: an empty box takes the faint number it shows (last time's), then the set above's; a weight far above your
   * heaviest lately asks first (8.7: a 210 kg squat that was 21 went into the records). */
  function tick(i: number, prev: SetLog | undefined) {
    const x = sets[i];
    const fill: Partial<SetLog> = { done: !x.done, at: !x.done ? new Date().toISOString() : null };
    const above = sets.slice(0, i).reverse().find((y) => y.type === x.type && y.weight != null);
    // 11.18: an empty box takes the faint number it shows (the suggestion, else last session's), then the set above's.
    const weight = x.hint?.weight ?? prev?.weight ?? above?.weight;
    if (!x.done && x.weight == null && weight != null) fill.weight = weight;
    const reps = x.hint?.reps ?? prev?.reps;
    if (!x.done && x.reps == null && reps) fill.reps = reps;
    const w = fill.weight ?? x.weight;
    if (!x.done && x.type !== "warmup" && w && guard && guard >= 10 && w > guard * 1.5
      && !window.confirm(`${w} ${unit}? That's well over your heaviest lately (${guard} ${unit}). Tick it anyway?`)) return;
    onChange(i, fill);
  }

  let n = 0, working = 0;
  return (
    <div className="gym-sets" role="group" aria-label="Sets">
      <div className="gym-sets__row gym-sets__head" aria-hidden="true">
        <span>Set</span><span>Last</span>
        {kind === "weight" || kind === "bodyweight" ? <><span>{ex?.assisted ? `Help ${unit}` : kind === "bodyweight" ? `+${unit}` : unit}</span><span>Reps</span></> : kind === "time" ? <><span /><span>Secs</span></> : <><span>Min</span><span>km</span></>}
        <span />
      </div>
      {sets.map((x, i) => {
        const label = x.type === "warmup" ? "W" : x.type === "drop" ? "D" : x.type === "amrap" ? `${++n}A` : x.type === "restpause" ? `${++n}R` : String(++n);
        const prev = x.type === "warmup" ? undefined : last[working++];
        const est = setE1rm(ex, x.weight, x.reps, bodyweight);
        // Under the set: plates, against last time, a new best (8.7).
        const bits: string[] = [];
        const load = x.weight ?? x.hint?.weight ?? null;  // the plates for the faint number too, before it's typed or ticked
        if (barbell && load && settings && load > settings.bar) {
          const p = plates(load, settings.bar, settings.plates);
          if (p.perSide.length) bits.push(`${p.perSide.join(" + ")} a side${p.left ? ` (${p.left} short)` : ""}`);
        }
        if (prev && x.type !== "warmup") {
          if (x.weight != null && prev.weight != null && x.weight !== prev.weight) bits.push(`${x.weight > prev.weight ? "+" : "−"}${Math.abs(Math.round((x.weight - prev.weight) * 100) / 100)} ${unit}${ex?.assisted ? " of help" : ""} on last time`);
          else if (x.reps != null && prev.reps != null && x.reps !== prev.reps && (x.weight ?? null) === (prev.weight ?? null)) bits.push(`${x.reps > prev.reps ? "+" : "−"}${Math.abs(x.reps - prev.reps)} rep${Math.abs(x.reps - prev.reps) === 1 ? "" : "s"} on last time`);
        }
        const record = x.done && x.type !== "warmup" && est != null && best != null && est > best;
        return (
          <div key={i} className={`gym-sets__set ${swiped === i ? "gym-sets__set--swiped" : ""}`}
            onTouchStart={(e) => { touch.current = { i, x: e.touches[0].clientX, y: e.touches[0].clientY }; }}
            onTouchEnd={(e) => {
              const t0 = touch.current;
              touch.current = null;
              if (!t0 || t0.i !== i) return;
              const dx = e.changedTouches[0].clientX - t0.x, dy = e.changedTouches[0].clientY - t0.y;
              if (Math.abs(dx) < 60 || Math.abs(dy) > 40) return;
              if (dx < 0) setSwiped(i);
              else { setSwiped(null); if (!x.done) tick(i, prev); }
            }}>
            <div className={`gym-sets__row ${x.done ? "gym-sets__row--done" : ""}`} role="group" aria-label={`Set ${label}`}>
              {extras ? (
                <button type="button" className="gym-sets__type" title={`${TYPE_NAME[x.type] ?? "Normal"}: tap for warm-up, drop, as many reps as possible (A) or rest-pause (R)`} aria-label={`Set ${label}, ${TYPE_NAME[x.type] ?? "normal"}: change type`}
                  onClick={() => onChange(i, { type: NEXT_TYPE[x.type] ?? "normal" })}>{label}</button>
              ) : <span className="gym-sets__type gym-sets__type--plain">{label}</span>}
              <span className="muted gym-sets__prev">{prev ? (prev.weight ? `${prev.weight}×${prev.reps ?? "–"}` : prev.seconds ? `${prev.seconds}s` : `${prev.reps ?? "–"}`) : "–"}</span>
              {kind === "weight" || kind === "bodyweight" ? (
                <>
                  <DecimalInput className="field gym-sets__in" aria-label={`Set ${label} weight`} value={x.weight} placeholder={x.hint?.weight != null ? String(x.hint.weight) : prev?.weight ? String(prev.weight) : kind === "bodyweight" ? "0" : ""}
                    onFocus={(e) => e.currentTarget.select()}
                    onValue={(v) => onChange(i, { weight: v })} />
                  <input className="field gym-sets__in" inputMode="numeric" aria-label={`Set ${label} reps`} value={x.reps ?? ""} placeholder={x.hint?.reps != null ? String(x.hint.reps) : prev?.reps ? String(prev.reps) : ""}
                    onFocus={(e) => e.currentTarget.select()}
                    onChange={(e) => onChange(i, { reps: e.target.value === "" ? null : Number(e.target.value) })} />
                </>
              ) : kind === "time" ? (
                <><span /><input className="field gym-sets__in" inputMode="numeric" aria-label={`Set ${label} seconds`} value={x.seconds ?? ""} placeholder={prev?.seconds ? String(prev.seconds) : ""} onChange={(e) => onChange(i, { seconds: e.target.value === "" ? null : Number(e.target.value) })} /></>
              ) : (
                <>
                  <DecimalInput className="field gym-sets__in" aria-label={`Set ${label} minutes`} value={x.seconds != null ? x.seconds / 60 : null} onValue={(v) => onChange(i, { seconds: v == null ? null : Math.round(v * 60) })} />
                  <DecimalInput className="field gym-sets__in" aria-label={`Set ${label} km`} value={x.km} onValue={(v) => onChange(i, { km: v })} />
                </>
              )}
              {removing ? (
                <button type="button" className="gym-sets__done gym-sets__remove" aria-label={`Remove set ${label}`}
                  onClick={() => onRemove(i)}><Trash2 size={15} aria-hidden="true" /></button>
              ) : (
                <button type="button" className={`gym-sets__done ${x.done ? "gym-sets__done--on" : ""}`} aria-pressed={x.done} aria-label={`Set ${label} done`}
                  onClick={() => tick(i, prev)}><Check size={16} aria-hidden="true" /></button>
              )}
            </div>
            {(bits.length > 0 || record || (extras && x.done && x.type !== "warmup") || swiped === i) && (
              <div className="gym-sets__sub">
                {record && <span className="gym-sets__record"><Trophy size={11} aria-hidden="true" /> New best: est. 1RM {kg(est, unit)}</span>}
                {bits.length > 0 && <span className="muted">{bits.join(" · ")}</span>}
                {extras && x.done && x.type !== "warmup" && (
                  <button type="button" className="chip chip--button gym-rpe" aria-label={`Set ${label} effort (RPE)`} title="How hard: RPE 6 (easy) to 10 (nothing left)"
                    onClick={() => onChange(i, { rpe: x.rpe == null ? 7 : x.rpe >= 10 ? null : x.rpe + 1 })}>{x.rpe != null ? `RPE ${x.rpe}` : "RPE"}</button>
                )}
                {swiped === i && (
                  <span className="row" style={{ gap: 6, marginLeft: "auto" }}>
                    <button type="button" className="chip chip--button" onClick={() => setSwiped(null)}>Keep</button>
                    <button type="button" className="button button--small gym-sets__delete" aria-label={`Delete set ${label}`} onClick={() => { setSwiped(null); onRemove(i); }}><Trash2 size={12} aria-hidden="true" /> Delete</button>
                  </span>
                )}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}

function Finished({ done, unit, extras = false }: { done: Done; unit: string; extras?: boolean }) {
  const s = done.summary;
  const c = done.compare;
  return (
    <Glass className="widget" style={{ marginTop: 16, minHeight: 0 }} aria-label="Workout done">
      <header className="widget__head"><Trophy aria-hidden="true" /><span>Done</span></header>
      {done.offline ? (
        <p style={{ margin: 0 }}>SirisOS can't be reached, so it's saved on this phone. It goes as soon as SirisOS is back (keep the app open, or open it again later), and SirisAI analyses it then.</p>
      ) : s && (
        <>
          <h2 className="sheet__title" style={{ margin: 0 }}>{s.title}</h2>
          {done.ai_pending && <p className="muted" style={{ margin: 0, fontSize: 13 }}>Saved. SirisAI isn't answering, so it gets this, and analyses it against the Watch, when it's back.</p>}
          <div className="metrics">
            <div><div className="metric__value">{s.minutes ?? "–"}</div><div className="metric__label">Minutes</div></div>
            <div><div className="metric__value">{s.sets}</div><div className="metric__label">Sets</div></div>
            <div><div className="metric__value">{Math.round(s.volume).toLocaleString()}</div><div className="metric__label">Volume ({unit})</div></div>
          </div>
          {c && (
            <p className="muted" style={{ margin: 0, fontSize: 14 }} aria-label="Against last time">
              Against {fmtDay(c.date)}: {c.sets === 0 ? "the same sets" : `${c.sets > 0 ? "+" : "−"}${Math.abs(c.sets)} set${Math.abs(c.sets) === 1 ? "" : "s"}`}, {c.volume === 0 ? "the same volume" : `${c.volume > 0 ? "+" : "−"}${Math.abs(Math.round(c.volume)).toLocaleString()} ${unit} volume`}{c.minutes != null && c.minutes !== 0 ? `, ${Math.abs(c.minutes)} min ${c.minutes > 0 ? "longer" : "quicker"}` : ""}.
            </p>
          )}
          <DoneNote session={s.id} initial={done.note_actions ?? []} />
          {extras && <FeelPicker session={s.id} />}
          <ShareWorkout id={s.id} unit={unit} />
          {(done.records ?? []).length > 0 && (
            <List className="items" aria-label="Records">
              {done.records!.map((r) => <li key={r.text} className="item"><Trophy size={16} className="tone-warning" aria-hidden="true" /><span className="item__text"><span className="item__title">{r.text}</span></span></li>)}
            </List>
          )}
        </>
      )}
      <Link to="/gym" className="button button--primary" style={{ alignSelf: "flex-start" }}>Back to the gym</Link>
    </Glass>
  );
}


/** Swap an exercise mid-workout (6.93): the same movement first, then the same muscle, with last time and what to lift. */
function SwapSheet({ exercise, gymId, gymName, onPick, onClose }: { exercise: string; gymId: string | null; gymName?: string; onPick: (id: string, weight: number | null) => void; onClose: () => void }) {
  const res = useResource(`gym:swap:${exercise}:${gymId ?? ""}`, () => gym.swap(exercise, gymId), {});
  // 8.8: a gym without the kit for it: swap it there every time.
  const [always, setAlways] = useState(false);
  const pick = (id: string, weight: number | null) => { if (always && gymId) gym.gymSwap(gymId, exercise, id).catch(() => {}); onPick(id, weight); };
  return (
    <Sheet label="Swap the exercise" onClose={onClose}>
      <div className="stack" style={{ gap: 8 }}>
        <h2 className="sheet__title">Swap for</h2>
        {gymId && <label className="row" style={{ gap: 8, fontSize: 14 }}><input type="checkbox" checked={always} onChange={(e) => setAlways(e.target.checked)} /> Every time at {gymName ?? "this gym"}</label>}
        {!res.data && <div className="skeleton" style={{ height: 120 }} />}
        <List className="items">
          {(res.data?.options ?? []).map((o) => (
            <li key={o.id} className="item">
              <button type="button" className="item__text house__pick" onClick={() => pick(o.id, o.weight)}>
                <span className="item__title">{o.name}</span>
                <span className="item__subtitle">{o.same_pattern ? "same movement" : "same muscle"} · {o.equipment}{o.last.length ? ` · last ${o.last.map((x) => `${x.weight ?? "bw"}×${x.reps ?? "–"}`).join(", ")}` : ""}{o.weight ? ` · try ${o.weight} kg` : ""}</span>
              </button>
            </li>
          ))}
        </List>
      </div>
    </Sheet>
  );
}
