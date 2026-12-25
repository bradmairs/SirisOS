import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { Bell, Camera, Droplets, Stethoscope, Image as ImageIcon, Leaf, Plus, Trash2 } from "lucide-react";
import {
  cycleText, days, dueText, photoUrl, plants as api, type Place, type Plant, type PlantFields, type Plants, type Scan, type Thirst,
} from "../api/plants";
import { useResource } from "../api/resource";
import { Glass } from "../components/Glass";
import { NotLoaded } from "../components/NotLoaded";
import { PageHead } from "../components/PageHead";
import { Sheet } from "../components/Sheet";
import { ShowMoreToggle, capped, useShowMore } from "../components/ShowMore";
import { SeenMark, today as seenToday, useSeenPage } from "../components/Smart";
import { Cards } from "../components/WidgetBoundary";
import { shrinkTo } from "../lib/photoPrep";
import { CheckUpPart, Growth } from "./PlantCheck";

/** Plants: scan one to add it, a watering cycle for each, and what needs water today. */

const THIRST: [Thirst, string][] = [
  ["dry", "Likes to dry right out (cactus, succulent)"], ["low", "Not very thirsty"], ["medium", "Average"], ["high", "Thirsty, likes damp soil"]];
const SURE: Record<Scan["sure"], string> = { high: "", medium: " (fairly sure)", low: " (not sure)" };
const DOT: Record<Plant["state"], string> = { due: "dot-warning", rain: "", ok: "dot-good" };
const said = (e: unknown) => (e instanceof Error ? e.message : "Couldn't save.");

function usePlants() {
  const res = useResource<Plants>("plants", () => api.get(), { staleMs: 60_000, persist: true });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function run(p: Promise<Plants>) {
    setBusy(true);
    try { res.mutate(await p); setError(null); } catch (e) { setError(said(e)); } finally { setBusy(false); }
  }
  return { res, data: res.data && Array.isArray(res.data.plants) ? res.data : null, error, busy, run };
}

export function Photo({ photo, size = 44 }: { photo: string | null; size?: number }) {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    let here = true;
    setUrl(null);
    if (photo) photoUrl(photo).then((u) => here && setUrl(u), () => undefined);
    return () => { here = false; };
  }, [photo]);
  return <span className="plant__photo" style={{ width: size, height: size }}>{url ? <img src={url} alt="" /> : <Leaf size={size / 2.4} aria-hidden="true" />}</span>;
}

function PlantRow({ plant: p, run, busy, onEdit }: { plant: Plant; run: (r: Promise<Plants>) => void; busy: boolean; onEdit?: () => void }) {
  const words = (
    <>
      <span className="item__title career-wrap">{p.name}</span>
      <span className="item__subtitle career-wrap">{[p.place === "inside" ? "Inside" : "Outside", days(p.every), dueText(p)].join(" · ")}</span>
      {p.why && <span className="item__subtitle career-wrap">{p.why}</span>}
      {p.check && p.check.looks !== "healthy" && <span className="item__subtitle career-wrap tone-warning"><Stethoscope size={13} aria-hidden="true" /> {p.check.problems[0]?.what || (p.check.looks === "unwell" ? "Unwell" : "Keep an eye on it")}</span>}
    </>
  );
  return (
    <li className="item plant">
      <span className={`item__dot ${DOT[p.state]}`} aria-hidden="true" />
      <Photo photo={p.photo} />
      {onEdit ? <button type="button" className="item__text house__pick" aria-label={`Edit ${p.name}`} onClick={onEdit}>{words}</button> : <span className="item__text">{words}</span>}
      <span className="row plant__acts">
        {p.state === "due" && <button type="button" className="button button--small" disabled={busy} aria-label={`${p.name}: soil's still damp`} onClick={() => run(api.damp([p.id]))}>Still damp</button>}
        <button type="button" className={`button button--small${p.state === "due" ? " button--primary" : ""}`} disabled={busy} aria-label={`Watered ${p.name}`} onClick={() => run(api.watered([p.id]))}>Watered</button>
      </span>
    </li>
  );
}

/** Home: the plants that need water today. Hidden when none do. */
export function PlantsHomeCard() {
  const { data, error, busy, run } = usePlants();
  const [more, setMore] = useState(false);
  const due = (data?.plants ?? []).filter((p) => p.state === "due");
  if (!due.length) return null;
  const { shown, hidden } = capped(due, more, 4);
  return (
    <Glass as="section" className="widget" aria-label="Water the plants">
      <header className="widget__head"><Droplets aria-hidden="true" /><span>Water the plants</span><SeenMark k={`plants:${seenToday()}`} />
        <Link to="/plants" className="widget__source">Plants</Link></header>
      {error && <p className="tone-critical" role="alert" style={{ margin: 0, fontSize: 13 }}>{error}</p>}
      <ul className="items">{shown.map((p) => <PlantRow key={p.id} plant={p} run={run} busy={busy} />)}</ul>
      <ShowMoreToggle open={more} hidden={hidden} onToggle={() => setMore(!more)} />
      {due.length > 1 && <button type="button" className="button button--small" style={{ alignSelf: "flex-start" }} disabled={busy} onClick={() => run(api.watered(due.map((p) => p.id)))}>All watered</button>}
    </Glass>
  );
}

