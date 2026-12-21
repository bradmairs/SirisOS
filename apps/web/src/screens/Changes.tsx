import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { History, Minus, Pencil, Plus, Undo2 } from "lucide-react";
import { useResource } from "../api/resource";
import { upkeep, type Save } from "../api/upkeep";
import { Glass } from "../components/Glass";
import { PageHead } from "../components/PageHead";
import { say } from "../components/Undo";

/** 12.64: every change to your lists in the last 30 days, and undo. */

const ICON = { added: Plus, removed: Minus, changed: Pencil };
const BY: [string, string][] = [["", "Everyone"], ["me", "Me"], ["SirisAI", "SirisAI"], ["SirisOS", "SirisOS itself"]];

const day = (iso: string) => new Date(iso).toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" });
const clock = (iso: string) => new Date(iso).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });

export function ChangesScreen() {
  useEffect(() => { document.title = "Changes · SirisOS"; }, []);
  const [area, setArea] = useState("");
  const [by, setBy] = useState("me");
  const [typed, setTyped] = useState("");
  const [q, setQ] = useState("");
  const [older, setOlder] = useState<{ saves: Save[]; more: string | null } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  useEffect(() => { const t = window.setTimeout(() => setQ(typed.trim()), 300); return () => window.clearTimeout(t); }, [typed]);
  useEffect(() => setOlder(null), [area, by, q]);
  const { data, error, reload } = useResource(`changes:${area}|${by}|${q}`, () => upkeep.changes({ area, by, q }), { staleMs: 0, persist: false });

  const saves = [...(data?.saves ?? []), ...(older?.saves ?? [])];
  const more = older ? older.more : data?.more ?? null;
  const days = saves.reduce<{ day: string; saves: Save[] }[]>((out, s) => {
    const d = day(s.at);
    if (out.length && out[out.length - 1].day === d) out[out.length - 1].saves.push(s);
    else out.push({ day: d, saves: [s] });
    return out;
  }, []);

  async function undo(id: string) {
    setBusy(id);
    try {
      say(`${(await upkeep.undo(id)).text}.`, true);
      setOlder(null);
      await reload(true);
    } catch (e) {
      say(e instanceof Error ? e.message : "That couldn't be undone.");
    } finally {
      setBusy(null);
    }
  }

  return (
    <>
      <PageHead eyebrow="The last 30 days" title="Changes" back="/status" />
      <div className="stack" style={{ marginTop: 16 }}>
        <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Find a change">
          <input className="field" type="search" placeholder="Search changes" aria-label="Search changes" value={typed} onChange={(e) => setTyped(e.target.value)} />
          <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
            <select className="field field--small" aria-label="Which list" value={area} onChange={(e) => setArea(e.target.value)}>
              <option value="">Every list</option>
              {[...new Set([...(data?.areas ?? []), ...(area ? [area] : [])])].map((a) => <option key={a} value={a}>{a}</option>)}
            </select>
            <select className="field field--small" aria-label="Changed by" value={by} onChange={(e) => setBy(e.target.value)}>
              {BY.map(([v, label]) => <option key={v} value={v}>{label}</option>)}
            </select>
          </div>
        </Glass>
        {error && !data && <div className="error-banner" role="alert">{error}</div>}
        {data && saves.length === 0 && (
          <Glass as="section" className="widget" style={{ minHeight: 0 }}>
            <p className="muted" style={{ margin: 0 }}>{q || area || by !== "me" ? "Nothing matches." : "Nothing yet. Changes are kept from this version on."}</p>
          </Glass>
        )}
        {days.map((d) => (
          <Glass key={d.day} as="section" className="widget" style={{ minHeight: 0 }} aria-label={d.day}>
            <header className="widget__head"><History aria-hidden="true" /><span>{d.day}</span></header>
            <ul className="items">
              {d.saves.map((s) => (
                <li key={s.id} className="change">
                  <div className="change__head">
                    <span className="muted"><Link to={s.url}>{s.area}</Link> · {clock(s.at)}{s.who === "you" ? "" : ` · ${s.who}`}</span>
                    {s.undoable
                      ? <button type="button" className="chip chip--button" disabled={busy !== null} onClick={() => undo(s.id)} aria-label={`Undo ${s.total === 1 ? s.changes[0]?.label : `these ${s.total} changes`}`}>
                          <Undo2 size={13} aria-hidden="true" /> {busy === s.id ? "Undoing…" : s.total > 1 ? "Undo all" : "Undo"}</button>
                      : <span className="muted" style={{ fontSize: 13 }}>Undone</span>}
                  </div>
                  {s.changes.map((c) => {
                    const Icon = ICON[c.action];
                    return (
                      <div key={c.id} className={c.undone ? "change__row change__row--undone" : "change__row"}>
                        <Icon size={14} aria-label={c.action} />
                        <span className="item__text">
                          <span className="item__title">{c.label}</span>
                          {c.detail.map((line) => <span key={line} className="item__subtitle">{line}</span>)}
                        </span>
                        {s.total > 1 && !c.undone && (
                          <button type="button" className="icon-link" disabled={busy !== null} aria-label={`Undo ${c.label}`} onClick={() => undo(c.id)}><Undo2 size={14} aria-hidden="true" /></button>
                        )}
                      </div>
                    );
                  })}
                  {s.total > s.changes.length && <p className="muted" style={{ margin: 0, fontSize: 13 }}>and {s.total - s.changes.length} more</p>}
                </li>
              ))}
            </ul>
          </Glass>
        ))}
        {more && <button type="button" className="button" onClick={async () => { const n = await upkeep.changes({ area, by, q }, more); setOlder({ saves: [...(older?.saves ?? []), ...n.saves], more: n.more }); }}>Show older</button>}
      </div>
    </>
  );
}
