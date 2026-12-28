import { List } from "./List";
import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { SeenMark } from "./Smart";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { keep, unreachable } from "../api/outbox";
import { AlertTriangle, ArrowUpRight, Bell, CheckCircle2, Clock, Inbox as InboxIcon, Lightbulb, ShieldAlert } from "lucide-react";
import { inbox } from "../api/hub";
import { readAloud } from "../api/command";
import type { InboxAction, InboxCounts, InboxEvent, InboxItem } from "../api/types";
import { Glass } from "./Glass";
import { NotificationSettings } from "./NotificationSettings";
import { ShowMoreToggle, capped } from "./ShowMore";
import { NotLoaded } from "./NotLoaded";
import { CardReply } from "./CardReply";
import { Linked, withoutLinks } from "./Linked";

/**
 * The inbox (ADR 110): everything that needs Brad, from SirisAI's attention
 * feed (alerts, approvals, suggestions, reviews) and SirisOS's own watch (apps
 * down, overdue tasks, the Archive queue). One live stream serves every
 * component that shows it -- Home, the Inbox screen, the menu badge -- and
 * reconnects by itself (5 s, backing off to 60 s) when the connection drops.
 */

interface State {
  items: InboxItem[];
  counts: InboxCounts;
  connected: boolean;
  loaded: boolean;
  /** 12.67.5: why the list couldn't be read, when it has never been read. */
  error?: string | null;
  /** 12.13: what the last Fix it did, said for a few seconds after its card goes. */
  fixed?: string | null;
}

const SEVERITY_ORDER = { urgent: 0, attention: 1, info: 2 } as const;
let state: State = { items: [], counts: { open: 0, urgent: 0 }, connected: false, loaded: false };
const listeners = new Set<() => void>();
let controller: AbortController | null = null;
let stopTimer: number | null = null;

function set(next: Partial<State>) {
  state = { ...state, ...next };
  listeners.forEach((fn) => fn());
}

function sorted(items: InboxItem[]): InboxItem[] {
  return [...items].sort((a, b) => SEVERITY_ORDER[a.severity] - SEVERITY_ORDER[b.severity] || b.updated_at.localeCompare(a.updated_at));
}

export function applyEvent(items: InboxItem[], event: InboxEvent): InboxItem[] {
  if (event.type === "snapshot") return sorted(event.items);
  const ids = new Set(event.items.map((i) => i.id));
  const rest = items.filter((i) => !ids.has(i.id));
  return sorted(event.type === "upsert" ? [...rest, ...event.items] : rest);
}

function countsOf(items: InboxItem[]): InboxCounts {
  return { open: items.length, urgent: items.filter((i) => i.severity === "urgent").length };
}

/** 12.72: SirisAI's answer to a reply typed on a card. The card can go because of it (the day's question, answered), so the
 * answer is said above the list instead, whichever of the two arrives first. */
const answers = new Map<string, string>();
function sayFixed(text: string) {
  set({ fixed: text });
  window.setTimeout(() => { if (state.fixed === text) set({ fixed: null }); }, 10_000);
}
function answered(id: string, text: string) {
  answers.set(id, text);
  if (!state.items.some((i) => i.id === id)) sayGone();
}
function sayGone() {
  for (const [id, text] of [...answers]) {
    if (state.items.some((i) => i.id === id)) continue;
    answers.delete(id);
    sayFixed(text);
  }
}

async function run(signal: AbortSignal) {
  let delay = 5_000;
  while (!signal.aborted) {
    try {
      for await (const event of inbox.stream(signal)) {
        delay = 5_000;
        const items = applyEvent(state.items, event);
        set({ items, counts: countsOf(items), connected: true, loaded: true, error: null });
        sayGone();
      }
    } catch {
      if (signal.aborted) return;
      // Fall back to one plain read so the list isn't empty while reconnecting.
      try {
        const now = await inbox.list();
        set({ items: sorted(now.items), counts: now.counts, loaded: true, error: null });
      } catch (e) {
        // Nothing read yet: that's not the same as nothing in it.
        set({ loaded: true, error: state.loaded && !state.error ? null : e instanceof Error ? e.message : "SirisOS can't be reached." });
      }
    }
    set({ connected: false });
    await new Promise((resolve) => window.setTimeout(resolve, delay));
    delay = Math.min(delay * 2, 60_000);
  }
}

