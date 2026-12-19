import { useEffect, useState, type FormEvent } from "react";
import { keep, unreachable } from "../api/outbox";
import { AlarmClock, BrainCircuit, Briefcase, Check, Circle, House, ListChecks, ListTodo, Plus, Repeat2, Sparkles, Trash2 } from "lucide-react";
import { useResource } from "../api/resource";
import { dueLabel, GROUP_LABEL, homeLists, tasks, type HomeLists, type TaskGroup, type TaskItem, type TaskList } from "../api/tasks";
import { Glass } from "../components/Glass";
import { useShowMore } from "../components/ShowMore";
import { RepeatsCard, SlippingCard, WhatChanged } from "./SmartCards";

const ORDER: TaskGroup[] = ["overdue", "today", "week", "later", "someday"];
const SOURCE_ICON = { sirisos: ListTodo, siris: BrainCircuit, reminder: Sparkles } as const;
const SOURCE_LABEL = { sirisos: "Task", siris: "Siris", reminder: "SirisAI reminder" } as const;

export function useTasks(all = false) {
  return useResource<TaskList>(all ? "tasks:list:all" : "tasks:list", () => tasks.list(all), { staleMs: 30_000, persist: true });
}

/** One task: tick it, push it to later, or (for SirisOS's own) delete it. */
export function TaskRow({ task, onChanged, compact }: { task: TaskItem; onChanged: (message: string) => void; compact?: boolean }) {
  const [busy, setBusy] = useState(false);
  const [snoozing, setSnoozing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const Icon = SOURCE_ICON[task.source];

  async function run(fn: () => Promise<string>) {
    setBusy(true);
    setError(null);
    try {
      onChanged(await fn());
    } catch (err) {
      setError(err instanceof Error ? err.message : "That didn't work.");
    } finally {
      setBusy(false);
      setSnoozing(false);
    }
  }

  const sub = [dueLabel(task), task.source === "siris" ? task.detail : task.source === "reminder" ? "SirisAI reminder" : task.detail].filter(Boolean).join(" · ");
  return (
    <li className={`item task${task.group === "overdue" ? " task--late" : ""}${compact ? "" : " task--full"}`}>
      <button type="button" className="task__tick" disabled={busy} aria-label={`Done: ${task.title}`}
        onClick={() => run(async () => {
          let r: Awaited<ReturnType<typeof tasks.done>>;
          try { r = await tasks.done(task); } catch (e) {
            // No signal (8.9): ticked on the phone, and sent when SirisOS is back.
            if (unreachable(e) && task.source !== "reminder" && keep({ kind: "task_done", task })) return `Done: ${task.title} (saved on this phone; it goes when SirisOS is back)`;
            throw e;
          }
          return r.action === "repeated" ? `“${task.title}” is next due ${dueLabel({ due: r.next_due ?? null, time: null, group: "later" })}` : `Done: ${task.title}`;
        })}>
        {busy ? <Check size={18} aria-hidden="true" /> : <Circle size={18} aria-hidden="true" />}
      </button>
      <span className="item__text">
        <div className="item__title">{task.title}</div>
        {(sub || !compact) && (
          <div className="item__subtitle task__sub">
            <Icon size={12} aria-label={SOURCE_LABEL[task.source]} />
            {task.repeat !== "none" && <Repeat2 size={12} aria-label={`Repeats ${task.repeat === "every" ? `every ${task.every_days} days` : task.repeat}`} />}
            <span>{sub || SOURCE_LABEL[task.source]}</span>
          </div>
        )}
        {error && <div className="tone-critical" style={{ fontSize: 13 }}>{error}</div>}
      </span>
      {snoozing ? (
        <span className="task__snooze" role="group" aria-label={`Snooze ${task.title}`}>
          {([["tomorrow", "Tomorrow"], ["weekend", "Weekend"], ["next-week", "Next week"]] as const).map(([until, label]) => (
            <button key={until} type="button" className="chip chip--button" disabled={busy}
              onClick={() => run(async () => { await tasks.snooze(task.id, until); return `Snoozed “${task.title}” to ${label.toLowerCase()}`; })}>
              {label}
            </button>
          ))}
        </span>
      ) : (
        <span className="suggest__actions">
          <button type="button" className="icon-link" disabled={busy} onClick={() => setSnoozing(true)} aria-label={`Snooze ${task.title}`} title="Later">
            <AlarmClock size={15} aria-hidden="true" />
          </button>
          {task.source === "sirisos" && !compact && (
            <input type="date" className="task__date" disabled={busy} value={task.due ?? ""} aria-label={`Due date for ${task.title}`} title="Change the date, or clear it for no date"
              onChange={(e) => { const next = e.target.value || null; run(async () => { await tasks.update(task.id, { due: next }); return next ? `“${task.title}” is due ${dueLabel({ due: next, time: null, group: "later" })}` : `“${task.title}” has no date now`; }); }} />
          )}
          {task.source === "sirisos" && !compact && task.area && (
            <button type="button" className={`chip chip--button task__area${task.area_set ? "" : " task__area--guess"}`} disabled={busy}
              aria-label={`${task.title}: ${task.area}${task.area_set ? "" : " (a guess)"}. Make it ${task.area === "work" ? "personal" : "work"}`}
              title={task.area_set ? "Tap to change" : "Guessed from its words: tap to change"}
              onClick={() => run(async () => {
                const next = task.area === "work" ? "personal" : "work";
                await tasks.update(task.id, { area: next });
                return `“${task.title}” is ${next} now`;
              })}>
              {task.area === "work" ? <Briefcase size={12} aria-hidden="true" /> : <House size={12} aria-hidden="true" />} {task.area === "work" ? "Work" : "Personal"}
            </button>
          )}
          {task.source === "sirisos" && !compact && (
            <WhatChanged icon refKey={task.id.startsWith("sirisos:") ? task.id : `sirisos:${task.id}`} label={task.title} onUndone={() => onChanged(`Undone on “${task.title}”`)} />
          )}
          {task.source === "sirisos" && !compact && (
            <button type="button" className="icon-link" disabled={busy} aria-label={`Delete ${task.title}`} title="Delete"
              onClick={() => run(async () => { await tasks.remove(task.id); return `Deleted “${task.title}”`; })}>
              <Trash2 size={15} aria-hidden="true" />
            </button>
          )}
        </span>
      )}
    </li>
  );
}

function Group({ group, items, onChanged }: { group: TaskGroup; items: TaskItem[]; onChanged: (m: string) => void }) {
  const { shown, toggle } = useShowMore(items, group === "someday" || group === "later" ? 5 : 12);
  return (
    <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label={GROUP_LABEL[group]}>
      <header className="widget__head">
        <span className={group === "overdue" ? "tone-critical" : undefined}>{GROUP_LABEL[group]}</span>
        <span className="widget__source">{items.length}</span>
      </header>
      <ul className="items">{shown.map((t) => <TaskRow key={t.id} task={t} onChanged={onChanged} />)}</ul>
      {toggle}
    </Glass>
  );
}

/** The few things to get done (2.9; only SirisOS's own since 4.4, not Siris notes or reminders). */
/** Today on this device, as YYYY-MM-DD. */
function localToday(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

export function TasksScreen() {
  // 9.51: at the weekend, work tasks stay out of the way unless you ask for them.
  const [showWork, setShowWork] = useState(false);
  const res = useTasks(showWork);
  const data = res.data ?? null;
  const [text, setText] = useState("");
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  // 8.21: a new task is for today. Change the date, or clear it for no date; words like "Friday" still count while it's untouched.
  const [due, setDue] = useState(localToday);
  const [dueSet, setDueSet] = useState(false);

  useEffect(() => {
    document.title = "Tasks · SirisOS";
  }, []);
  // 12.12: a notification about slipping or repeating tasks opens Tasks at that card.
  const view = new URLSearchParams(window.location.search).get("view");
  useEffect(() => {
    if (view) window.setTimeout(() => document.getElementById(view)?.scrollIntoView({ block: "start", behavior: "smooth" }), 300);
  }, [view]);

  const changed = (message: string) => {
    setNote(message);
    res.reload(true).catch(() => undefined);
  };

  async function add(e: FormEvent) {
    e.preventDefault();
    if (!text.trim()) return;
    setAdding(true);
    setError(null);
    try {
      let made: Awaited<ReturnType<typeof tasks.add>>;
      try { made = await tasks.add(dueSet ? { text: text.trim(), due: due || null } : { text: text.trim() }); } catch (err) {
        if (unreachable(err) && keep(dueSet ? { kind: "task", text: text.trim(), due: due || null } : { kind: "task", text: text.trim() })) {
          setText("");
          setDueSet(false);
          changed(`Saved “${text.trim()}” on this phone: it's added when SirisOS is back.`);
          return;
        }
        throw err;
      }
      setText("");
      setDue(localToday());
      setDueSet(false);
      changed(`Added “${made.title}”${made.due ? `, ${dueLabel({ due: made.due, time: made.time, group: "later" })}` : ""}${made.repeat !== "none" ? `, repeats ${made.repeat}` : ""}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn't add it.");
    } finally {
      setAdding(false);
    }
  }

  const today = data ? data.counts.overdue + data.counts.today : null;
  return (
    <>
      <header className="page-head">
        <div>
          <p className="page-head__eyebrow">{today === null ? "Loading…" : today === 0 ? "Nothing due today" : `${today} for today`}</p>
          <h1 className="page-head__title">Tasks</h1>
        </div>
      </header>
      <Glass as="form" shape="pill" className="ask-bar" onSubmit={add} style={{ marginTop: 16 }}>
        <Plus aria-hidden="true" />
        <input className="ask-bar__input" placeholder="Add a task, like “pay rego Friday”" value={text}
          onChange={(e) => setText(e.target.value)} aria-label="Add a task" />
        <input type="date" className="task__date" value={due} aria-label="Due (clear it for no date)" title="Due today unless you change it; clear it for no date"
          onChange={(e) => { setDue(e.target.value); setDueSet(true); }} />
        <button type="submit" className="button button--small button--primary" disabled={adding || !text.trim()}>{adding ? "Adding…" : "Add"}</button>
      </Glass>
      {note && <p className="tone-good suggest__done" role="status" style={{ marginTop: 10 }}><Check size={14} aria-hidden="true" /> {note}</p>}
      {error && <p className="tone-critical" role="alert">{error}</p>}
      {data?.weekend && (data.hidden_work ?? 0) > 0 && (
        <p className="muted" style={{ marginTop: 10, fontSize: 13 }}>
          {data.hidden_work} work task{data.hidden_work === 1 ? "" : "s"} left for Monday.{" "}
          <button type="button" className="brief-link link-button" onClick={() => setShowWork(true)}>Show them</button>
        </p>
      )}
      {data?.weekend && showWork && (
        <p className="muted" style={{ marginTop: 10, fontSize: 13 }}>
          <button type="button" className="brief-link link-button" onClick={() => setShowWork(false)}>Hide work tasks for the weekend</button>
        </p>
      )}
      <div className="stack" style={{ marginTop: 14 }}>
        {!data && !res.error && <div className="skeleton" style={{ height: 160 }} aria-label="Loading tasks" />}
        {!data && res.error && <p className="tone-critical">{res.error}</p>}
        {data && ORDER.every((g) => data.counts[g] === 0) && <p className="muted">No tasks. Add one above, or say “remind me to…” in quick capture.</p>}
        <SlippingCard onChanged={() => res.reload(true).catch(() => undefined)} />
        {data && ORDER.filter((g) => data.counts[g] > 0).map((g) => <Group key={g} group={g} items={data.groups[g]} onChanged={changed} />)}
        <RepeatsCard onChanged={() => res.reload(true).catch(() => undefined)} />
        <HomeListsCard />
      </div>
    </>
  );
}

/** 9.9: Home Assistant's lists (the shopping list, chores): tick things off and add to them, shared with whoever else uses them. */
export function HomeListsCard() {
  const res = useResource<HomeLists>("tasks:home-lists", () => homeLists.get(), { staleMs: 30_000, persist: true });
  const lists = Array.isArray(res.data?.lists) ? res.data!.lists! : [];
  const [adding, setAdding] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [showDone, setShowDone] = useState<Record<string, boolean>>({});
  if (!lists.length) return null;
  const act = async (fn: () => Promise<HomeLists>) => {
    setError(null);
    try { res.mutate?.(await fn()); } catch (e) { setError(e instanceof Error ? e.message : "Home Assistant didn't take that."); }
  };
  return (
    <>
      {lists.map((l) => {
        const todo = l.items.filter((i) => i.status !== "completed");
        const done = l.items.filter((i) => i.status === "completed");
        return (
          <Glass key={l.entity_id} as="section" className="widget" style={{ minHeight: 0 }} aria-label={l.name}>
            <header className="widget__head"><ListChecks aria-hidden="true" /><span>{l.name}</span><span className="widget__source">{todo.length ? `${todo.length} to get` : "All done"}</span></header>
            <ul className="items">
              {todo.map((i) => (
                <li key={i.summary} className="item">
                  <button type="button" className="gym-sets__done" aria-label={`${i.summary}: done`} onClick={() => act(() => homeLists.done(l.entity_id, i.summary, true))}><Check size={16} aria-hidden="true" /></button>
                  <span className="item__text"><span className="item__title">{i.summary}</span></span>
                </li>
              ))}
              {showDone[l.entity_id] && done.map((i) => (
                <li key={`done-${i.summary}`} className="item muted">
                  <button type="button" className="gym-sets__done gym-sets__done--on" aria-label={`${i.summary}: not done`} onClick={() => act(() => homeLists.done(l.entity_id, i.summary, false))}><Check size={16} aria-hidden="true" /></button>
                  <span className="item__text"><span className="item__title" style={{ textDecoration: "line-through" }}>{i.summary}</span></span>
                </li>
              ))}
            </ul>
            <form className="row" style={{ gap: 8 }} onSubmit={(e) => { e.preventDefault(); const v = (adding[l.entity_id] ?? "").trim(); if (v) act(() => homeLists.add(l.entity_id, v)).then(() => setAdding({ ...adding, [l.entity_id]: "" })); }}>
              <input className="field" style={{ flex: 1, minWidth: 0 }} placeholder={`Add to ${l.name}`} aria-label={`Add to ${l.name}`} value={adding[l.entity_id] ?? ""} maxLength={200}
                onChange={(e) => setAdding({ ...adding, [l.entity_id]: e.target.value })} />
              <button type="submit" className="button">Add</button>
            </form>
            {done.length > 0 && (
              <button type="button" className="brief-link link-button" style={{ alignSelf: "flex-start", fontSize: 13 }} onClick={() => setShowDone({ ...showDone, [l.entity_id]: !showDone[l.entity_id] })}>
                {showDone[l.entity_id] ? "Hide done" : `${done.length} done`}
              </button>
            )}
            {error && <p className="tone-warning" role="status" style={{ margin: 0, fontSize: 13 }}>{error}</p>}
          </Glass>
        );
      })}
    </>
  );
}
