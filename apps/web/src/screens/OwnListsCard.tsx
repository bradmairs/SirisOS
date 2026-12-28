import { useRef, useState, type FormEvent } from "react";
import { Check, ListPlus, RotateCcw, Trash2, X } from "lucide-react";
import { useResource } from "../api/resource";
import { homeLists, ownLists, type HomeLists, type OwnList } from "../api/tasks";
import { Glass } from "../components/Glass";
import { List } from "../components/List";
import { say } from "../components/Undo";

/** Your own lists (a packing list, a camping checklist), kept by SirisAI: the ones you make and go through by voice, to tick and
    change here. Home Assistant's are HomeListsCard's. Nothing shows with a SirisAI from before they were shared, or in guest mode. */
export function OwnListsCard() {
  const res = useResource<HomeLists>("tasks:home-lists", () => homeLists.get(), { staleMs: 30_000, persist: true });
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  /** Ticks show at once, however fast you go down the list, and are sent one after another. */
  const line = useRef<Promise<unknown>>(Promise.resolve());
  const waiting = useRef(0);
  const shown = useRef<HomeLists | null>(null);
  shown.current = res.data ?? null;
  const lists = res.data?.own;
  if (!Array.isArray(lists)) return null;

  const act = async (fn: () => Promise<HomeLists>): Promise<HomeLists | null> => {
    if (busy) return null;
    setBusy(true);
    try {
      const now = await fn();
      res.mutate?.(now);
      return now;
    } catch (e) {
      say(e instanceof Error ? e.message : "SirisAI didn't take that.", false);
      return null;
    } finally {
      setBusy(false);
    }
  };
  const tick = (id: string, text: string, done: boolean) => {
    const now = shown.current;
    if (!now?.own) return;
    shown.current = { ...now, own: now.own.map((l) => (l.id === id ? { ...l, items: l.items.map((i) => (i.text === text ? { ...i, done } : i)) } : l)) };
    res.mutate?.(shown.current);
    waiting.current += 1;
    line.current = line.current.then(async () => {
      try {
        const got = await ownLists.done(id, text, done);
        waiting.current -= 1;
        if (!waiting.current) res.mutate?.(got);
      } catch (e) {
        waiting.current -= 1;
        say(e instanceof Error ? e.message : "SirisAI didn't take that.", false);
        await res.reload(true).catch(() => undefined);
      }
    });
  };
  const make = async (e: FormEvent) => {
    e.preventDefault();
    const called = name.trim();
    const now = called ? await act(() => ownLists.make(called)) : null;
    if (now) {
      setName("");
      setOpen(now.own?.[0]?.id ?? null);  // the newest comes first
    }
  };

  return (
    <Glass as="section" data-tool="own-lists" className="widget" style={{ minHeight: 0 }} aria-label="Your lists">
      <header className="widget__head"><ListPlus aria-hidden="true" /><span>Your lists</span><span className="widget__source">{lists.length || ""}</span></header>
      {lists.map((l) => <One key={l.id} list={l} open={open === l.id} toggle={() => setOpen(open === l.id ? null : l.id)} busy={busy} act={act} tick={tick} />)}
      <form className="row" style={{ gap: 8 }} onSubmit={make}>
        <input className="field" style={{ flex: 1, minWidth: 0 }} placeholder="New list, like Packing" aria-label="New list" value={name} maxLength={80} onChange={(e) => setName(e.target.value)} />
        <button type="submit" className="button" disabled={busy || !name.trim()}>Make</button>
      </form>
      {!lists.length && <p className="muted" style={{ margin: 0, fontSize: 13 }}>A packing list starts with what your next trip needs. Or tell SirisAI “make a camping checklist”, then “go through it”.</p>}
    </Glass>
  );
}

function One({ list, open, toggle, busy, act, tick }: { tick: (id: string, text: string, done: boolean) => void; list: OwnList; open: boolean; toggle: () => void; busy: boolean; act: (fn: () => Promise<HomeLists>) => Promise<HomeLists | null> }) {
  const [adding, setAdding] = useState("");
  const field = useRef<HTMLInputElement>(null);
  const left = list.items.filter((i) => !i.done).length;
  const state = !list.items.length ? "Empty" : left ? `${left} to go` : "All done";
  return (
    <div className="own-list">
      <button type="button" className="own-list__head" aria-expanded={open} onClick={toggle}>
        <span className="own-list__name">{list.name}</span><span className="muted">{state}</span>
      </button>
      {open && (
        <div className="stack" style={{ gap: 10 }}>
          <List className="items" aria-label={list.name}>
            {list.items.map((i) => (
              <li key={i.text} className={i.done ? "item muted" : "item"}>
                <button type="button" className={i.done ? "gym-sets__done gym-sets__done--on" : "gym-sets__done"} aria-label={`${i.text}: ${i.done ? "not done" : "done"}`}
                  onClick={() => tick(list.id, i.text, !i.done)}><Check size={16} aria-hidden="true" /></button>
                <span className="item__text"><span className="item__title" style={i.done ? { textDecoration: "line-through" } : undefined}>{i.text}</span></span>
                <button type="button" className="own-list__off" aria-label={`Take ${i.text} off`} disabled={busy}
                  onClick={async () => { if (await act(() => ownLists.removeItem(list.id, i.text))) say(`Took ${i.text} off.`, true, { label: "Undo", run: async () => { if (await act(() => ownLists.add(list.id, i.text)) && i.done) tick(list.id, i.text, true); } }); }}><X size={16} aria-hidden="true" /></button>
              </li>
            ))}
          </List>
          <form className="row" style={{ gap: 8 }} onSubmit={async (e) => { e.preventDefault(); const v = adding.trim(); if (v && await act(() => ownLists.add(list.id, v))) { setAdding(""); field.current?.focus(); } }}>
            <input ref={field} className="field" style={{ flex: 1, minWidth: 0 }} placeholder={`Add to ${list.name}`} aria-label={`Add to ${list.name}`} value={adding} maxLength={120} onChange={(e) => setAdding(e.target.value)} />
            <button type="submit" className="button" disabled={busy || !adding.trim()}>Add</button>
          </form>
          <div className="row" style={{ gap: 8 }}>
            {left < list.items.length && <button type="button" className="chip chip--button" disabled={busy} onClick={() => act(() => ownLists.again(list.id))}><RotateCcw size={14} aria-hidden="true" /> Untick all</button>}
            <button type="button" className="chip chip--button" disabled={busy}
              onClick={async () => { if (await act(() => ownLists.remove(list.id))) say(`Deleted ${list.name}.`, true, { label: "Undo", run: async () => { await act(() => ownLists.restore()); } }); }}><Trash2 size={14} aria-hidden="true" /> Delete list</button>
          </div>
        </div>
      )}
    </div>
  );
}
