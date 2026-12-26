import { useState } from "react";
import { Check, CloudOff, ListTodo, TriangleAlert } from "lucide-react";
import { ago } from "../api/jobs";
import { inNativeApp } from "../api/nativeApp";
import { useResource } from "../api/resource";
import { reminders, type RemindersStatus } from "../api/tasks";
import { Glass } from "../components/Glass";
import { useShowMore } from "../components/ShowMore";

const HOW = { moved: "Copied into Reminders", there: "Was there already", done: "Done", deleted: "Deleted since", waiting: "On its way", missing: "Not found" } as const;
const s = (n: number, one: string) => `${n} ${one}${n === 1 ? "" : "s"}`;

/** NEXT_VERSION: Apple Reminders on the Tasks page: how the move went (and undoing it), what's still on its way, and
 *  anything that needs you. When all's well it's one quiet line. */
export function RemindersCard({ onChanged }: { onChanged: () => void }) {
  const res = useResource<RemindersStatus>("tasks:reminders", () => reminders.status(), { staleMs: 15_000, persist: true });
  const [said, setSaid] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState(false);
  const d = res.data;
  if (!d?.state) return null;

  async function act(fn: () => Promise<string | null>) {
    setBusy(true);
    setSaid(null);
    try {
      setSaid(await fn());
      await res.reload(true).catch(() => undefined);
      onChanged();
    } catch (e) {
      setSaid(e instanceof Error ? e.message : "That didn't work.");
    } finally {
      setBusy(false);
    }
  }
  const undo = () => {
    if (!window.confirm("Go back to SirisOS's own task list? Reminders you made stay in Reminders and leave SirisOS. The ones SirisOS made leave Reminders and stay here.")) return;
    act(async () => (await reminders.undo()).text);
  };
  const note = said && <p className="muted" role="status" style={{ margin: 0, fontSize: 13 }}>{said}</p>;

  if (d.state === "new" || d.state === "off") {
    // Nothing to do here in a browser that has never had it: it starts in the app.
    return (
      <p className="muted" style={{ margin: 0, fontSize: 13 }}>
        {said ?? (inNativeApp() ? "To use Apple Reminders as your task list, press and hold the SirisOS logo → SETSTRA and settings → Settings → Apple Reminders."
          : "These are SirisOS's own tasks. The SirisOS iPhone app can make Apple Reminders your one task list (Settings → Apple Reminders).")}
      </p>
    );
  }
  if (d.state === "undoing") {
    return <p className="muted" role="status" style={{ margin: 0, fontSize: 13 }}>Tasks are SirisOS's own again. The reminders it made go from your iPhone when the SirisOS app next opens.</p>;
  }

  const held = d.held ?? [];
  const errors = d.errors ?? [];
  const move = d.move && !d.checked ? d.move : null;
  return (
    <>
      <p className="muted task-sync" data-tool="reminders">
        <ListTodo size={13} aria-hidden="true" /> Apple Reminders{d.last_sync ? ` · checked ${ago(d.last_sync)}` : ""}
        {d.waiting ? ` · ${s(d.waiting, "change")} on ${d.waiting === 1 ? "its" : "their"} way` : ""}
        {!move && <button type="button" className="brief-link link-button" disabled={busy} onClick={undo}>Stop using Reminders</button>}
      </p>
      {!move && note}
      {(d.problem || errors.length > 0) && (
        <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Reminders problem">
          <header className="widget__head"><CloudOff aria-hidden="true" /><span className="tone-warning">Not getting to Reminders</span></header>
          {d.problem && <p style={{ margin: 0 }}>{d.problem}</p>}
          {errors.length > 0 && <ul className="items">{errors.slice(0, 5).map((e) => <li key={e.title} className="item"><span className="item__text"><div className="item__title">{e.title}</div><div className="item__subtitle">{e.error}</div></span></li>)}</ul>}
          <p className="muted" style={{ margin: 0, fontSize: 13 }}>Until then SirisOS alerts you for a task with a time that isn't in Reminders.</p>
        </Glass>
      )}
      {held.length > 0 && (
        <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Reminders that went">
          <header className="widget__head"><TriangleAlert aria-hidden="true" /><span className="tone-warning">{s(held.length, "reminder")} went at once</span></header>
          <p style={{ margin: 0 }}>They're gone from Reminders, but SirisOS has kept them in case that wasn't you: {held.slice(0, 4).join(", ")}{held.length > 4 ? ` and ${held.length - 4} more` : ""}.</p>
          <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
            <button type="button" className="button button--small button--primary" disabled={busy} onClick={() => act(async () => (await reminders.held("restore")).text)}>Put them back in Reminders</button>
            <button type="button" className="button button--small" disabled={busy} onClick={() => act(async () => (await reminders.held("remove")).text)}>I deleted them</button>
          </div>
        </Glass>
      )}
      {move && (
        <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Moved to Apple Reminders">
          <header className="widget__head"><Check aria-hidden="true" /><span>Your tasks are in Apple Reminders</span></header>
          <p style={{ margin: 0 }}>
            {move.total === 0 ? "There was nothing to copy across." : move.arrived === move.total ? `All ${move.total} SirisOS task${move.total === 1 ? "" : "s"} got there.` : `${move.arrived} of ${move.total} SirisOS tasks are there so far.`}
            {" "}Tick or add one in either place and it's the same in both. New ones go in {d.default_list ? `“${d.default_list}”` : "your default list"}.
          </p>
          {move.total > 0 && <button type="button" className="brief-link link-button" style={{ alignSelf: "flex-start", fontSize: 13 }} aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Hide them" : "Check each one"}</button>}
          {open && <Moved tasks={move.tasks} />}
          <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
            <button type="button" className="button button--small button--primary" disabled={busy} onClick={() => act(async () => { await reminders.checked(); return null; })}>Looks right</button>
            <button type="button" className="button button--small" disabled={busy} onClick={undo}>Undo the move</button>
          </div>
          {note}
        </Glass>
      )}
    </>
  );
}

function Moved({ tasks }: { tasks: NonNullable<RemindersStatus["move"]>["tasks"] }) {
  const { shown, toggle } = useShowMore(tasks, 8);
  return (
    <>
      <ul className="items">
        {shown.map((t, i) => (
          <li key={i} className="item">
            <span className={`item__dot ${t.how === "waiting" || t.how === "missing" ? "dot-warning" : "dot-good"}`} aria-hidden="true" />
            <span className="item__text"><div className="item__title">{t.title}</div><div className="item__subtitle">{[HOW[t.how], t.due && new Date(`${t.due}T12:00`).toLocaleDateString("en-AU", { weekday: "short", day: "numeric", month: "short" })].filter(Boolean).join(" · ")}</div></span>
          </li>
        ))}
      </ul>
      {toggle}
    </>
  );
}
