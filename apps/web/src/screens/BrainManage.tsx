import { useEffect, useState } from "react";
import { Archive, BrainCircuit, Pencil, RotateCcw, Search, Trash2, Undo2 } from "lucide-react";
import { brain, memories } from "../api/hub";
import { useResource } from "../api/resource";
import type { BrainArchived, BrainDeleted, SirisMemory } from "../api/types";
import { Glass } from "../components/Glass";
import { useShowMore } from "../components/ShowMore";

const dayLabel = (iso: string) => {
  const d = new Date(iso.length === 10 ? `${iso}T00:00:00` : iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
};

/** The shared "recently deleted" list: the Brain screen reloads it after a delete. */
export function useDeletedNotes() {
  return useResource<BrainDeleted[]>("brain:deleted", () => brain.deleted(), { staleMs: 30_000 });
}

/** Housekeeping for the brain: SirisAI's own memories, the archive, and notes deleted recently. (8.5: no handwriting check: OneNote is out of Siris.) */
export function BrainManage({ onRestored }: { onRestored?: (title: string) => void }) {
  // Both panels share one list of deleted notes, so what's deleted from the archive can be restored just below.
  const deleted = useDeletedNotes();
  return (
    <section aria-labelledby="manage-title">
      <h2 id="manage-title" className="section-title">Manage</h2>
      <div className="widget-grid">
        <MemoriesPanel />
        <ArchivePanel onDeleted={() => deleted.reload(true).catch(() => undefined)} />
        <DeletedPanel res={deleted} onRestored={onRestored} />
      </div>
    </section>
  );
}

/** What SirisAI saved with `remember`. The brain keeps its own copy of most of these as notes, so
 *  deleting a memory stops SirisAI recalling it; delete the note too to take it out of the brain. */
function MemoriesPanel() {
  const [q, setQ] = useState("");
  const [items, setItems] = useState<SirisMemory[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [confirming, setConfirming] = useState<number | null>(null);
  const [busy, setBusy] = useState<number | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const [editing, setEditing] = useState<{ id: number; text: string } | null>(null);
  const list = useShowMore(items ?? []);

  async function saveEdit() {
    if (!editing) return;
    setBusy(editing.id);
    try {
      const m = await memories.edit(editing.id, editing.text.trim());
      setItems((all) => (all ?? []).map((x) => (x.id === m.id ? m : x)));
      setDone("Memory corrected.");
      setEditing(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "That didn't work.");
    } finally {
      setBusy(null);
    }
  }

  useEffect(() => {
    let live = true;
    const timer = window.setTimeout(() => {
      memories
        .list(q)
        .then((m) => {
          if (!live) return;
          setItems(m);
          setError(null);
        })
        .catch((err) => live && setError(err instanceof Error ? err.message : "Couldn't load SirisAI's memories."));
    }, q ? 300 : 0);
    return () => {
      live = false;
      window.clearTimeout(timer);
    };
  }, [q]);

  async function remove(m: SirisMemory) {
    setBusy(m.id);
    try {
      await memories.remove(m.id);
      setItems((all) => (all ?? []).filter((x) => x.id !== m.id));
      setDone(`Deleted: “${m.content.length > 60 ? `${m.content.slice(0, 60)}…` : m.content}”`);
      setConfirming(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "That didn't work.");
    } finally {
      setBusy(null);
    }
  }

  return (
    <Glass className="widget" aria-label="SirisAI's memories">
      <div className="widget__head">
        <BrainCircuit aria-hidden="true" /> SirisAI's memories
      </div>
      <p className="muted" style={{ margin: 0, fontSize: 13 }}>
        What SirisAI saved from your chats. Correct one with the pencil; deleting one stops SirisAI recalling it, and can't be undone.
      </p>
      <label className="mini-search">
        <Search size={14} aria-hidden="true" />
        <input placeholder="Find a memory" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Find a memory" />
      </label>
      {done && <p className="tone-good" role="status" style={{ margin: 0, fontSize: 13 }}>{done}</p>}
      {error && <p className="tone-critical" style={{ margin: 0 }}>{error}</p>}
      {items === null && !error ? (
        <div className="skeleton" style={{ height: 60 }} />
      ) : items && items.length === 0 ? (
        <p className="muted" style={{ margin: 0 }}>{q ? "No memories match." : "SirisAI hasn't saved any memories yet."}</p>
      ) : (
        <>
        <ul className="items manage__list">
          {list.shown.map((m) => (
            <li key={m.id} className="item">
              <span className="item__text">
                {editing?.id === m.id ? (
                  <span className="stack" style={{ gap: 6 }}>
                    <textarea className="field" rows={3} aria-label="Memory" value={editing.text} onChange={(e) => setEditing({ id: m.id, text: e.target.value })} />
                    <span className="row" style={{ gap: 6 }}>
                      <button type="button" className="chip chip--button" onClick={saveEdit} disabled={busy === m.id || !editing.text.trim() || editing.text.trim() === m.content}>{busy === m.id ? "…" : "Save"}</button>
                      <button type="button" className="chip chip--button" onClick={() => setEditing(null)}>Cancel</button>
                    </span>
                  </span>
                ) : <div className="item__title manage__memory">{m.content}</div>}
                <div className="item__subtitle">
                  Saved {dayLabel(m.created_at)}
                  {m.recall_count > 0 && ` · recalled ${m.recall_count} time${m.recall_count === 1 ? "" : "s"}`}
                </div>
              </span>
              {confirming === m.id ? (
                <span className="manage__confirm">
                  <button type="button" className="chip chip--button delete-chip" onClick={() => remove(m)} disabled={busy === m.id}>
                    {busy === m.id ? "…" : "Delete"}
                  </button>
                  <button type="button" className="chip chip--button" onClick={() => setConfirming(null)}>Keep</button>
                </span>
              ) : (
                <span className="row" style={{ gap: 4 }}>
                  <button type="button" className="icon-link" onClick={() => { setDone(null); setEditing({ id: m.id, text: m.content }); }} aria-label={`Edit memory: ${m.content}`} title="Edit">
                    <Pencil size={15} aria-hidden="true" />
                  </button>
                  <button type="button" className="icon-link" onClick={() => setConfirming(m.id)} aria-label={`Delete memory: ${m.content}`} title="Delete">
                    <Trash2 size={15} aria-hidden="true" />
                  </button>
                </span>
              )}
            </li>
          ))}
        </ul>
        {list.toggle}
        </>
      )}
    </Glass>
  );
}

const FOLDERS: Record<string, string> = {
  Inbox: "Filed capture",
  Merged: "Merged into another note",
  History: "Older updates of a note you still have",
};

/** 12.56: what Siris has put away (captures already filed, merged notes, older updates), with a way to delete it.
 *  Deleted ones go to Recently deleted, like any other note. */
function ArchivePanel({ onDeleted }: { onDeleted: () => void }) {
  const res = useResource<BrainArchived[]>("brain:archived", () => brain.archived(), { staleMs: 60_000 });
  const [q, setQ] = useState("");
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [confirming, setConfirming] = useState(false);
  const [progress, setProgress] = useState<number | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const items = res.data ?? null;
  const words = q.trim().toLowerCase();
  const found = (items ?? []).filter((n) => !words || `${n.title} ${n.excerpt}`.toLowerCase().includes(words));
  const { shown, toggle } = useShowMore(found);
  const chosen = found.filter((n) => picked.has(n.path));
  const histories = chosen.filter((n) => n.folder === "History").length;

  const pick = (path: string) => {
    setDone(null);
    setConfirming(false);
    setPicked((p) => {
      const next = new Set(p);
      if (!next.delete(path)) next.add(path);
      return next;
    });
  };

  async function remove() {
    setError(null);
    const gone = new Set<string>();
    let failed: string | null = null;
    for (const [i, n] of chosen.entries()) {
      setProgress(i + 1);
      try {
        await brain.remove(n.title);
        gone.add(n.path);
      } catch (err) {
        failed = `${n.title}: ${err instanceof Error ? err.message : "that didn't work."}`;
        break;
      }
    }
    setProgress(null);
    setConfirming(false);
    setPicked((p) => new Set([...p].filter((x) => !gone.has(x))));
    if (gone.size) {
      res.mutate((items ?? []).filter((n) => !gone.has(n.path)));
      setDone(`Deleted ${gone.size} archived note${gone.size === 1 ? "" : "s"}. Restore from Recently deleted.`);
      onDeleted();
    }
    if (failed) setError(failed);
  }

  return (
    <Glass className="widget" aria-label="Archived notes">
      <div className="widget__head">
        <Archive aria-hidden="true" /> Archived notes{items && items.length > 0 ? ` (${items.length})` : ""}
      </div>
      <p className="muted" style={{ margin: 0, fontSize: 13 }}>What Siris has put away. Tick the ones you don't need and delete them; they can still be restored afterwards.</p>
      <label className="mini-search">
        <Search size={14} aria-hidden="true" />
        <input placeholder="Find an archived note" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Find an archived note" />
      </label>
      {done && <p className="tone-good" role="status" style={{ margin: 0, fontSize: 13 }}>{done}</p>}
      {(error || (!items && res.error)) && <p className="tone-critical" role="alert" style={{ margin: 0 }}>{error ?? res.error}</p>}
      {items === null && !res.error ? (
        <div className="skeleton" style={{ height: 60 }} />
      ) : items && found.length === 0 ? (
        <p className="muted" style={{ margin: 0 }}>{words ? "No archived notes match." : "The archive is empty."}</p>
      ) : items ? (
        <>
          <ul className="items manage__list">
            {shown.map((n) => (
              <li key={n.path} className="item">
                <label className="manage__pick">
                  <input type="checkbox" checked={picked.has(n.path)} onChange={() => pick(n.path)} disabled={progress !== null} aria-label={`Select ${n.title}`} />
                  <span className="item__text">
                    <div className="item__title manage__memory">{n.title}</div>
                    <div className="item__subtitle">{[FOLDERS[n.folder] ?? "Archived", n.date && dayLabel(n.date)].filter(Boolean).join(" · ")}</div>
                  </span>
                </label>
              </li>
            ))}
          </ul>
          {toggle}
          {confirming ? (
            <div className="stack" style={{ gap: 8 }}>
              <p style={{ margin: 0, fontSize: 14 }}>
                Delete {chosen.length === 1 ? `“${chosen[0].title}”` : `these ${chosen.length} archived notes`}?
                {histories > 0 && ` ${histories === 1 ? "One holds" : `${histories} hold`} the older updates of a note you still have.`}
              </p>
              <span className="manage__confirm">
                <button type="button" className="chip chip--button delete-chip" onClick={remove} disabled={progress !== null}>
                  {progress !== null ? `Deleting ${progress} of ${chosen.length}…` : "Delete"}
                </button>
                <button type="button" className="chip chip--button" onClick={() => setConfirming(false)} disabled={progress !== null}>Keep</button>
              </span>
            </div>
          ) : (
            <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
              <button type="button" className="chip chip--button delete-chip" onClick={() => setConfirming(true)} disabled={chosen.length === 0}>
                <Trash2 size={13} aria-hidden="true" /> {chosen.length ? `Delete ${chosen.length} selected` : "Delete selected"}
              </button>
              <button type="button" className="chip chip--button" onClick={() => { setDone(null); setPicked(chosen.length === found.length ? new Set() : new Set(found.map((n) => n.path))); }}>
                {chosen.length === found.length ? "Select none" : `Select all ${found.length}`}
              </button>
            </div>
          )}
        </>
      ) : null}
    </Glass>
  );
}

function DeletedPanel({ res, onRestored }: { res: ReturnType<typeof useDeletedNotes>; onRestored?: (title: string) => void }) {
  const [busy, setBusy] = useState<string | null>(null);
  const [confirming, setConfirming] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const items = res.data ?? null;
  const { shown, toggle } = useShowMore(items ?? []);

  async function act(d: BrainDeleted, kind: "restore" | "purge") {
    setBusy(d.title);
    setError(null);
    try {
      if (kind === "restore") {
        await brain.restore(d.title);
        setDone(`Restored ${d.title}`);
        onRestored?.(d.title);
      } else {
        await brain.purge(d.title);
        setDone(`Deleted ${d.title} permanently`);
      }
      setConfirming(null);
      res.mutate((items ?? []).filter((x) => x !== d));
      res.reload(true).catch(() => undefined);
    } catch (err) {
      setError(err instanceof Error ? err.message : "That didn't work.");
    } finally {
      setBusy(null);
    }
  }

  return (
    <Glass className="widget" aria-label="Recently deleted">
      <div className="widget__head">
        <Trash2 aria-hidden="true" /> Recently deleted
      </div>
      {done && <p className="tone-good" role="status" style={{ margin: 0, fontSize: 13 }}>{done}</p>}
      {(error || (!items && res.error)) && <p className="tone-critical" style={{ margin: 0 }}>{error ?? res.error}</p>}
      {items === null && !res.error ? (
        <div className="skeleton" style={{ height: 40 }} />
      ) : items && items.length === 0 ? (
        <p className="muted" style={{ margin: 0 }}>Nothing deleted.</p>
      ) : (
        <>
        <ul className="items manage__list">
          {shown.map((d) => (
            <li key={`${d.title}-${d.date}`} className="item">
              <span className="item__text">
                <div className="item__title">{d.title}</div>
                <div className="item__subtitle">
                  {d.restorable ? `Deleted ${dayLabel(d.date)} · from ${d.path}` : `Deleted permanently ${dayLabel(d.date)}`}
                </div>
              </span>
              {d.restorable &&
                (confirming === d.title ? (
                  <span className="manage__confirm">
                    <button type="button" className="chip chip--button delete-chip" onClick={() => act(d, "purge")} disabled={busy !== null}>
                      {busy === d.title ? "…" : "Delete forever"}
                    </button>
                    <button type="button" className="chip chip--button" onClick={() => setConfirming(null)}>Keep</button>
                  </span>
                ) : (
                  <span className="manage__confirm">
                    <button type="button" className="chip chip--button" onClick={() => act(d, "restore")} disabled={busy !== null} aria-label={`Restore ${d.title}`}>
                      <RotateCcw size={13} aria-hidden="true" /> {busy === d.title ? "…" : "Restore"}
                    </button>
                    <button type="button" className="icon-link" onClick={() => setConfirming(d.title)} aria-label={`Delete ${d.title} forever`} title="Delete forever">
                      <Trash2 size={15} aria-hidden="true" />
                    </button>
                  </span>
                ))}
            </li>
          ))}
        </ul>
        {toggle}
        </>
      )}
    </Glass>
  );
}

/** The bar shown after a delete, with Undo while the note can still be restored. */
export function DeletedBar({ title, permanent, onUndone, onClose }: { title: string; permanent: boolean; onUndone: () => void; onClose: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function undo() {
    setBusy(true);
    try {
      await brain.restore(title);
      onUndone();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn't undo that.");
      setBusy(false);
    }
  }
  return (
    <Glass className="deleted-bar" role="status">
      <Trash2 size={16} aria-hidden="true" />
      <span className="deleted-bar__text">{error ?? `Deleted ${title}${permanent ? " permanently" : ""}`}</span>
      {!permanent && !error && (
        <button type="button" className="chip chip--button" onClick={undo} disabled={busy}>
          <Undo2 size={13} aria-hidden="true" /> {busy ? "…" : "Undo"}
        </button>
      )}
      <button type="button" className="icon-link" onClick={onClose} aria-label="Dismiss">×</button>
    </Glass>
  );
}