export function PlantsScreen() {
  useEffect(() => { document.title = "Plants · SirisOS"; }, []);
  useSeenPage(`plants:${seenToday()}`);
  const { res, data, error, busy, run } = usePlants();
  const [open, setOpen] = useState<Plant | "new" | null>(null);
  const due = data?.plants.filter((p) => p.state === "due") ?? [];
  const rest = useShowMore(data?.plants.filter((p) => p.state !== "due") ?? [], 8);
  return (
    <>
      <PageHead eyebrow="When each one needs water" title="Plants"
        actions={<button type="button" className="button button--primary" disabled={!data} onClick={() => setOpen("new")}><Plus size={16} aria-hidden="true" /> Add a plant</button>} />
      <div className="stack" style={{ marginTop: 16 }}><Cards>
        {error && <p className="tone-critical" role="alert" style={{ margin: 0 }}>{error}</p>}
        {!data && <NotLoaded res={res} what="your plants" />}
        {data && data.plants.length === 0 && (
          <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="No plants yet">
            <header className="widget__head"><Leaf aria-hidden="true" /><span>No plants yet</span></header>
            <p className="muted" style={{ margin: 0 }}>Add one with a photo. SirisAI works out what it is, you say whether it's inside or outside, and SirisOS reminds you when to water it.</p>
          </Glass>
        )}
        {due.length > 0 && (
          <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Water today">
            <header className="widget__head"><Droplets aria-hidden="true" /><span>Water today</span>
              {due.length > 1 && <button type="button" className="widget__source icon-link" disabled={busy} onClick={() => run(api.watered(due.map((p) => p.id)))}>All watered</button>}</header>
            <ul className="items">{due.map((p) => <PlantRow key={p.id} plant={p} run={run} busy={busy} onEdit={() => setOpen(p)} />)}</ul>
          </Glass>
        )}
        {data && data.plants.length > due.length && (
          <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Coming up">
            <header className="widget__head"><Leaf aria-hidden="true" /><span>{due.length ? "Not yet" : "Nothing needs water today"}</span></header>
            <ul className="items">{rest.shown.map((p) => <PlantRow key={p.id} plant={p} run={run} busy={busy} onEdit={() => setOpen(p)} />)}</ul>
            {rest.toggle}
          </Glass>
        )}
        {data && data.plants.length > 0 && <Reminder data={data} run={run} />}
      </Cards></div>
      {open && data && <PlantSheet plant={open === "new" ? null : open} data={data} onClose={() => setOpen(null)} onSaved={res.mutate} />}
    </>
  );
}

function Reminder({ data, run }: { data: Plants; run: (r: Promise<Plants>) => void }) {
  const [at, setAt] = useState(data.settings.at);
  useEffect(() => setAt(data.settings.at), [data.settings.at]);
  return (
    <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Reminder">
      <header className="widget__head"><Bell aria-hidden="true" /><span>Reminder</span></header>
      <div className="row" style={{ gap: 10, flexWrap: "wrap", alignItems: "center" }}>
        <label className="row" style={{ gap: 8 }}>
          <input type="checkbox" checked={data.settings.on} onChange={(e) => run(api.settings({ on: e.target.checked }))} /> Remind me when plants need water, at</label>
        <input type="time" className="field" style={{ width: "auto" }} aria-label="Reminder time" value={at} disabled={!data.settings.on}
          onChange={(e) => setAt(e.target.value)} onBlur={() => { if (at && at !== data.settings.at) run(api.settings({ at })); }} />
      </div>
      <p className="muted" style={{ margin: 0, fontSize: 13 }}>One notification a day, naming each plant that's due. It waits until you're home.</p>
    </Glass>
  );
}