function subscribe(fn: () => void): () => void {
  listeners.add(fn);
  if (stopTimer !== null) {
    window.clearTimeout(stopTimer);
    stopTimer = null;
  }
  if (!controller) {
    controller = new AbortController();
    void run(controller.signal);
  }
  return () => {
    listeners.delete(fn);
    if (listeners.size === 0) {
      // A short grace period, so navigating between screens keeps one stream.
      stopTimer = window.setTimeout(() => {
        controller?.abort();
        controller = null;
        stopTimer = null;
      }, 2_000);
    }
  };
}

/** For tests: forget everything and close the stream. */
export function resetInbox() {
  controller?.abort();
  controller = null;
  answers.clear();
  state = { items: [], counts: { open: 0, urgent: 0 }, connected: false, loaded: false, error: null };
}

export function useInbox() {
  const snapshot = useSyncExternalStore(subscribe, () => state);
  /** Do it, then drop the item. Not optimistic: an approval that fails must
   * stay on screen with its error, not vanish and come back. */
  async function act(item: InboxItem, action: string, pin?: string, body?: string) {
    let result: unknown;
    try {
      result = action === "dismiss" ? await inbox.dismiss(item.id) : await inbox.act(item.id, action, pin, body);
    } catch (e) {
      // Offline (7.7): "Got it" and dismiss wait on the phone; approvals never do.
      if ((action === "dismiss" || action === "acknowledge") && unreachable(e) && keep({ kind: "inbox", id: item.id, action })) {
        const items = state.items.filter((i) => i.id !== item.id);
        set({ items, counts: countsOf(items) });
        return { queued: true };
      }
      throw e;
    }
    // A slow one (SirisAI 3.72) is still running: the item stays until it's done.
    if (pending(result)) return result;
    // 12.13: Fix it that didn't fix it, or Ask SirisAI: the card stays, with what was tried.
    const fix = fixOf(result);
    if (fix && !fix.fixed) {
      const updated = (result as { item?: Partial<InboxItem> }).item;
      if (updated && action === "fix") set({ items: state.items.map((i) => (i.id === item.id ? { ...i, body: updated.body ?? i.body, actions: updated.actions ?? i.actions } : i)) });
      return result;
    }
    answers.delete(item.id);
    const items = state.items.filter((i) => i.id !== item.id);
    set({ items, counts: countsOf(items), ...(fix?.fixed ? { fixed: `Fixed: ${fix.message}` } : {}) });
    if (body && asksName(item, action)) {
      const inUnifi = (result as { result?: { unifi?: boolean } } | undefined)?.result?.unifi;
      sayFixed(inUnifi ? `Named it ${body} in UniFi.` : `SirisAI calls it ${body} now, but it needs updating before it can name devices in UniFi.`);
    }
    if (fix?.fixed) window.setTimeout(() => { if (state.fixed) set({ fixed: null }); }, 10_000);
    return result;
  }
  return { ...snapshot, act };
}

/** What Fix it did (SirisAI 4.37 / SirisOS 12.13): fixed, what it says, and a question for SirisAI when it wasn't. */
export interface FixResult { fixed: boolean; message: string; steps?: string[]; ask?: string | null }

export function fixOf(result: unknown): FixResult | null {
  const r = (result as { result?: Partial<FixResult> } | undefined)?.result;
  if (!r || typeof r !== "object" || (typeof r.fixed !== "boolean" && !r.ask)) return null;
  return { fixed: !!r.fixed, message: r.message ?? "", steps: r.steps ?? [], ask: r.ask ?? null };
}

function pending(result: unknown): string | null {
  const r = (result as { result?: { pending?: boolean; message?: string } } | undefined)?.result;
  return r?.pending ? r.message ?? "Still working on it." : null;
}

/** NEXT_VERSION: Name it on a new device's card needs a name typed in, which goes to UniFi. */
function asksName(item: InboxItem, action: string): boolean {
  return item.source === "devices" && action === "name";
}

const KIND_ICON = { alert: AlertTriangle, confirm: ShieldAlert, suggestion: Lightbulb, review: InboxIcon, waiting: Clock, notice: Bell } as const;

function linkFor(item: InboxItem): { to?: string; href?: string } {
  if (item.url) return { href: item.url };
  if (item.link?.startsWith("brain")) return { to: "/brain" };
  if (item.link?.startsWith("cameras")) return { to: "/#cameras" };
  return {};
}

