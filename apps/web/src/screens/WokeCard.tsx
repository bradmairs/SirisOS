import { useState } from "react";
import { AlarmClock } from "lucide-react";
import { health, type Woke, type WokeKind } from "../api/health";
import { useResource } from "../api/resource";
import { Glass } from "../components/Glass";
import { Sheet } from "../components/Sheet";

/** What woke you: each time you woke, against what the bedroom's sensors in Home Assistant were doing just before. */

const KINDS: [WokeKind, string, number][] = [["temperature", "Temperature", 1], ["noise", "Noise", 5], ["movement", "Movement", 5]];
const said = (e: unknown) => (e instanceof Error ? e.message : "Couldn't save.");
const clock = (at: string) => { const [h, m] = at.slice(-5).split(":").map(Number); return `${h % 12 || 12}:${String(m).padStart(2, "0")}${h < 12 ? "am" : "pm"}`; };
const night = (iso: string) => new Date(`${iso}T12:00:00`).toLocaleDateString(undefined, { weekday: "long" });

export function WokeCard() {
  const res = useResource<Woke>("health:woke", () => health.woke(), { staleMs: 30 * 60_000, persist: true });
  const [picking, setPicking] = useState(false);
  const w = res.data;
  if (!w?.available || w.guest_mode || !w.sensors) return null;
  const none = KINDS.every(([k]) => !w.sensors![k].length);
  const likely = (w.causes ?? []).filter((c) => c.likely);
  const other = (w.causes ?? []).filter((c) => !c.likely);
  const last = w.recent?.find((n) => n.wakes.length > 0);
  return (
    <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="What woke you">
      <header className="widget__head"><AlarmClock aria-hidden="true" /><span>What woke you</span>
        <button type="button" className="widget__source icon-link" onClick={() => setPicking(true)}>Sensors</button></header>
      {none ? <p className="muted" style={{ margin: 0 }}>Choose your bedroom's sensors, and each time you wake is checked against its temperature, noise and movement.</p>
        : w.text && <p style={{ margin: 0 }}>{w.text}</p>}
      {!none && likely.length > 0 && <ul style={{ margin: 0, paddingLeft: 18 }}>{likely.map((c) => <li key={c.kind}>{c.text}</li>)}</ul>}
      {!none && other.length > 0 && <p className="muted" style={{ margin: 0, fontSize: 13 }}>{other.map((c) => c.text).join(" ")}</p>}
      {!none && last && (
        <>
          <p className="muted" style={{ margin: 0, fontSize: 14 }}>The night before {night(last.day)}:</p>
          <ul className="items">
            {last.wakes.slice(0, 5).map((x) => (
              <li key={x.at} className="item"><span className="item__text"><span className="item__title">{clock(x.at)}, for {Math.round(x.minutes)} min</span>
                <span className="item__subtitle">{[x.temperature != null ? `${x.temperature}°` : null, x.noise == null ? null : x.noise ? "a noise just before" : "quiet", x.movement == null ? null : x.movement ? "movement just before" : "no movement"].filter(Boolean).join(" · ") || "No readings"}</span></span></li>
            ))}
          </ul>
        </>
      )}
      {!none && (w.causes?.length ?? 0) > 0 && <p className="muted" style={{ margin: 0, fontSize: 13 }}>From {w.wakeups} wake-ups over {w.nights} nights. A pattern, not proof.</p>}
      {picking && <Pick w={w} onClose={() => setPicking(false)} onSaved={(d) => { res.mutate(d); setPicking(false); }} />}
    </Glass>
  );
}

function Pick({ w, onClose, onSaved }: { w: Woke; onClose: () => void; onSaved: (d: Woke) => void }) {
  const [got, setGot] = useState(w.sensors!);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const toggle = (kind: WokeKind, id: string, most: number) => setGot((was) => {
    const on = was[kind].includes(id);
    return { ...was, [kind]: on ? was[kind].filter((x) => x !== id) : most === 1 ? [id] : [...was[kind], id].slice(-most) };
  });
  const save = async () => { setBusy(true); try { onSaved(await health.setWokeSensors(got)); } catch (e) { setError(said(e)); setBusy(false); } };
  return (
    <Sheet label="Bedroom sensors" onClose={onClose}>
      <div className="stack" style={{ gap: 14 }}>
        <h2 className="sheet__title">Bedroom sensors</h2>
        <p className="muted" style={{ margin: 0, fontSize: 14 }}>From Home Assistant.{w.chosen ? "" : " These were picked by their names, so check they're right."}</p>
        {KINDS.map(([kind, label, most]) => {
          const list = w.choices?.[kind] ?? [];
          return (
            <fieldset key={kind} style={{ border: 0, margin: 0, padding: 0 }}><legend className="career-app__label">{label}</legend>
              {list.length === 0 && <p className="muted" style={{ margin: 0, fontSize: 14 }}>Home Assistant has none.</p>}
              <div className="stack" style={{ gap: 6, maxHeight: 190, overflowY: "auto" }}>
                {list.map((s) => <label key={s.id} className="row" style={{ gap: 8, fontSize: 14 }}><input type="checkbox" checked={got[kind].includes(s.id)} onChange={() => toggle(kind, s.id, most)} /> {s.name}</label>)}</div>
            </fieldset>
          );
        })}
        {error && <p className="tone-critical" role="alert" style={{ margin: 0 }}>{error}</p>}
        <div className="row" style={{ justifyContent: "flex-end", gap: 6 }}>
          <button type="button" className="button button--small" onClick={onClose}>Close</button>
          <button type="button" className="button button--small button--primary" disabled={busy} onClick={() => void save()}>{busy ? "Saving…" : "Save"}</button></div>
      </div>
    </Sheet>
  );
}
