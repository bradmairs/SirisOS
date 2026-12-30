import { useEffect, useRef, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { openHref } from "./Sections";
import { ListTodo, Play, Timer } from "lucide-react";
import { refreshLists } from "../api/resource";
import { dueLabel, tasks } from "../api/tasks";
import { work, type TrackerState } from "../api/work";
import { Sheet } from "./Sheet";

/** Keyboard shortcuts on a computer (12.75.0): G then a letter jumps to a section, N adds a task, W is the work
 * timer, ? lists them. Search keeps ⌘K and / (searchShortcut.ts). None of them fire while you're typing, with a sheet
 * open, or with a modifier held, so the browser's own shortcuts are left alone. */

export const JUMPS: { key: string; label: string; to: string }[] = [
  { key: "h", label: "Home", to: "/" },
  { key: "t", label: "Tasks", to: "/tasks" },
  { key: "p", label: "Projects", to: "/projects" },
  { key: "w", label: "Work", to: "/work" },
  { key: "e", label: "Engineering", to: "/engineering" },
  { key: "b", label: "Finances", to: "/budget" },
  { key: "f", label: "Fitness", to: "/fitness" },
  { key: "d", label: "Health", to: "/health" },
  { key: "g", label: "SETSTRA", to: "/gym" },
  { key: "m", label: "Meals", to: "/meals" },
  { key: "k", label: "Around the week", to: "/week" },
  { key: "l", label: "Life Admin", to: "/life" },
  { key: "r", label: "Reviews: tonight", to: "/wrapup" },
  { key: "a", label: "SirisAI", to: "/assistant" },
  { key: "s", label: "Siris", to: "/brain" },
  { key: "i", label: "Inbox", to: "/inbox" },
  { key: "x", label: "Server", to: "/status" },
];
const JUMP_MS = 1500;

type Open = "task" | "timer" | "help" | null;

export function Shortcuts() {
  const [open, setOpen] = useState<Open>(null);
  const navigate = useNavigate();
  const jumping = useRef(0);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey || e.repeat || e.isComposing || e.defaultPrevented) return;
      if (e.target instanceof HTMLElement && (e.target.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName))) return;
      if (document.querySelector('[role="dialog"]')) { jumping.current = 0; return; }
      const key = e.key.toLowerCase();
      if (jumping.current && Date.now() - jumping.current < JUMP_MS) {
        jumping.current = 0;
        const jump = JUMPS.find((j) => j.key === key);
        if (jump) { e.preventDefault(); navigate(openHref(jump.to, jump.label)); }
        return;
      }
      jumping.current = 0;
      if (key === "g") jumping.current = Date.now();
      else if (key === "n") { e.preventDefault(); setOpen("task"); }
      else if (key === "w") { e.preventDefault(); setOpen("timer"); }
      else if (key === "?") { e.preventDefault(); setOpen("help"); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [navigate]);
  const close = () => setOpen(null);
  if (open === "task") return <AddTaskSheet onClose={close} />;
  if (open === "timer") return <TimerSheet onClose={close} />;
  if (open === "help") return <HelpSheet onClose={close} />;
  return null;
}

function AddTaskSheet({ onClose }: { onClose: () => void }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null);
  const box = useRef<HTMLInputElement>(null);
  async function add(e: FormEvent) {
    e.preventDefault();
    if (!text.trim() || busy) return;
    setBusy(true); setNote(null);
    try {
      const made = await tasks.add({ text: text.trim() });
      refreshLists(["tasks"]);
      setNote({ ok: true, text: `Added “${made.title}”${made.due ? `, ${dueLabel({ due: made.due, time: made.time, group: "later" })}` : ""}. Add another, or Esc to close.` });
      setText("");
    } catch (err) {
      setNote({ ok: false, text: err instanceof Error ? err.message : "Couldn't add that." });
    } finally {
      setBusy(false);
      box.current?.focus();
    }
  }
  return (
    <Sheet label="Add a task" onClose={onClose}>
      <h2 className="sheet__title"><ListTodo size={18} aria-hidden="true" /> Add a task</h2>
      <form className="row" style={{ gap: 8 }} onSubmit={add}>
        <input ref={box} autoFocus className="field" style={{ flex: 1 }} value={text} maxLength={300} onChange={(e) => setText(e.target.value)}
          aria-label="Task" placeholder="Call the plumber tomorrow 9am" />
        <button type="submit" className="button button--primary" disabled={busy || !text.trim()}>Add</button>
      </form>
      {note && <p role={note.ok ? "status" : "alert"} className={note.ok ? "tone-good" : "tone-critical"} style={{ margin: "10px 0 0" }}>{note.text}</p>}
    </Sheet>
  );
}

