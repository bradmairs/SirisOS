import { useState } from "react";
import { Link } from "react-router-dom";
import { Archive } from "lucide-react";
import { features, type FeatureChoice, type FeatureUse, type UnusedFeature } from "../api/features";
import { refreshResource, useResource } from "../api/resource";
import { Glass } from "./Glass";

const day = (iso: string) => new Date(`${iso}T12:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });

export function unusedLine(f: UnusedFeature): string {
  const months = Math.floor(f.idle_days / 30);
  const where = f.kind === "sub" && f.section ? ` on ${f.section}` : "";
  return f.last_used ? `${f.label}${where}: last used ${day(f.last_used)}, ${months} months ago.`
    : `${f.label}${where}: not used since SirisOS started counting on ${day(f.first_seen)}.`;
}

export function UnusedButtons({ f, onDone }: { f: UnusedFeature; onDone: (text: string) => void }) {
  const [busy, setBusy] = useState(false);
  const go = async (choice: FeatureChoice) => {
    setBusy(true);
    try { const out = await features.decide(f.id, choice); onDone(out.text); refreshResource("features"); }
    catch (e) { onDone(e instanceof Error ? e.message : "That didn't work."); }
    finally { setBusy(false); }
  };
  const what = f.kind === "section" ? "the menu" : "its page";
  return (
    <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
      <button type="button" className="button button--small" disabled={busy} onClick={() => go("keep")}>Keep it</button>
      <button type="button" className="button button--small button--primary" disabled={busy} onClick={() => go("remove")} title={`Takes it off ${what}; Bring back undoes it`}>Remove it</button>
      <button type="button" className="chip chip--button" disabled={busy} onClick={() => go("later")}>Not now</button>
    </div>
  );
}

/** 12.19: on Home, one section or card you haven't used in three months, longest-unused first. */
export function UnusedCard() {
  const res = useResource<FeatureUse>("features", () => features.get(), { staleMs: 30 * 60_000, persist: true });
  const [msg, setMsg] = useState<string | null>(null);
  const due = res.data?.due ?? [];
  if (!due.length && !msg) return null;
  const f = due[0];
  return (
    <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Not used in three months">
      <header className="widget__head"><Archive aria-hidden="true" /><span>Not used in three months</span>
        {due.length > 1 && <Link to="/sections" className="widget__source">{due.length - 1} more</Link>}</header>
      {msg && <p className="muted" role="status" style={{ margin: 0, fontSize: 13 }}>{msg}</p>}
      {f && (
        <>
          <p style={{ margin: 0 }}>{unusedLine(f)} Keep it, or remove it from {f.kind === "section" ? "the menu" : "its page"}?</p>
          <UnusedButtons key={f.id} f={f} onDone={setMsg} />
          <p className="muted" style={{ margin: 0, fontSize: 12 }}>Removing hides it and turns off notifications only it sends. Nothing is deleted: <Link to="/sections">Sections you use</Link> brings it back.</p>
        </>
      )}
    </Glass>
  );
}