export function InboxRow({ item, onAct, focused = false }: { item: InboxItem; onAct: (item: InboxItem, action: string, pin?: string, body?: string) => Promise<unknown>; focused?: boolean }) {
  const [asking, setAsking] = useState<InboxAction | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [askQ, setAskQ] = useState<string | null>(null);
  // 12.72: a question from Siris shows its reply box straight away; on any other card it's behind Reply.
  const [replying, setReplying] = useState(item.source === "brain_question");
  const navigate = useNavigate();
  // SirisAI wants its approval PIN for this action (2.46): ask, then send it with the action.
  const [needsPin, setNeedsPin] = useState<string | null>(null);
  const [pin, setPin] = useState("");
  const [naming, setNaming] = useState(false);
  const [name, setName] = useState("");
  const Icon = KIND_ICON[item.kind] ?? Bell;
  const link = linkFor(item);
  const row = useRef<HTMLLIElement>(null);
  // "Read it to me" (9.53): a card with a listen action (SirisAI's daily briefing) keeps its
  // text out of sight and reads it aloud in SirisAI's voice instead. Played here, not on the server.
  const listens = item.actions.some((a) => a.id === "listen");
  const [reading, setReading] = useState<"starting" | "playing" | null>(null);
  const stopReading = useRef<(() => void) | null>(null);
  useEffect(() => () => stopReading.current?.(), []);
  async function listen() {
    if (reading) { stopReading.current?.(); stopReading.current = null; setReading(null); return; }
    setReading("starting");
    stopReading.current = await readAloud(withoutLinks(item.body), () => { stopReading.current = null; setReading(null); });
    setReading((r) => (r ? "playing" : r));
  }
  // Opened from a push's "Approve in SirisOS" (7.3): show it and ask for the
  // PIN straight away. Nothing is sent until the PIN is entered.
  useEffect(() => {
    if (!focused) return;
    row.current?.scrollIntoView?.({ block: "center" });
    if (item.actions.some((a) => a.id === "approve")) setNeedsPin("approve");
  }, [focused, item.actions]);

  async function go(action: string, withPin?: string, body?: string) {
    setBusy(true);
    setError(null);
    try {
      const answer = await onAct(item, action, withPin, body);
      // 12.13: Ask SirisAI opens a chat about it; a fix that didn't work says what it tried.
      const fix = fixOf(answer);
      if (fix?.ask && action === "ask") {
        setBusy(false);
        setAsking(null);
        navigate(`/assistant?q=${encodeURIComponent(fix.ask)}`);
        return;
      }
      if (fix && !fix.fixed) {
        setNote(fix.message || "That didn't fix it.");
        setAskQ(fix.ask ?? null);
        setBusy(false);
        setAsking(null);
        return;
      }
      const still = pending(answer);
      if (still) {
        setNote(still);
        setBusy(false);
        setAsking(null);
        setNeedsPin(null);
        setNaming(false);
      }
    } catch (e) {
      const message = e instanceof Error ? e.message : String(e);
      if (message.includes("pin_required")) {
        setNeedsPin(action);
      } else if (withPin && /wrong pin|too many wrong pins/i.test(message)) {
        setNeedsPin(action);
        setError(message.replace(/^SirisAI: /, ""));
      } else {
        setNeedsPin(null);
        setError(message);
      }
      setPin("");
      setBusy(false);
      setAsking(null);
    }
  }

  return (
    <li ref={row} className={`inbox-row inbox-row--${item.severity}${focused ? " inbox-row--focused" : ""}`} aria-label={item.title}>
      <SeenMark k={`inbox:${item.id}`} />
      <Icon className="inbox-row__icon" aria-hidden="true" />
      <div className="inbox-row__text">
        <div className="inbox-row__title">{item.title}</div>
        {item.body && !listens && <div className="inbox-row__body"><Linked text={item.body} /></div>}
        <div className="inbox-row__meta">
          {item.app}
          {item.source && item.source !== item.app && item.source !== "hub" ? ` · ${item.source}` : ""}
          {link.href && (
            <a href={link.href} target="_blank" rel="noreferrer" className="inbox-row__open">
              Open <ArrowUpRight size={12} aria-hidden="true" />
            </a>
          )}
          {link.to && <Link to={link.to} className="inbox-row__open">Open</Link>}
        </div>
        {error && <div className="inbox-row__error" role="alert">{error}</div>}
        {note && !error && <div className="inbox-row__meta inbox-row__note" role="status">{note}</div>}
        {needsPin ? (
          <form className="inbox-row__actions" aria-label="Approval PIN" onSubmit={(e) => { e.preventDefault(); if (pin) go(needsPin, pin); }}>
            <span className="inbox-row__ask">This needs your SirisAI approval PIN.</span>
            <input className="field inbox-row__pin" type="password" inputMode="numeric" autoComplete="off" autoFocus maxLength={32}
              value={pin} onChange={(e) => setPin(e.target.value)} aria-label="Approval PIN" placeholder="PIN" />
            <button type="submit" className="button button--small button--primary" disabled={busy || !pin}>{item.actions.find((a) => a.id === needsPin)?.label ?? "Approve"}</button>
            <button type="button" className="button button--small" disabled={busy} onClick={() => { setNeedsPin(null); setPin(""); setError(null); }}>Cancel</button>
          </form>
        ) : naming ? (
          <form className="inbox-row__actions" aria-label="Name this device" onSubmit={(e) => { e.preventDefault(); if (name.trim()) go("name", undefined, name.trim()); }}>
            <input className="field inbox-row__name" autoFocus autoComplete="off" autoCapitalize="words" enterKeyHint="done" maxLength={80} value={name}
              onChange={(e) => setName(e.target.value)} aria-label="Name" placeholder="Such as Lounge TV" />
            <button type="submit" className="button button--small button--primary" disabled={busy || !name.trim()}>{busy ? "Saving…" : "Save to UniFi"}</button>
            <button type="button" className="button button--small" disabled={busy} onClick={() => { setNaming(false); setError(null); }}>Cancel</button>
          </form>
        ) : asking ? (
          <div className="inbox-row__actions" role="group" aria-label="Confirm">
            <span className="inbox-row__ask">{asking.confirm}</span>
            <button type="button" className={`button button--small button--${asking.style}`} disabled={busy} onClick={() => go(asking.id)}>Yes</button>
            <button type="button" className="button button--small" disabled={busy} onClick={() => setAsking(null)}>Cancel</button>
          </div>
        ) : (
          <div className="inbox-row__actions">
            {item.actions.map((a) => (
              a.id === "listen" ? (
                <button key={a.id} type="button" className={`button button--small button--${a.style}`} disabled={busy || reading === "starting"}
                  onClick={listen} aria-pressed={reading === "playing"}>
                  {reading === "starting" ? "Getting it ready…" : reading === "playing" ? "Stop" : a.label}
                </button>
              ) : (
              <button key={a.id} type="button" className={`button button--small button--${a.style}`} disabled={busy}
                onClick={() => (asksName(item, a.id) ? setNaming(true) : a.confirm ? setAsking(a) : go(a.id))}>
                {a.label}
              </button>
              )
            ))}
            {askQ && !item.actions.some((a) => a.id === "ask") && (
              <button type="button" className="button button--small button--primary" onClick={() => navigate(`/assistant?q=${encodeURIComponent(askQ)}`)}>Ask SirisAI</button>
            )}
            {!replying && (
              <button type="button" className="button button--small button--quiet" onClick={() => setReplying(true)} aria-label={`Reply to SirisAI about ${item.title}`}>Reply</button>
            )}
            {!item.actions.some((a) => a.id === "acknowledge" || a.id === "decline") && (
              <button type="button" className="button button--small button--quiet" disabled={busy} onClick={() => go("dismiss")} aria-label={`Dismiss ${item.title}`}>
                Dismiss
              </button>
            )}
          </div>
        )}
        {replying && <CardReply item={item} onReply={(text) => answered(item.id, text)} />}
      </div>
    </li>
  );
}

