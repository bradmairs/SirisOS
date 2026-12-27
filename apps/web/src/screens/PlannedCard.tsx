import { useState } from "react";
import { CalendarClock, Clock, Hourglass, Repeat, X } from "lucide-react";
import { assistant, type Planned } from "../api/hub";
import { useResource } from "../api/resource";
import { Glass } from "../components/Glass";
import { List } from "../components/List";
import { undoable } from "../components/Undo";
import { without } from "../components/RowDelete";

/** 12.94.0: everything SirisAI has been asked to do: once at a time, once when something happens, and every time. An
 *  older SirisAI has no list, and then there's no card. */
const KINDS: Record<Planned["kind"], { label: string; Icon: typeof Clock }> = {
  once: { label: "Once", Icon: Clock }, when: { label: "When it happens", Icon: Hourglass }, every: { label: "Every time", Icon: Repeat },
};
const WRAP = { whiteSpace: "normal", overflow: "visible" } as const;  // the end says when
const day = (iso: string) => new Date(iso).toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "short" });
const ran = (iso: string) => new Date(iso).toLocaleString(undefined, { weekday: "short", hour: "numeric", minute: "2-digit" });

const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

function under(p: Planned): string {
  if (p.kind === "every") return p.broken ? "Not working: something in it was renamed or removed" : p.when ? `${cap(p.when)}, then as usual` /* NEXT_VERSION: "skipping tomorrow" */ : !p.on ? "Paused" : p.last_ran ? `Last ran ${ran(p.last_ran)}` : "In Home Assistant";
  const when = p.when ? cap(p.when) : "";
  return p.kind === "when" && p.until ? `${when} · waits until ${day(p.until)}` : when;
}

export function PlannedCard() {
  const res = useResource("sirisai:planned", () => assistant.planned(), { staleMs: 15_000, refreshMs: 60_000 });
  const [gone, setGone] = useState<Set<string | number>>(new Set());
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  if (!res.data?.planned) return null;
  const rows = without(res.data.planned, gone, (p) => p.id);
  const pause = async (p: Planned) => {
    setBusy(p.id); setError(null);
    try { res.mutate(await assistant.pausePlanned(p.id, !p.on)); } catch (e) { setError(e instanceof Error ? e.message : "Couldn't change it."); } finally { setBusy(null); }
  };
  const back = (id: string) => setGone((g) => new Set([...g].filter((x) => x !== id)));
  return (
    <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="What SirisAI will do">
      <header className="widget__head"><CalendarClock aria-hidden="true" /><span>What SirisAI will do</span>{rows.length > 0 && <span className="widget__source">{rows.length}</span>}</header>
      {rows.length === 0 && <p className="muted" style={{ margin: 0, fontSize: 14 }}>Nothing's planned. Tell SirisAI something like "turn the heater off at 10", "when I get home turn on the lights" or "every night at 11 turn off the lounge lights".</p>}
      {(["once", "when", "every"] as const).map((kind) => {
        const mine = rows.filter((p) => p.kind === kind);
        const { label, Icon } = KINDS[kind];
        return mine.length > 0 && (
          <div key={kind} className="stack" style={{ gap: 4 }}>
            <span className="muted" style={{ fontSize: 13, fontWeight: 600 }}>{label}</span>
            <List className="items">
              {mine.map((p) => (
                <li key={p.id} className="item">
                  <Icon size={15} className={p.broken ? "tone-warning" : p.on ? "tone-good" : "muted"} aria-hidden="true" />
                  <span className="item__text"><span className="item__title" style={WRAP}>{p.what}</span><span className="item__subtitle" style={WRAP}>{under(p)}</span></span>
                  {kind === "every" && !p.broken && (
                    <button type="button" role="switch" aria-checked={p.on} aria-label={`Run: ${p.what}`} disabled={busy === p.id} className={`toggle ${p.on ? "toggle--on" : ""}`} onClick={() => void pause(p)}><span className="toggle__knob" aria-hidden="true" /></button>
                  )}
                  <button type="button" className="icon-link" aria-label={`Cancel: ${p.what}`}
                    onClick={() => undoable({ text: `Cancelled: ${p.what}`, hide: () => setGone((g) => new Set(g).add(p.id)), restore: () => back(p.id),
                      run: async () => res.mutate(await assistant.removePlanned(p.id)) })}><X size={15} aria-hidden="true" /></button>
                </li>
              ))}
            </List>
          </div>
        );
      })}
      {error && <p className="tone-critical" role="alert" style={{ margin: 0, fontSize: 13 }}>{error}</p>}
    </Glass>
  );
}