function TimerSheet({ onClose }: { onClose: () => void }) {
  const [state, setState] = useState<TrackerState | null>(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { work.tracker().then(setState).catch((e) => setError(e instanceof Error ? e.message : "The timer isn't available just now.")); }, []);
  async function run(fn: () => Promise<TrackerState>) {
    setBusy(true); setError(null);
    try {
      await fn();
      refreshLists(["work"]);
      onClose();
    } catch (e) {
      setError(e instanceof Error ? e.message : "That didn't work.");
      setBusy(false);
    }
  }
  const running = state?.running;
  const again = (state?.recent ?? []).filter((x) => x.what !== running?.what).slice(0, 6);
  return (
    <Sheet label="Work timer" onClose={onClose}>
      <h2 className="sheet__title"><Timer size={18} aria-hidden="true" /> Work timer</h2>
      {running && <p style={{ margin: "0 0 10px" }}>On <strong>{running.what}</strong> since {running.start}.</p>}
      {!running && state?.paused && <p style={{ margin: "0 0 10px" }}>Paused: <strong>{state.paused.what}</strong></p>}
      <form className="row" style={{ gap: 8 }} onSubmit={(e) => { e.preventDefault(); if (text.trim() && !busy) void run(() => work.start(text.trim())); }}>
        <input autoFocus className="field" style={{ flex: 1 }} value={text} maxLength={200} onChange={(e) => setText(e.target.value)}
          aria-label="What you're starting" placeholder={running ? "Switch to… (codeword, code or task)" : "Codeword, code or task"} />
        <button type="submit" className="button button--primary" disabled={busy || !text.trim()}><Play size={14} aria-hidden="true" /> {running ? "Switch" : "Start"}</button>
      </form>
      <div className="row" style={{ gap: 6, flexWrap: "wrap", marginTop: 10 }}>
        {running && <button type="button" className="button button--small" disabled={busy} onClick={() => void run(work.pause)}>Pause</button>}
        {running && <button type="button" className="button button--small" disabled={busy} onClick={() => void run(work.stop)}>Stop</button>}
        {!running && state?.paused && <button type="button" className="button button--small button--primary" disabled={busy} onClick={() => void run(work.resume)}>Resume</button>}
        {again.map((x) => (
          <button key={`${x.what}|${x.code}`} type="button" className="chip chip--button" disabled={busy} onClick={() => void run(() => work.start(x.what, x.code || undefined))}>
            {x.code ? `${x.what} · ${x.code}` : x.what}</button>
        ))}
      </div>
      {error && <p role="alert" className="tone-critical" style={{ margin: "10px 0 0" }}>{error}</p>}
    </Sheet>
  );
}

const Key = ({ children }: { children: string }) => <kbd className="kbd">{children}</kbd>;

function HelpSheet({ onClose }: { onClose: () => void }) {
  return (
    <Sheet label="Keyboard shortcuts" onClose={onClose}>
      <h2 className="sheet__title">Keyboard shortcuts</h2>
      <dl className="shortcuts">
        <div><dt><Key>N</Key></dt><dd>Add a task</dd></div>
        <div><dt><Key>W</Key></dt><dd>Start, switch or stop the work timer</dd></div>
        <div><dt><Key>/</Key></dt><dd>Search (⌘K or Ctrl+K works while typing)</dd></div>
        <div><dt><Key>?</Key></dt><dd>This list</dd></div>
        <div><dt><Key>Esc</Key></dt><dd>Close what's open</dd></div>
      </dl>
      <h3 className="shortcuts__head"><Key>G</Key> then a letter goes to</h3>
      <dl className="shortcuts">{JUMPS.map((j) => <div key={j.key}><dt><Key>{j.key.toUpperCase()}</Key></dt><dd>{j.label}</dd></div>)}</dl>
    </Sheet>
  );
}