/** SirisAI checking itself (11.10): its self-test and after-update notices. They're worth a look but rarely need you
 * this minute, and on Home three of them pushed everything else out of "Needs you". An urgent one is never folded. */
export function isUpkeep(item: InboxItem): boolean {
  return item.severity !== "urgent" && item.origin === "sirisai" && /^(upkeep|self.?test|release.?check)$/i.test(item.source || "");
}

/** Home's "Needs you" section: the top few items, linking to the full inbox. 11.10: SirisAI's own upkeep notices are
 * one line at the end, opened with a tap, with "Got it" for all of them. */
export function InboxPanel({ limit = 4 }: { limit?: number }) {
  const { items: all, counts, act, loaded, fixed } = useInbox();
  const [openUpkeep, setOpenUpkeep] = useState(false);
  const [clearing, setClearing] = useState(false);
  const [more, setMore] = useState(false);
  if (!loaded || (all.length === 0 && !fixed)) return null;
  const upkeep = all.filter(isUpkeep);
  const items = all.filter((i) => !isUpkeep(i));
  const gotAll = async () => {
    setClearing(true);
    try {
      for (const item of upkeep) {
        const ok = item.actions.find((a) => /^(acknowledge|dismiss|got.?it)$/i.test(a.id) || /got it/i.test(a.label));
        if (ok) await act(item, ok.id);
      }
    } finally { setClearing(false); }
  };
  return (
    <Glass as="section" className="inbox-panel" aria-label="Needs you">
      <header className="widget__head">
        <InboxIcon aria-hidden="true" />
        <span>Needs you</span>
        {counts.urgent > 0 && <span className="badge badge--urgent">{counts.urgent} urgent</span>}
        <Link to="/inbox" className="widget__more">Inbox</Link>
      </header>
      {fixed && <p className="tone-good inbox-fixed" role="status">{fixed}</p>}
      <ul className="inbox-list">
        {capped(items, more, limit).shown.map((item) => <InboxRow key={item.id} item={item} onAct={act} />)}
      </ul>
      <ShowMoreToggle open={more} hidden={capped(items, more, limit).hidden} onToggle={() => setMore(!more)} />
      {upkeep.length > 0 && (
        <div className="inbox-upkeep">
          <button type="button" className="inbox-upkeep__head" aria-expanded={openUpkeep} onClick={() => setOpenUpkeep(!openUpkeep)}>
            <span>SirisAI upkeep: {upkeep.length} thing{upkeep.length === 1 ? "" : "s"} it noticed about itself</span>
            <span className="muted">{openUpkeep ? "Hide" : "Show"}</span>
          </button>
          {openUpkeep && <List className="inbox-list">{upkeep.map((item) => <InboxRow key={item.id} item={item} onAct={act} />)}</List>}
          <button type="button" className="chip chip--button" disabled={clearing} onClick={gotAll}>{clearing ? "Clearing…" : "Got it, all of them"}</button>
        </div>
      )}
    </Glass>
  );
}

