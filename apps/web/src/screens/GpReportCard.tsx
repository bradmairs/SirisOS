import { useState } from "react";
import { Stethoscope } from "lucide-react";
import { useResource } from "../api/resource";
import { gpReport } from "../api/pages";
import { Glass } from "../components/Glass";
import { List } from "../components/List";
import { SaveButton } from "../components/SaveButton";

const iso = (d: Date) => d.toLocaleDateString("en-CA");
const back = (days: number) => { const d = new Date(); d.setDate(d.getDate() - days); return iso(d); };
const day = (s: string) => new Date(`${s}T00:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
const KIND = { symptom: "Symptom", medication: "Medicine", supplement: "Supplement", feeling: "How you felt" };

/** 12.66: one page for the GP, as a PDF, for the dates picked. Nothing typed here is kept. */
export function GpReportCard() {
  const [open, setOpen] = useState(false);
  const [start, setStart] = useState(back(89));
  const [end, setEnd] = useState(back(0));
  return (
    <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Report for your GP">
      <header className="widget__head"><Stethoscope aria-hidden="true" /><span>Report for your GP</span></header>
      <p style={{ margin: 0, fontSize: 14 }}>One page to take along or email: sleep, heart rate, weight and the symptoms you choose, against the time before.</p>
      {!open ? <button type="button" className="button button--small" style={{ alignSelf: "flex-start" }} onClick={() => setOpen(true)}>Make one</button> : (
        <>
          <div className="row" style={{ gap: 8, flexWrap: "wrap" }} role="group" aria-label="How far back">
            {([[29, "30 days"], [89, "3 months"], [181, "6 months"], [364, "A year"]] as const).map(([d, l]) => (
              <button key={d} type="button" className={`chip chip--button ${start === back(d) && end === back(0) ? "chip--active" : ""}`} onClick={() => { setStart(back(d)); setEnd(back(0)); }}>{l}</button>
            ))}
          </div>
          <div className="form-grid">
            <label className="form-field">From<input className="field" type="date" max={end} value={start} onChange={(e) => setStart(e.target.value)} /></label>
            <label className="form-field">To<input className="field" type="date" min={start} max={back(0)} value={end} onChange={(e) => setEnd(e.target.value)} /></label>
          </div>
          {start && end && <Choose key={`${start}:${end}`} start={start} end={end} />}
        </>
      )}
    </Glass>
  );
}

function Choose({ start, end }: { start: string; end: string }) {
  const { data: p, error } = useResource(`gp-report:${start}:${end}`, () => gpReport.preview(start, end), { staleMs: 60_000 });
  const [picked, setPicked] = useState<Record<number, boolean>>({});
  const [about, setAbout] = useState("");
  const [name, setName] = useState("");
  const [saved, setSaved] = useState(false);
  if (error && !p) return <p role="alert" className="tone-critical" style={{ margin: 0 }}>{error}</p>;
  if (!p) return <div className="skeleton" style={{ height: 120 }} />;
  const on = (id: number, ticked: boolean) => picked[id] ?? ticked;
  return (
    <>
      <p className="muted" style={{ margin: 0, fontSize: 14 }}>{p.rows.length ? `It will have ${p.rows.map((r) => r.label.toLowerCase()).join(", ")}.` : "There are no measurements for these dates."}</p>
      <label className="form-field">Your name (optional)<input className="field" value={name} maxLength={80} autoComplete="name" onChange={(e) => setName(e.target.value)} /></label>
      <label className="form-field">What you'd like to talk about (optional)<textarea className="field" rows={3} maxLength={1500} value={about} onChange={(e) => setAbout(e.target.value)} /></label>
      {p.notes.length > 0 ? (
        <>
          <p style={{ margin: 0, fontWeight: 600, fontSize: 14 }}>Symptoms and medicines to include</p>
          <List className="items items--wrap">
            {p.notes.map((n) => (
              <li key={n.id}><label className="item" style={{ cursor: "pointer" }}>
                <input type="checkbox" checked={on(n.id, n.ticked)} onChange={(e) => setPicked({ ...picked, [n.id]: e.target.checked })} />
                <span className="item__text"><span className="item__title">{n.text}</span><span className="item__subtitle">{day(n.day)} · {KIND[n.kind]}</span></span>
              </label></li>
            ))}
          </List>
        </>
      ) : <p className="muted" style={{ margin: 0, fontSize: 14 }}>No symptoms or medicines were logged. Tell SirisAI "log a symptom: headache" and they'll be here.</p>}
      {p.notes_from > p.start && <p className="muted" style={{ margin: 0, fontSize: 13 }}>Symptoms go back a year at most, to {day(p.notes_from)}.</p>}
      <SaveButton label="Get the PDF" done={() => setSaved(true)} get={() => gpReport.pdf({ start, end, about, name, notes: p.notes.filter((n) => on(n.id, n.ticked)).map((n) => n.id) })} />
      {saved && <p role="status" className="muted" style={{ margin: 0, fontSize: 13 }}>Saved. Read it before you send it: a watch can be wrong, and it isn't a diagnosis.</p>}
    </>
  );
}
