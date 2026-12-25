import { useEffect, useRef, useState } from "react";
import { Camera, CheckCircle2, Stethoscope, Trash2 } from "lucide-react";
import { days, photoUrl, plants as api, type CheckUp, type Plant, type Plants } from "../api/plants";
import { Sheet } from "../components/Sheet";
import { shrinkTo } from "../lib/photoPrep";

/** A plant's check-up from a photo, and every photo of it so you can see it grow. Both are inside its sheet (Plants.tsx). */

const LOOKS: Record<CheckUp["looks"], string> = { healthy: "Looks healthy", watch: "Keep an eye on it", unwell: "Looks unwell" };
const said = (e: unknown) => (e instanceof Error ? e.message : "That didn't work.");
const day = (iso: string) => new Date(`${iso}T12:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });

export function CheckUpPart({ plant: p, onSaved, onCycle }: { plant: Plant; onSaved: (d: Plants) => void; onCycle: (days: number) => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState<"look" | "save" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const c = p.check;
  const run = async (kind: "look" | "save", what: () => Promise<Plants>) => {
    setBusy(kind); setError(null);
    try { onSaved(await what()); return true; } catch (e) { setError(said(e)); return false; } finally { setBusy(null); if (input.current) input.current.value = ""; }
  };
  const take = async (every_days: number) => { if (await run("save", () => api.change(p.id, { every_days, check: "taken" }))) onCycle(every_days); };
  return (
    <section className="plant__check" aria-label="Check-up">
      {c && (
        <>
          <strong className={c.looks === "healthy" ? undefined : "tone-warning"}>{c.looks === "healthy" ? <CheckCircle2 size={15} aria-hidden="true" /> : <Stethoscope size={15} aria-hidden="true" />} {LOOKS[c.looks]}</strong>
          {c.seen && <span>{c.seen}</span>}
          {c.problems.length > 0 && <ul style={{ margin: 0, paddingLeft: 18, display: "grid", gap: 6 }}>{c.problems.map((x) => (
            <li key={x.what}><strong>{x.what}</strong>{x.sure === "high" ? "" : x.sure === "low" ? " (not sure)" : " (fairly sure)"}{x.why && <>. {x.why.replace(/\.$/, "")}</>}.{x.do && <> <em>{x.do}</em></>}</li>))}</ul>}
          {c.every_days != null && (
            <div className="row" style={{ gap: 8, flexWrap: "wrap", alignItems: "center" }}>
              <span>Water it {c.water === "less" ? "less" : "more"}: {days(c.every_days)}, not {days(p.every)}?</span>
              <button type="button" className="button button--small button--primary" disabled={busy !== null} onClick={() => void take(c.every_days!)}>Change it</button>
              <button type="button" className="button button--small" disabled={busy !== null} onClick={() => void run("save", () => api.change(p.id, { check: "left" }))}>Leave it</button></div>
          )}
          <span className="muted" style={{ fontSize: 13 }}>From the photo on {day(c.on)}. A likely reading, not a certain one.{c.again_on ? ` You'll be asked to look again on ${day(c.again_on)}.` : ""}</span>
        </>
      )}
      <div className="row" style={{ gap: 8, flexWrap: "wrap", alignItems: "center" }}>
        <button type="button" className="button button--small" disabled={busy !== null} onClick={() => input.current?.click()}><Stethoscope size={14} aria-hidden="true" /> {c ? "Check it again" : "Is it unwell? Check it"}</button>
        {c && <button type="button" className="button button--small" disabled={busy !== null} onClick={() => void run("save", () => api.checkDone(p.id))}>Clear this</button>}
      </div>
      <input ref={input} type="file" accept="image/*" hidden aria-label="Photograph it for a check-up"
        onChange={(e) => { const file = e.target.files?.[0]; if (file) void run("look", async () => api.checkUp(p.id, await shrinkTo(file, 1280))); }} />
      {busy === "look" && <p role="status" className="muted" style={{ margin: 0 }}>SirisAI is looking at it. This can take a minute.</p>}
      {error && <p className="tone-critical" role="alert" style={{ margin: 0 }}>{error}</p>}
    </section>
  );
}

function Shot({ id, alt, className }: { id: string; alt: string; className?: string }) {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    let here = true;
    setUrl(null);
    photoUrl(id).then((u) => here && setUrl(u), () => undefined);
    return () => { here = false; };
  }, [id]);
  return url ? <img src={url} alt={alt} className={className} /> : <span className={className} aria-label={alt} role="img" />;
}

/** Shown once there are two: the first and every one since, newest first. */
export function Growth({ plant: p, onSaved }: { plant: Plant; onSaved: (d: Plants) => void }) {
  const [open, setOpen] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const photos = [...(p.photos ?? [])].reverse();
  if (photos.length < 2) return null;
  const at = photos.find((x) => x.id === open);
  const first = photos[photos.length - 1];
  const remove = async (id: string) => { try { onSaved(await api.removePhoto(p.id, id)); setOpen(null); } catch (e) { setError(said(e)); } };
  return (
    <section aria-label="How it's grown" className="stack" style={{ gap: 6 }}>
      <span className="career-app__label"><Camera size={13} aria-hidden="true" /> How it's grown, since {day(first.on)}</span>
      <div className="plant__growth">{photos.map((x) => (
        <button key={x.id} type="button" aria-label={`Photo from ${day(x.on)}`} onClick={() => setOpen(x.id)}><Shot id={x.id} alt="" /><small>{day(x.on)}</small></button>))}</div>
      {at && (
        <Sheet label={`${p.name}, ${day(at.on)}`} onClose={() => setOpen(null)}>
          <div className="stack" style={{ gap: 12 }}>
            <h2 className="sheet__title">{p.name}</h2>
            <div className="plant__compare">
              {at.id !== first.id && <figure><Shot id={first.id} alt={`${p.name} on ${day(first.on)}`} /><figcaption>{day(first.on)}</figcaption></figure>}
              <figure><Shot id={at.id} alt={`${p.name} on ${day(at.on)}`} /><figcaption>{day(at.on)}</figcaption></figure>
            </div>
            {error && <p className="tone-critical" role="alert" style={{ margin: 0 }}>{error}</p>}
            <div className="row" style={{ gap: 8 }}><button type="button" className="button" onClick={() => setOpen(null)}>Close</button>
              <button type="button" className="button button--small" style={{ marginLeft: "auto" }} onClick={() => void remove(at.id)}><Trash2 size={14} aria-hidden="true" /> Remove this photo</button></div>
          </div>
        </Sheet>
      )}
    </section>
  );
}