/** The menu badge: how many open items, red when any is urgent. */
export function InboxBadge() {
  const { counts } = useInbox();
  if (!counts.open) return null;
  return <span className={`badge ${counts.urgent ? "badge--urgent" : ""}`} aria-label={`${counts.open} in the inbox`}>{counts.open}</span>;
}

export function InboxScreen() {
  const { items, act, loaded, connected, fixed, error } = useInbox();
  const [params] = useSearchParams();
  const focus = params.get("focus");
  const { hash } = useLocation();
  const settings = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (hash === "#settings" && loaded) settings.current?.scrollIntoView?.({ block: "start" });  // Settings in the menu
  }, [hash, loaded]);
  useEffect(() => {
    document.title = "Inbox · SirisOS";
  }, []);
  return (
    <>
      <header className="page-head">
        <div>
          <p className="page-head__eyebrow">{connected ? "Live" : loaded ? "Reconnecting…" : "Connecting…"}</p>
          <h1 className="page-head__title">Inbox</h1>
        </div>
      </header>
      {fixed && <p className="tone-good inbox-fixed" role="status" style={{ marginTop: 12 }}>{fixed}</p>}
      {error && items.length === 0 ? <NotLoaded res={{ error }} what="your inbox (it keeps trying)" /> : loaded && items.length === 0 ? (
        <Glass className="widget empty-state">
          <CheckCircle2 aria-hidden="true" />
          <p>Nothing needs you right now.</p>
        </Glass>
      ) : (
        <Glass as="section" className="inbox-panel" aria-label="Inbox">
          <List className="inbox-list" startOpen={!!focus}>
            {items.map((item) => <InboxRow key={item.id} item={item} onAct={act} focused={item.id === focus} />)}
          </List>
        </Glass>
      )}
      {loaded && focus && !items.some((i) => i.id === focus) && (
        <p className="muted" role="status" style={{ margin: "12px 6px 0" }}>That approval has already been answered or has expired.</p>
      )}
      <div ref={settings} style={{ marginTop: 18, scrollMarginTop: 90 }}>
        <NotificationSettings />
      </div>
    </>
  );
}