function PlantSheet({ plant, data, onClose, onSaved }: { plant: Plant | null; data: Plants; onClose: () => void; onSaved: (p: Plants) => void }) {
  const [f, setF] = useState<Omit<PlantFields, "place"> & { place: Place | null }>(() => (plant
    ? { name: plant.name, species: plant.species, place: plant.place, thirst: plant.thirst, every_days: plant.every_days, rain: plant.rain, light: plant.light, notes: plant.notes, last_watered: plant.last_watered }
    : { name: "", species: "", place: null, thirst: "medium", every_days: null, rain: true, light: "", notes: "", last_watered: null }));
  const set = (more: Partial<typeof f>) => setF((was) => ({ ...was, ...more }));
  const [photo, setPhoto] = useState<{ blob: Blob; url: string } | null>(null);
  const [found, setFound] = useState<Scan | null>(null);
  const [scanning, setScanning] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sure, setSure] = useState(false);
  const pickedThirst = useRef(Boolean(plant));  // yours: a name never changes it
  const made = useRef<string | null>(plant?.id ?? null);  // saved, but its photo wasn't: Save again adds only that
  const camera = useRef<HTMLInputElement>(null);
  const library = useRef<HTMLInputElement>(null);
  useEffect(() => () => { if (photo) URL.revokeObjectURL(photo.url); }, [photo]);

  async function scan(file: File | undefined) {
    if (!file) return;
    setScanning(true); setError(null); setFound(null);
    try {
      const blob = await shrinkTo(file, 1280);
      setPhoto({ blob, url: URL.createObjectURL(blob) });
      if (plant) return;  // a new photo of one you have: its details stay as they are
      const got = await api.scan(blob);
      setFound(got);
      setF((was) => ({ ...was, name: was.name.trim() || got.name, species: got.species, thirst: got.thirst ?? was.thirst, light: got.light, notes: was.notes.trim() || got.tip }));
      pickedThirst.current = false;
    } catch (e) { setError(said(e)); } finally {
      setScanning(false);
      if (camera.current) camera.current.value = "";
      if (library.current) library.current.value = "";
    }
  }

  /** Added by name, or one of the other guesses: how thirsty that kind is, when SirisOS knows. */
  async function look(name: string) {
    if (pickedThirst.current || !name.trim()) return;
    try {
      const { found: known } = await api.lookup(name.trim());
      if (known && !pickedThirst.current) set({ thirst: known.thirst, light: known.light });
    } catch { /* the choice below stays */ }
  }
  function useOther(name: string) {
    setF((was) => ({ ...was, name: found && was.name === found.name ? name : was.name, species: name, light: "", notes: found && was.notes === found.tip ? "" : was.notes }));
    setFound(null);
    void look(name);
  }

  async function save(e: FormEvent) {
    e.preventDefault();
    if (!f.place || !f.name.trim()) return;
    setSaving(true); setError(null);
    const fields: PlantFields = { ...f, place: f.place, name: f.name.trim() };
    try {
      let got: Plants;
      if (made.current) got = await api.change(made.current, fields);
      else { const added = await api.add(fields); made.current = added.added; got = added; }
      if (photo) got = await api.photo(made.current, photo.blob);
      onSaved(got);
      onClose();
    } catch (err) { setError(said(err)); } finally { setSaving(false); }
  }
  async function remove() {
    if (!plant) return;
    if (!sure) { setSure(true); return; }
    try { onSaved(await api.remove(plant.id)); onClose(); } catch (err) { setError(said(err)); }
  }

  const now = plant ? data.plants.find((p) => p.id === plant.id) ?? null : null;  // as it is after a check-up in here
  const cycle = f.place ? data.cycles[f.thirst][f.place] : null;
  return (
    <Sheet label={plant ? `Edit ${plant.name}` : "Add a plant"} onClose={onClose}>
      <form className="stack maint__form" onSubmit={save}>
        <h2 className="app-sheet__name">{plant ? plant.name : "Add a plant"}</h2>
        <div className="row plant__scan">
          {photo ? <span className="plant__photo plant__photo--big"><img src={photo.url} alt="Your plant" /></span> : <Photo photo={plant?.photo ?? null} size={88} />}
          <div className="stack" style={{ gap: 8, alignItems: "flex-start" }}>
            <button type="button" className={`button${plant ? "" : " button--primary"}`} disabled={scanning} onClick={() => camera.current?.click()}><Camera size={16} aria-hidden="true" /> {plant ? "New photo" : "Scan the plant"}</button>
            <button type="button" className="button button--small" disabled={scanning} onClick={() => library.current?.click()}><ImageIcon size={14} aria-hidden="true" /> Choose a photo</button>
          </div>
          <input ref={camera} type="file" accept="image/*" capture="environment" hidden aria-label="Photograph the plant" onChange={(e) => void scan(e.target.files?.[0])} />
          <input ref={library} type="file" accept="image/*" hidden aria-label="Choose a photo of the plant" onChange={(e) => void scan(e.target.files?.[0])} />
        </div>
        {scanning && <p role="status" className="muted" style={{ margin: 0 }}>{plant ? "Getting the photo ready…" : "SirisAI is looking at it. This can take a minute."}</p>}
        {found && (
          <div role="status" className="stack" style={{ gap: 6 }}>
            <p style={{ margin: 0 }}>Looks like <strong>{found.name}</strong>{SURE[found.sure]}. Check it's right.</p>
            {found.others.length > 0 && <div className="row" style={{ gap: 6, flexWrap: "wrap", alignItems: "center" }}><span className="muted" style={{ fontSize: 13 }}>Or is it:</span>
              {found.others.map((o) => <button key={o} type="button" className="button button--small" onClick={() => useOther(o)}>{o}</button>)}</div>}
          </div>
        )}
        {error && <p className="tone-critical" role="alert" style={{ margin: 0, fontSize: 14 }}>{error}</p>}
        {now && <CheckUpPart plant={now} onSaved={onSaved} onCycle={(every_days) => set({ every_days })} />}
        {now && <Growth plant={now} onSaved={onSaved} />}
        <label className="career-app__field"><span className="career-app__label">Name</span>
          <input className="field" value={f.name} maxLength={80} placeholder="e.g. Kitchen monstera" onChange={(e) => set({ name: e.target.value })} onBlur={() => { if (!f.species.trim()) void look(f.name); }} /></label>
        <label className="career-app__field"><span className="career-app__label">Kind of plant</span>
          <input className="field" value={f.species} maxLength={120} placeholder="e.g. Monstera deliciosa" onChange={(e) => set({ species: e.target.value })} onBlur={() => void look(f.species)} /></label>
        <div className="career-app__field"><span className="career-app__label" id="plant-place">Is it inside or outside?</span>
          <div className="segmented" role="radiogroup" aria-labelledby="plant-place" style={{ justifySelf: "start" }}>
            {(["inside", "outside"] as const).map((x) => <button key={x} type="button" role="radio" aria-checked={f.place === x} className={`segmented__item${f.place === x ? " segmented__item--on" : ""}`} onClick={() => set({ place: x })}>{x === "inside" ? "Inside" : "Outside"}</button>)}
          </div></div>
        {f.place === "outside" && <label className="row" style={{ gap: 8, fontSize: 14 }}><input type="checkbox" checked={f.rain} onChange={(e) => set({ rain: e.target.checked })} /> Rain reaches it</label>}
        <label className="career-app__field"><span className="career-app__label">How thirsty is it?</span>
          <select className="field" value={f.thirst} onChange={(e) => { pickedThirst.current = true; set({ thirst: e.target.value as Thirst }); }}>
            {THIRST.map(([id, label]) => <option key={id} value={id}>{label}</option>)}</select></label>
        <div className="plant__cycle" aria-live="polite">
          <strong>{cycle ? "Recommended" : "How often to water it"}</strong>
          <span className={cycle ? undefined : "muted"}>{cycle ? cycleText(cycle, data.season) : "Say whether it's inside or outside, and it's worked out here."}</span>
          {cycle && f.place === "outside" && f.rain && <span className="muted">Good rain counts as a watering.</span>}
        </div>
        <label className="row" style={{ gap: 8, fontSize: 14 }}>
          <input type="checkbox" checked={f.every_days != null} onChange={(e) => set({ every_days: e.target.checked ? (cycle?.[data.season] ?? 7) : null })} /> Use my own number of days</label>
        {f.every_days != null && <label className="career-app__field"><span className="career-app__label">Days between waterings</span>
          <input className="field" type="number" inputMode="numeric" min={1} max={180} required value={f.every_days || ""} onChange={(e) => set({ every_days: Number(e.target.value) })} /></label>}
        <label className="career-app__field"><span className="career-app__label">Last watered</span>
          <input className="field" type="date" max={data.today} value={f.last_watered ?? ""} onChange={(e) => set({ last_watered: e.target.value || null })} /></label>
        {!f.last_watered && <p className="muted" style={{ margin: 0, fontSize: 13 }}>Not sure? Leave it empty and it's due today.</p>}
        {f.light && <p className="muted" style={{ margin: 0, fontSize: 13 }}>Light: {f.light}</p>}
        <label className="career-app__field"><span className="career-app__label">Notes</span>
          <textarea className="field" rows={2} maxLength={1000} value={f.notes} onChange={(e) => set({ notes: e.target.value })} /></label>
        <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
          <button type="submit" className="button button--primary" disabled={saving || scanning || !f.name.trim() || !f.place}>{saving ? "Saving…" : "Save"}</button>
          <button type="button" className="button" onClick={onClose}>Cancel</button>
          {plant && <button type="button" className="button button--small" style={{ marginLeft: "auto" }} onClick={() => void remove()}><Trash2 size={14} aria-hidden="true" /> {sure ? "Tap again to remove" : "Remove"}</button>}
        </div>
      </form>
    </Sheet>
  );
}
