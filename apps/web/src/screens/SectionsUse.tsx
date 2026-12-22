import { List } from "../components/List";
import { useEffect, useState } from "react";
import { BarChart3, Eye, EyeOff, Wrench } from "lucide-react";
import { useResource } from "../api/resource";
import { usage as homeUsage, type Usage } from "../api/assist";
import { SECTIONS } from "../components/Sections";
import { NotLoaded } from "../components/NotLoaded";
import { Glass } from "../components/Glass";
import { PageHead } from "../components/PageHead";
import { Archive, Undo2 } from "lucide-react";
import { features, type FeaturePart, type FeatureUse } from "../api/features";
import { refreshResource } from "../api/resource";
import { UnusedButtons, unusedLine } from "../components/UnusedCard";

const longDay = (iso: string) => new Date(`${iso}T12:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });

/** 12.19: everything not used in three months, with the same choices as Home, and what you've removed. */
function Unused() {
  const res = useResource<FeatureUse>("features", () => features.get(), { staleMs: 60_000, persist: true });
  const [msg, setMsg] = useState<string | null>(null);
  const d = res.data;
  if (!d) return null;
  const restore = async (id: string) => {
    try { setMsg((await features.decide(id, "restore")).text); refreshResource("features"); } catch (e) { setMsg(e instanceof Error ? e.message : "That didn't work."); }
  };
  return (
    <>
      <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Not used in three months">
        <header className="widget__head"><Archive aria-hidden="true" /><span>Not used, or hardly used</span></header>
        {msg && <p className="muted" role="status" style={{ margin: 0, fontSize: 13 }}>{msg}</p>}
        {d.due.length ? (
          <List className="everyday-list">
            {d.due.map((f) => (
              <li key={f.id} className="everyday-row">
                <span className="everyday-row__main">{unusedLine(f)}</span>
                <UnusedButtons f={f} onDone={setMsg} />
              </li>
            ))}
          </List>
        ) : <p className="muted" style={{ margin: 0, fontSize: 14 }}>Nothing. {d.counting_since ? `SirisOS has been counting since ${longDay(d.counting_since)}; ` : ""}a section, card, tab or tool shows here once it's gone three months unused, or used on only a few of those days.</p>}
      </Glass>
      {d.removed.length > 0 && (
        <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Removed">
          <header className="widget__head"><Undo2 aria-hidden="true" /><span>Removed</span></header>
          <List className="everyday-list">
            {d.removed.map((f) => (
              <li key={f.id} className="everyday-row">
                <span className="everyday-row__main">{f.label}{f.kind !== "section" && f.section ? <span className="muted"> on {f.section}</span> : null}
                  {f.removed_on && <span className="item__subtitle" style={{ display: "block" }}>removed {longDay(f.removed_on)}</span>}</span>
                <button type="button" className="chip chip--button" onClick={() => void restore(f.id)}>Bring back</button>
              </li>
            ))}
          </List>
        </Glass>
      )}
    </>
  );
}

/** 12.67: how many days in three months each tool, tab and page inside a section was used, least first, and a way to remove one now. */
function Parts() {
  const res = useResource<{ parts: FeaturePart[]; unused_days: number }>("features:parts", () => features.parts(), { staleMs: 60_000 });
  const [kind, setKind] = useState<"tool" | "tab">("tool");
  const [most, setMost] = useState(false);
  const [asking, setAsking] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const all = (Array.isArray(res.data?.parts) ? res.data!.parts : []).filter((p) => (p.kind === "tool") === (kind === "tool"));
  if (!res.data) return null;
  const rows = most ? [...all].reverse() : all;
  const often = (p: FeaturePart) => (p.days_used ? `${p.days_used} day${p.days_used === 1 ? "" : "s"}` : "not used");
  const remove = async (p: FeaturePart) => {
    try { setMsg((await features.decide(p.id, "remove")).text); refreshResource("features"); void res.reload(true); } catch (e) { setMsg(e instanceof Error ? e.message : "That didn't work."); }
    setAsking(null);
  };
  return (
    <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="How much you use each tool">
      <header className="widget__head"><Wrench aria-hidden="true" /><span>How much you use each tool</span></header>
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        {([["tool", "Tools"], ["tab", "Tabs and pages"]] as const).map(([k, l]) => <button key={k} type="button" className={`chip chip--button ${kind === k ? "chip--active" : ""}`} aria-pressed={kind === k} onClick={() => setKind(k)}>{l}</button>)}
        <button type="button" className="chip chip--button" onClick={() => setMost(!most)}>{most ? "Most used first" : "Least used first"}</button>
      </div>
      {msg && <p className="muted" role="status" style={{ margin: 0, fontSize: 13 }}>{msg}</p>}
      {rows.length === 0 && <p className="muted" style={{ margin: 0, fontSize: 14 }}>Nothing counted yet. Tabs and pages show here once you've opened their section.</p>}
      <List className="items items--wrap">
        {rows.map((p) => (
          <li key={p.id} className="item" style={{ flexWrap: "wrap" }}>
            <span className="item__text">
              <span className="item__title">{p.label} <span className="muted">· {often(p)}</span></span>
              <span className="item__subtitle">{[p.section, p.last_used ? `last ${longDay(p.last_used)}` : "", (p.counted_days ?? 0) < res.data!.unused_days ? (p.counted_days ? `counting for ${p.counted_days} day${p.counted_days === 1 ? "" : "s"}` : "counting from today") : "over three months"].filter(Boolean).join(" · ")}</span>
            </span>
            {asking === p.id ? (
              <span className="row" style={{ gap: 6 }}>
                <button type="button" className="button button--small button--primary" onClick={() => void remove(p)}>Remove it</button>
                <button type="button" className="button button--small" onClick={() => setAsking(null)}>Cancel</button>
              </span>
            ) : <button type="button" className="chip chip--button" aria-label={`Remove ${p.label}`} onClick={() => setAsking(p.id)}>Remove</button>}
          </li>
        ))}
      </List>
      <p className="muted" style={{ margin: 0, fontSize: 12 }}>A tool counts only on a day you really use it, on any device: saving the wrap-up, not just seeing it. Removing hides it and turns off its notifications. Nothing is deleted.</p>
    </Glass>
  );
}

const day = (iso: string) => new Date(`${iso}T12:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" });

/** Sections you use (11.11): how many days in the last four weeks you opened each section and its tabs, and a switch
 * to take one out of the side menu. Hidden ones are still in search, and their addresses still work. */
export function SectionsUseScreen() {
  const res = useResource<Usage>("home:usage", () => homeUsage.get(), { staleMs: 60_000, persist: true });
  const [msg, setMsg] = useState<string | null>(null);
  useEffect(() => { document.title = "Sections you use · SirisOS"; }, []);
  const u = res.data;
  const opened = u?.sections ?? {};
  const hidden = new Set(u?.menu_hidden ?? []);
  const rows = SECTIONS.flatMap((g) => g.sections).filter((s) => s.id !== "home").map((s) => {
    const tabs = s.tabs.map((t) => ({ ...t, days: opened[t.to] ?? 0 }));
    return { ...s, tabs, days: Math.max(0, ...tabs.map((t) => t.days)) };
  }).sort((a, b) => b.days - a.days);
  const since = u?.counting_since;
  const young = !since || (Date.now() - new Date(`${since}T12:00:00`).getTime()) / 86_400_000 < 21;
  const counted = since ? Math.max(1, Math.round((Date.now() - new Date(`${since}T12:00:00`).getTime()) / 86_400_000)) : 0;
  const toggle = async (id: string) => {
    if (!u) { setMsg(`Your sections haven't loaded${res.error ? `: ${res.error}` : " yet"}`); return; }  // 12.67.5: it saves the whole list
    setMsg(null);
    const next = hidden.has(id) ? [...hidden].filter((x) => x !== id) : [...hidden, id];
    try { res.mutate?.(await homeUsage.setMenuHidden(next)); } catch (e) { setMsg(e instanceof Error ? e.message : "Couldn't save that."); }
  };
  if (!u && res.error) return (  // 12.67.5: not "not opened" when it's only not loaded
    <>
      <PageHead eyebrow="Last four weeks" title="Sections you use" />
      <div className="stack" style={{ marginTop: 16 }}><NotLoaded res={res} what="how much you use each section" /></div>
    </>
  );
  return (
    <>
      <PageHead eyebrow={since ? `Counting since ${day(since)}` : "Counting from now"} title="Sections you use" />
      <div className="stack" style={{ marginTop: 16 }}>
        <Unused />
        {young && <p className="muted" style={{ margin: 0, fontSize: 13 }}>
          {since ? `Only ${counted} day${counted === 1 ? "" : "s"} counted so far` : "Nothing counted yet"}: about a month gives a fair picture before hiding much.</p>}
        <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Sections">
          <header className="widget__head"><BarChart3 aria-hidden="true" /><span>Days opened, last four weeks</span></header>
          <List className="items">
            {rows.map((s) => (
              <li key={s.id} className={`item sections-use${hidden.has(s.id) ? " sections-use--hidden" : ""}`}>
                <s.Icon size={18} aria-hidden="true" className={s.days ? "" : "muted"} />
                <span className="item__text">
                  <span className="item__title">{s.label} <span className="muted">· {s.days ? `${s.days} day${s.days === 1 ? "" : "s"}` : "not opened"}</span></span>
                  {s.tabs.length > 1 && <span className="item__subtitle">{s.tabs.map((t) => `${t.label} ${t.days}`).join(" · ")}</span>}
                  <span className="sections-use__bar" aria-hidden="true"><span style={{ width: `${Math.min(100, (s.days / 28) * 100)}%` }} /></span>
                </span>
                <button type="button" className="chip chip--button" aria-pressed={!hidden.has(s.id)} onClick={() => void toggle(s.id)}
                  aria-label={`${hidden.has(s.id) ? "Show" : "Hide"} ${s.label} in the menu`}>
                  {hidden.has(s.id) ? <><EyeOff size={12} aria-hidden="true" /> Hidden</> : <><Eye size={12} aria-hidden="true" /> In menu</>}</button>
              </li>
            ))}
          </List>
          <p className="muted" style={{ margin: 0, fontSize: 12 }}>A hidden section is still in search, its address still works, and it shows in the menu while you're in it.</p>
          {msg && <p className="tone-warning" role="status" style={{ margin: 0, fontSize: 13 }}>{msg}</p>}
        </Glass>
        <Parts />
      </div>
    </>
  );
}
