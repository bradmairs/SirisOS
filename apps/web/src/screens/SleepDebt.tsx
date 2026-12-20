import { useState } from "react";
import { Hourglass } from "lucide-react";
import { health, type Health } from "../api/health";
import { refreshResource } from "../api/resource";
import { Glass } from "../components/Glass";

// 12.59 (SirisAI 4.60): sleep debt is the hours owed against a target (7.5 h a night unless changed) over the last 14
// nights, and it can be kept out of readiness. The settings are SirisAI's and the same in My SETSTRA, whichever app
// changed them last. A change scores every kept readiness morning again. Guidance, not diagnosis.

export const TARGETS = [6.5, 7, 7.5, 8, 8.5, 9];
const hm = (h: number | null | undefined) => (h == null ? "–" : `${Math.floor(h)}h ${String(Math.round((h % 1) * 60)).padStart(2, "0")}m`);

/** Health → Sleep: hours owed over two weeks, with its target and whether it counts in readiness. */
export function SleepDebtCard({ h }: { h: Health }) {
  const s = h.sleep;
  const settings = h.sleep_debt_settings;
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  if (s.debt_h === undefined || !settings) return null;  // SirisAI older than 4.60
  const owed = s.debt_h;

  async function change(c: { target_h?: number; in_readiness?: boolean }) {
    setBusy(true); setError(null); setNote(null);
    try {
      const out = await health.setSleepDebt(c);
      setNote(out.rescored ? `Readiness worked out again for ${out.rescored} ${out.rescored === 1 ? "morning" : "mornings"}.` : "Saved.");
      refreshResource("health");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't change the sleep debt settings.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Sleep debt">
      <header className="widget__head"><Hourglass aria-hidden="true" /><span>Sleep debt</span></header>
      <div className="metrics metrics--compact">
        <div><div className="metric__value">{hm(owed)}</div><div className="metric__label">Owed over 2 weeks</div></div>
        <div><div className="metric__value">{settings.target_h} h</div><div className="metric__label">A night's target</div></div>
        <div><div className="metric__value">{settings.in_readiness ? "On" : "Off"}</div><div className="metric__label">In readiness</div></div>
      </div>
      <p className="muted" style={{ margin: 0, fontSize: 13 }}>
        {owed == null
          ? "Needs at least 7 of the last 14 nights on file."
          : `The hours short of ${settings.target_h} h a night over the last ${s.debt_nights ?? 14} nights, less any long nights. `
            + (settings.in_readiness ? "From 7 hours owed it counts against readiness." : "It isn't counting against readiness.")}
      </p>
      <details>
        <summary className="muted" style={{ fontSize: 14, cursor: "pointer" }}>Sleep debt settings</summary>
        <div className="stack" style={{ gap: 8, marginTop: 8 }}>
          <label className="row" style={{ gap: 8, alignItems: "center", flexWrap: "wrap" }}>
            <span style={{ minWidth: 110 }}>Sleep target</span>
            <select value={settings.target_h} disabled={busy} aria-label="Sleep target"
              onChange={(e) => void change({ target_h: Number(e.target.value) })}>
              {[...new Set([...TARGETS, settings.target_h])].sort((a, b) => a - b).map((t) => <option key={t} value={t}>{t} hours a night</option>)}
            </select>
          </label>
          <label className="row" style={{ gap: 8, alignItems: "center" }}>
            <input type="checkbox" checked={settings.in_readiness} disabled={busy}
              onChange={(e) => void change({ in_readiness: e.target.checked })} />
            <span>Sleep debt affects my readiness score</span>
          </label>
          <p className="muted" style={{ margin: 0, fontSize: 13 }}>The same in My SETSTRA: a change in either app is kept in both, and every past readiness score is worked out again.</p>
          {note && <p className="muted" role="status" style={{ margin: 0, fontSize: 13 }}>{note}</p>}
          {error && <p className="error-banner" role="alert" style={{ margin: 0 }}>{error}</p>}
        </div>
      </details>
    </Glass>
  );
}
