import { useEffect, useRef, useState } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { MapPin, Search, UtensilsCrossed, X } from "lucide-react";
import { places as placesApi, type LastTime, type Places } from "../api/everyday";
import { refreshResource, useResource } from "../api/resource";
import { Glass } from "../components/Glass";

function day(iso: string): string {
  return new Date(`${iso}T12:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

function PlacesMap({ data }: { data: Places }) {
  const el = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map | null>(null);
  useEffect(() => {
    if (!el.current) return;
    if (!map.current) {
      map.current = L.map(el.current, { worldCopyJump: true });
      L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19, attribution: "© OpenStreetMap contributors" }).addTo(map.current);
    }
    const m = map.current;
    const layer = L.layerGroup().addTo(m);
    const bounds = L.latLngBounds([]);
    for (const p of data.places) {
      const at = L.latLng(p.lat, p.lon);
      bounds.extend(at);
      L.circleMarker(at, { radius: Math.min(14, 5 + p.visits), color: "#2563eb", weight: 2, fillOpacity: 0.55 })
        .bindPopup(`<strong>${(p.name ?? "A place").replace(/</g, "&lt;")}</strong><br/>${p.visits} visit${p.visits === 1 ? "" : "s"}, last ${day(p.last)}`)
        .addTo(layer);
    }
    for (const t of data.trips) {
      const at = L.latLng(t.lat, t.lon);
      bounds.extend(at);
      L.circleMarker(at, { radius: 8, color: "#c2410c", weight: 2, fillOpacity: 0.55 })
        .bindPopup(`<strong>${t.name.replace(/</g, "&lt;")}</strong><br/>Trip, ${day(t.start)}`).addTo(layer);
    }
    if (bounds.isValid()) m.fitBounds(bounds.pad(0.2), { maxZoom: 14 });
    else m.setView([-25.3, 133.8], 4);
    return () => { layer.remove(); };
  }, [data]);
  useEffect(() => () => { map.current?.remove(); map.current = null; }, []);
  return <div ref={el} className="places-map" role="img" aria-label="Map of places you've been and trips" />;
}

/** 12.18: places you've been: stops from your location, cafés and restaurants from the bank, and trips. */
export function PlacesScreen() {
  useEffect(() => { document.title = "Places · SirisOS"; }, []);
  const res = useResource("places", () => placesApi.get(), { staleMs: 60_000 });
  const [q, setQ] = useState("");
  const [found, setFound] = useState<LastTime | null | undefined>(undefined);
  const [naming, setNaming] = useState<string | null>(null);
  const [name, setName] = useState("");
  const data = res.data;
  const ask = async () => {
    if (!q.trim()) return;
    setFound((await placesApi.last(q.trim()).catch(() => ({ found: null }))).found);
  };
  const act = async (fn: () => Promise<unknown>) => { await fn().catch(() => undefined); refreshResource("places"); };
  return (
    <>
      <header className="page-head"><div><p className="page-head__eyebrow">Life Admin</p><h1 className="page-head__title">Places you've been</h1></div></header>
      <div className="stack" style={{ marginTop: 16 }}>
        <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Find a place">
          <form className="row" style={{ gap: 6 }} onSubmit={(e) => { e.preventDefault(); void ask(); }}>
            <input className="field" value={q} onChange={(e) => { setQ(e.target.value); setFound(undefined); }} placeholder="When did I last go to…" aria-label="When did I last go to" />
            <button type="submit" className="button button--small button--primary" disabled={!q.trim()}><Search size={14} aria-hidden="true" /> Find</button>
          </form>
          {found === null && <p className="muted" role="status" style={{ margin: 0 }}>Nothing by that name in your places, the bank's cafés and restaurants, or trips.</p>}
          {found && <p role="status" style={{ margin: 0 }}><strong>{day(found.day)}</strong>: {found.what} ({found.how}).</p>}
        </Glass>
        {!data ? <div className="skeleton" style={{ height: 340 }} /> : (
          <>
            {(data.places.length > 0 || data.trips.length > 0) ? <PlacesMap data={data} /> : (
              <p className="muted" style={{ margin: "0 6px" }}>No places yet. Stops of 15 minutes or more away from home show up here once SirisAI (4.41 or later) has your location from Home Assistant.</p>
            )}
            {data.places.length > 0 && (
              <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Places">
                <header className="widget__head"><MapPin aria-hidden="true" /><span>Places ({data.places.length})</span></header>
                <ul className="everyday-list">
                  {data.places.map((p) => (
                    <li key={p.id} className="everyday-row">
                      <span className="everyday-row__main">
                        {naming === p.id ? (
                          <form className="row" style={{ gap: 6 }} onSubmit={(e) => { e.preventDefault(); setNaming(null); void act(() => placesApi.rename(p.id, name.trim() || null)); }}>
                            <input className="field" autoFocus value={name} onChange={(e) => setName(e.target.value)} aria-label="Name this place" />
                            <button type="submit" className="button button--small button--primary">Save</button>
                          </form>
                        ) : <strong>{p.name ?? `A place (${p.lat.toFixed(3)}, ${p.lon.toFixed(3)})`}</strong>}
                        <span className="item__subtitle" style={{ display: "block" }}>{p.visits} visit{p.visits === 1 ? "" : "s"} · last {day(p.last)}{p.kind ? ` · ${p.kind}` : ""}</span>
                      </span>
                      <span className="everyday-row__actions">
                        <button type="button" className="chip chip--button" onClick={() => { setNaming(p.id); setName(p.name ?? ""); }}>{p.name ? "Rename" : "Name it"}</button>
                        <button type="button" className="icon-link" aria-label={`Forget ${p.name ?? "this place"}`} onClick={() => act(() => placesApi.forget(p.id))}><X size={15} aria-hidden="true" /></button>
                      </span>
                    </li>
                  ))}
                </ul>
                <label className="row" style={{ gap: 8, fontSize: 13, alignItems: "flex-start" }}>
                  <input type="checkbox" checked={data.osm} onChange={(e) => act(() => placesApi.osm(e.target.checked))} />
                  <span style={{ flex: "1 1 0", minWidth: 0, overflowWrap: "anywhere" }}>Name places from OpenStreetMap (sends each new place's location to OpenStreetMap's Nominatim)</span>
                </label>
              </Glass>
            )}
            {data.spends.length > 0 && (
              <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Cafés and restaurants from the bank">
                <header className="widget__head"><UtensilsCrossed aria-hidden="true" /><span>Eating out</span><span className="widget__source">from the bank</span></header>
                <ul className="everyday-list">
                  {data.spends.slice(0, 40).map((s) => (
                    <li key={s.name} className="everyday-row"><span className="everyday-row__main">{s.name}
                      <span className="item__subtitle" style={{ display: "block" }}>{s.count} time{s.count === 1 ? "" : "s"} · ${s.spent.toFixed(2)} · last {day(s.last)}</span></span></li>
                  ))}
                </ul>
              </Glass>
            )}
          </>
        )}
      </div>
    </>
  );
}
