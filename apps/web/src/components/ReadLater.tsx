import { List } from "./List";
import { useEffect, useRef, useState } from "react";
import { Bookmark, BookmarkCheck, Check, Square, Volume2, X } from "lucide-react";
import { readLater, type LaterItem } from "../api/everyday";
import { refreshResource, useResource } from "../api/resource";
import { Glass } from "./Glass";

/** 12.18: the bookmark on each brief story. */
export function SaveForLater({ story }: { story: { url: string; title: string; source: string; topic: string } }) {
  const list = useResource("read-later", () => readLater.list(), { staleMs: 60_000 });
  const saved = !!list.data?.items.some((i) => i.url === story.url && !i.read_at);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const save = async () => {
    if (saved || busy) return;
    setBusy(true); setMsg(null);
    try { await readLater.save(story); refreshResource("read-later"); setMsg("Saved"); }
    catch (e) { setMsg(e instanceof Error ? e.message : "Couldn't save it."); }
    finally { setBusy(false); }
  };
  return (
    <button type="button" className="icon-link brief-story__save" aria-label={saved ? `Saved for later: ${story.title}` : `Read later: ${story.title}`}
      aria-pressed={saved} disabled={busy} onClick={save} title={msg ?? (saved ? "Saved for later" : "Read later")}>
      {saved ? <BookmarkCheck size={16} aria-hidden="true" /> : <Bookmark size={16} aria-hidden="true" />}
    </button>
  );
}

function speakable(items: LaterItem[]): string[] {
  return [`Read later: ${items.length} ${items.length === 1 ? "story" : "stories"}.`,
    ...items.map((i) => `${i.title}${i.source ? `, from ${i.source}` : ""}. ${i.summary ?? "There's no summary for this one."}`)];
}

/** 12.18: the stories you saved, each with its three-line summary; Read aloud reads them all. */
export function ReadLaterCard() {
  const list = useResource("read-later", () => readLater.list(), { staleMs: 30_000 });
  const ref = useRef<HTMLElement>(null);
  const [speaking, setSpeaking] = useState(false);
  const items = (list.data?.items ?? []).filter((i) => !i.read_at);
  const canSpeak = typeof window !== "undefined" && "speechSynthesis" in window;
  useEffect(() => {
    if (new URLSearchParams(window.location.search).get("view") === "read-later" && items.length) ref.current?.scrollIntoView?.({ block: "start" });
  }, [items.length]);
  useEffect(() => () => { if ("speechSynthesis" in window) window.speechSynthesis?.cancel(); }, []);
  if (!items.length) return null;
  const speak = () => {
    if (!canSpeak) return;
    if (speaking) { window.speechSynthesis.cancel(); setSpeaking(false); return; }
    const parts = speakable(items);
    parts.forEach((text, n) => {
      const u = new SpeechSynthesisUtterance(text);
      if (n === parts.length - 1) u.onend = () => setSpeaking(false);
      window.speechSynthesis.speak(u);
    });
    setSpeaking(true);
  };
  const act = async (fn: () => Promise<unknown>) => { await fn().catch(() => undefined); refreshResource("read-later"); };
  return (
    <Glass as="section" ref={ref} className="widget read-later" style={{ minHeight: 0 }} aria-label="Read later">
      <header className="widget__head"><Bookmark aria-hidden="true" /><span>Read later ({items.length})</span>
        {canSpeak && <button type="button" className="chip chip--button" style={{ marginLeft: "auto" }} onClick={speak} aria-pressed={speaking}>
          {speaking ? <><Square size={12} aria-hidden="true" /> Stop</> : <><Volume2 size={13} aria-hidden="true" /> Read aloud</>}</button>}
      </header>
      <List className="items">
        {items.map((i) => (
          <li key={i.id} className="read-later__item">
            <div className="item__text">
              <a href={i.url} target="_blank" rel="noreferrer" className="brief-story__title" onClick={() => act(() => readLater.read(i.id))}>{i.title}</a>
              <span className="item__subtitle" style={{ display: "block" }}>{[i.source, i.clears_in_days != null ? `clears in ${i.clears_in_days} day${i.clears_in_days === 1 ? "" : "s"}` : null].filter(Boolean).join(" · ")}</span>
              {i.summary ? <p className="read-later__summary">{i.summary.split("\n").map((l) => <span key={l} style={{ display: "block" }}>{l}</span>)}</p>
                : <p className="muted" style={{ margin: "4px 0 0", fontSize: 13 }}>{i.no_summary ?? "Summarising…"}</p>}
            </div>
            <div className="row" style={{ gap: 4, alignSelf: "flex-start" }}>
              <button type="button" className="icon-link" aria-label={`Read: ${i.title}`} onClick={() => act(() => readLater.read(i.id))}><Check size={16} aria-hidden="true" /></button>
              <button type="button" className="icon-link" aria-label={`Remove: ${i.title}`} onClick={() => act(() => readLater.remove(i.id))}><X size={16} aria-hidden="true" /></button>
            </div>
          </li>
        ))}
      </List>
      <p className="muted" style={{ margin: 0, fontSize: 12 }}>A digest on Saturday morning. Unread ones clear after a fortnight.</p>
    </Glass>
  );
}
