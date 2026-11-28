import { useEffect, useMemo, useRef, useState } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { Camera, CloudSun, Download, Flame, Map as MapIcon, Star, Route as RouteIcon, Footprints, Luggage, MapPin, MapPinned, Merge, Mountain, Pencil, Repeat, Scissors, Share2, Trash2, Trophy, Upload, X } from "lucide-react";
import { Link } from "react-router-dom";
import { useResource } from "../api/resource";
import { trails, type Landmark, type RepeatRoute, type StreetsDetail, type Wish, type WishHit, type WishPreview, type TrailRecord, type TrailPhoto, type TrailWeather, type Trails, type TrailsImport, type Walk, type WalkDetail } from "../api/trails";
import { AsOf } from "../components/AsOf";
import { Glass } from "../components/Glass";
import { LatestThenGrouped } from "../components/Grouped";
import { PageHead } from "../components/PageHead";
import { Sheet } from "../components/Sheet";
import { undoable } from "../components/Undo";
import { preparePhoto } from "../lib/photoPrep";
import { walkLine } from "../lib/walkPlan";
import { routines } from "../api/routines";
import { drawCard, gpxPoints, shareOrSave } from "../lib/shareCard";

/** SirisTrails (11.22): every walk of an hour or more and every hike, from Apple Health, on a map. */

const HIKE = "#f97316", WALK = "#38bdf8", WISH = "#a855f7";
const hm = (min: number | null) => (min == null ? "–" : `${Math.floor(min / 60)}h ${String(Math.round(min % 60)).padStart(2, "0")}m`);
/** 12.2.3: a walk's date and times where it happened (the offset Apple Health recorded), not in this phone's time zone. */
const wallClock = (iso: string) => new Date(`${iso.slice(0, 19)}Z`);
/** In the walk's time zone (worked out from where it was); without one, as the time was recorded. */
const day = (iso: string, tz?: string | null) => (tz ? new Date(iso) : wallClock(iso)).toLocaleDateString(undefined,
  { weekday: "short", day: "numeric", month: "short", year: "numeric", timeZone: tz || "UTC" });
const n = (v: number | null | undefined, unit: string, digits = 0) => (v == null ? "–" : `${v.toLocaleString(undefined, { maximumFractionDigits: digits })} ${unit}`);

function baseLayers() {
  const topo = L.tileLayer("https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png", { maxZoom: 17, attribution: "© OpenTopoMap, © OpenStreetMap contributors" });
  const street = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19, attribution: "© OpenStreetMap contributors" });
  const sat = L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}", { maxZoom: 19, attribution: "Imagery © Esri" });
  return { Topographic: topo, Street: street, Satellite: sat };
}

/** A Leaflet map in a div: `draw` adds the lines and returns the bounds to show. */
function useMap(draw: (map: L.Map, layer: L.LayerGroup) => L.LatLngBounds | null, deps: unknown[]) {
  const el = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map | null>(null);
  const layer = useRef<L.LayerGroup | null>(null);
  useEffect(() => {
    if (!el.current || map.current) return;
    const layers = baseLayers();
    // 12.2: the world always fills the map: no grey above and below it when zoomed out.
    const fill = Math.max(1, Math.ceil(Math.log2(Math.max(el.current.clientHeight, el.current.clientWidth) / 256)));
    map.current = L.map(el.current, { worldCopyJump: true, layers: [layers.Topographic], minZoom: fill,
      maxBounds: [[-85, -10000], [85, 10000]], maxBoundsViscosity: 1 });
    L.control.layers(layers).addTo(map.current);
    layer.current = L.layerGroup().addTo(map.current);
    return () => { map.current?.remove(); map.current = null; };
  }, []);
  useEffect(() => {
    if (!map.current || !layer.current) return;
    layer.current.clearLayers();
    const bounds = draw(map.current, layer.current);
    if (bounds?.isValid()) map.current.fitBounds(bounds, { padding: [24, 24], maxZoom: 15 });
    else map.current.setView([-37.8, 145], 4);
    setTimeout(() => map.current?.invalidateSize(), 60);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  return el;
}

export function TrailsScreen() {
  useEffect(() => { document.title = "SirisTrails · SirisOS"; }, []);
  const [year, setYear] = useState<number | undefined>(undefined);
  const res = useResource(`trails:${year ?? "all"}`, () => trails.list(year), { staleMs: 60_000 });
  const [open, setOpen] = useState<string | null>(null);
  const [gone, setGone] = useState<Set<string>>(new Set());
  const [focus, setFocusState] = useState<{ label: string; walks: Walk[] } | null>(null);
  const setFocus = (f: { label: string; walks: Walk[] } | null) => {  // 12.2.3: and show the map, which is above the list
    setFocusState(f);
    const map = f ? document.querySelector<HTMLElement>('[aria-label="Map of walks"]') : null;
    if (map && typeof map.scrollIntoView === "function") map.scrollIntoView({ behavior: "smooth", block: "start" });
  };
  const [heat, setHeat] = useState(false);
  const [streets, setStreets] = useState<StreetsDetail | null>(null);
  const wishes = useResource("trails:wishlist", () => trails.wishlist(), { staleMs: 5 * 60_000 });
  const showStreets = (s: StreetsDetail | null) => {  // 12.6: a suburb's streets on the map
    setStreets(s);
    const map = s ? document.querySelector<HTMLElement>('[aria-label="Map of walks"]') : null;
    if (map && typeof map.scrollIntoView === "function") map.scrollIntoView({ behavior: "smooth", block: "start" });
  };
  const d = res.data;
  const walks = useMemo(() => (d?.walks ?? []).filter((w) => !gone.has(w.id)), [d, gone]);
  const reload = () => void res.reload(true);

  return (
    <>
      <PageHead eyebrow={d ? `${d.count} walk${d.count === 1 ? "" : "s"} and hikes` : "Walks and hikes"} title="SirisTrails" />
      {res.error && !d && <div className="error-banner" role="alert">{res.error}</div>}
      <div className="stack" style={{ marginTop: 16 }}>
        {d && d.years.length > 1 && (
          <div className="trail-years" role="tablist" aria-label="Year">
            <button type="button" role="tab" aria-selected={!year} className={`chip chip--button ${!year ? "chip--active" : ""}`} onClick={() => setYear(undefined)}>All years</button>
            {d.years.map((y) => <button key={y} type="button" role="tab" aria-selected={year === y} className={`chip chip--button ${year === y ? "chip--active" : ""}`} onClick={() => setYear(y)}>{y}</button>)}
          </div>
        )}
        {d && (
          <section className="trail-stats" aria-label="Totals">
            <Stat value={String(d.count)} label={`walks and hikes${d.hikes ? ` · ${d.hikes} hikes` : ""}`} />
            <Stat value={n(d.km, "km", 1)} label="walked" />
            <Stat value={n(d.hours, "h", 1)} label="on foot" />
            <Stat value={n(d.ascent_m, "m")} label="climbed" />
            <Stat value={n(d.highest_m, "m")} label="highest point" />
            <Stat value={n(d.longest_km, "km", 1)} label="longest walk" />
            <Stat value={n(d.avg_km, "km", 1)} label={`average walk${d.avg_minutes ? ` · ${hm(d.avg_minutes)}` : ""}`} />
            <Stat value={pace(d.avg_pace)} label="average pace" />
            <Stat value={String(d.countries)} label={d.countries === 1 ? "country" : "countries"} />
            <Stat value={String(d.regions)} label="states and regions" />
            <Stat value={String(d.places)} label="towns and suburbs" />
          </section>
        )}
        <OverviewMap walks={walks} onPick={setOpen} focus={focus} heat={heat} onHeat={setHeat} streets={streets} onClearStreets={() => setStreets(null)}
          wishes={(Array.isArray(wishes.data) ? wishes.data : []).filter((x) => !x.done)} />
        {d && d.where.length > 0 && <WhereCard d={d} walks={walks} onFocus={setFocus} />}
        {d && walks.length > 0 && <PlanWalkCard />}
        {d && <RecordsCard d={d} onPick={setOpen} />}
        {d && d.repeats?.length > 0 && <RepeatsCard d={d} walks={walks} onPick={setOpen} onFocus={setFocus} />}
        {d && d.trips?.length > 0 && <TripsCard d={d} walks={walks} onFocus={setFocus} />}
        {d && d.landmarks && <LandmarksCard d={d} walks={walks} onFocus={setFocus} />}
        {d && walks.length > 0 && <StreetsCard onShow={showStreets} showing={streets?.locality ?? null} />}
        {d && <WishlistCard wishes={Array.isArray(wishes.data) ? wishes.data : []} onChanged={() => void wishes.reload(true)} onPick={setOpen} />}
        {d && !year && d.by_year.length > 1 && <YearsCard d={d} onPick={setYear} />}
        {d && walks.length === 0 && <GettingStarted />}
        {walks.length > 0 && (
          <Glass as="section" className="widget" aria-label="Walks">
            <header className="widget__head"><Footprints aria-hidden="true" /><span>Walks and hikes</span><AsOf feed="walks" prefix="newest" /></header>
            {/* 12.3: the latest 5, then all of them by year, like the other lists */}
            <LatestThenGrouped items={walks} label="walks and hikes" latest={5} by="year" newest={(a, b) => b.start.localeCompare(a.start)}
              category={(w) => w.start.slice(0, 4)} groupOrder={(a, b) => b.localeCompare(a)}
              render={(w) => (
                <li key={w.id}>
                  <button type="button" className="item item--button" onClick={() => setOpen(w.id)}>
                    <span className="trail-dot" style={{ background: w.kind === "hike" ? HIKE : WALK }} aria-hidden="true" />
                    <span className="item__text">
                      <span className="item__title">{w.name}</span>
                      <span className="item__subtitle">{w.place ? `${w.place.split(",")[0]} · ` : ""}{day(w.start, w.tz)} · {n(w.km, "km", 1)} · {hm(w.minutes)}{w.ascent_m ? ` · ↑${w.ascent_m} m` : ""}{w.kind === "hike" ? " · hike" : ""}{w.weather ? ` · ${w.weather.icon} ${Math.round(w.weather.temp_c)}°` : ""}{w.repeats ? ` · ↻${w.repeats}` : ""}</span>
                    </span>
                  </button>
                </li>
              )} />
          </Glass>
        )}
        <ImportCard onDone={reload} />
      </div>
      {open && (
        <WalkSheet key={open} id={open} walks={walks} onClose={() => setOpen(null)} onChanged={reload} onOpen={setOpen}
          onDelete={(w) => { setOpen(null); undoable({ text: `Deleted ${w.name}`, run: async () => { await trails.remove(w.id); reload(); },
            hide: () => setGone((g) => new Set(g).add(w.id)), restore: () => setGone((g) => { const s = new Set(g); s.delete(w.id); return s; }) }); }} />
      )}
    </>
  );
}

/** From this zoom (a city across a phone), the walks are drawn as the routes they took. */
export const ROUTE_ZOOM = 11;

/** Walks near each other on screen become one marker with a count (12.3). */
export function cluster(points: { id: string; x: number; y: number }[], px = 44): { ids: string[]; x: number; y: number }[] {
  const out: { ids: string[]; x: number; y: number }[] = [];
  for (const p of points) {
    const near = out.find((c) => Math.hypot(c.x - p.x, c.y - p.y) < px);
    if (near) { near.ids.push(p.id); near.x += (p.x - near.x) / near.ids.length; near.y += (p.y - near.y) / near.ids.length; }
    else out.push({ ids: [p.id], x: p.x, y: p.y });
  }
  return out;
}

function OverviewMap({ walks, onPick, focus, heat, onHeat, streets, onClearStreets, wishes }: { walks: Walk[]; onPick: (id: string) => void;
  focus: { label: string; walks: Walk[] } | null; heat: boolean; onHeat: (on: boolean) => void; streets: StreetsDetail | null; onClearStreets: () => void; wishes: Wish[] }) {
  const onZoom = useRef<(() => void) | null>(null);
  const el = useMap((map, layer) => {
    if (onZoom.current) map.off("zoomend", onZoom.current);
    const all = L.latLngBounds([]), shown = L.latLngBounds([]);
    const ids = new Set((focus?.walks ?? []).map((w) => w.id));
    // 12.3: walks either side of the Pacific (Hawaii and Australia) are measured across it, not around the world the
    // other way, so the map centres on them rather than on the Atlantic.
    const lons = walks.map((w) => w.start_point[1]);
    const wrap = lons.length > 1 && Math.max(...lons) - Math.min(...lons) > 180;
    const fix = (p: [number, number]): [number, number] => (wrap && p[1] < 0 ? [p[0], p[1] + 360] : p);
    const shifted = walks.map((w) => ({ ...w, line: w.line.map(fix), start_point: fix(w.start_point) }));
    const byId = new Map(shifted.map((w) => [w.id, w]));
    const routes = L.layerGroup(), markers = L.layerGroup();
    for (const w of shifted) {
      if (w.line.length < 2) continue;
      const colour = w.kind === "hike" ? HIKE : WALK;
      const edge = L.polyline(w.line, { color: "#0f172a", weight: 7, opacity: 0.55, interactive: false });  // readable on water and satellite
      const line = L.polyline(w.line, { color: colour, weight: 4, opacity: 0.95, interactive: false });
      // a wide, invisible line over it: easy to tap with a finger
      const hit = L.polyline(w.line, { color: colour, weight: 22, opacity: 0 })
        .bindTooltip(`${w.name} · ${n(w.km, "km", 1)}`, { sticky: true })
        .on("click", () => onPick(w.id))
        .on("mouseover", () => { line.setStyle({ weight: 7 }); edge.setStyle({ weight: 10 }); })
        .on("mouseout", () => { line.setStyle({ weight: 4 }); edge.setStyle({ weight: 7 }); });
      routes.addLayer(edge); routes.addLayer(line); routes.addLayer(hit);
      all.extend(line.getBounds());
      if (ids.has(w.id)) shown.extend(line.getBounds());
    }
    const redraw = () => {
      if (map.getZoom() >= ROUTE_ZOOM) {
        layer.removeLayer(markers); layer.addLayer(routes);
        return;
      }
      layer.removeLayer(routes);
      markers.clearLayers();
      const pts = shifted.filter((w) => w.line.length >= 2).map((w) => ({ id: w.id, ...map.latLngToLayerPoint(w.start_point) }));
      for (const c of cluster(pts)) {
        const members = c.ids.map((id) => byId.get(id)!);
        const bounds = L.latLngBounds([]);
        members.forEach((m) => bounds.extend(L.polyline(m.line).getBounds()));
        const hike = members.every((m) => m.kind === "hike");
        const icon = L.divIcon({ className: `trail-pin ${hike ? "trail-pin--hike" : ""}`, html: c.ids.length > 1 ? `<span>${c.ids.length}</span>` : "",
          iconSize: c.ids.length > 1 ? [30, 30] : [16, 16] });
        L.marker(map.layerPointToLatLng(L.point(c.x, c.y)), { icon, keyboard: false })
          .bindTooltip(c.ids.length > 1 ? `${c.ids.length} walks: zoom in` : `${members[0].name}: zoom in to see the route`)
          .on("click", () => map.fitBounds(bounds, { padding: [30, 30], maxZoom: Math.max(ROUTE_ZOOM + 2, map.getZoom() + 2) }))
          .addTo(markers);
      }
      layer.addLayer(markers);
    };
    // 12.6: walks you want to do, dashed
    const wishLayer = L.layerGroup();
    for (const x of wishes) {
      const tip = `${x.name} (on your wishlist)${x.km ? ` · ${x.km} km` : ""}`;
      if (x.lines.length) x.lines.forEach((l) => L.polyline(l.map(fix), { color: WISH, weight: 4, dashArray: "6 8", opacity: 0.95 }).bindTooltip(tip, { sticky: true }).addTo(wishLayer));
      else if (x.area.length) x.area.forEach((r) => L.polygon(r.map(fix), { color: WISH, weight: 2, dashArray: "6 8", fillOpacity: 0.08 }).bindTooltip(tip, { sticky: true }).addTo(wishLayer));
      else L.marker(fix(x.center), { icon: L.divIcon({ className: "trail-wish-pin", html: "<span>★</span>", iconSize: [22, 22], iconAnchor: [11, 11] }) }).bindTooltip(tip).addTo(wishLayer);
    }
    // 12.6: every route at once, faint, so where you walk most glows
    const heatLayer = L.layerGroup(), heatDots = L.layerGroup();  // dots that glow where walks gather when zoomed out
    if (heat) for (const w of shifted) {
      if (w.line.length < 2) continue;
      L.polyline(w.line, { color: "#ff5a1f", weight: 5, opacity: 0.16, interactive: false }).addTo(heatLayer);
      L.circleMarker(w.start_point, { radius: 10, stroke: false, fillColor: "#ff5a1f", fillOpacity: 0.22, interactive: false }).addTo(heatDots);
    }
    // 12.6: a suburb's streets, walked or not
    const streetLayer = L.layerGroup(), streetBounds = L.latLngBounds([]);
    if (streets) {
      for (const r of streets.boundary ?? []) L.polyline(r.map(fix), { color: "#94a3b8", weight: 2, dashArray: "2 6", interactive: false }).addTo(streetLayer);
      for (const l of streets.lines) {
        const pl = L.polyline(l.line.map(fix), l.walked ? { color: "#22c55e", weight: 5, opacity: 0.95 } : { color: "#dc2626", weight: 3, opacity: 0.8, dashArray: "4 6" })
          .bindTooltip(`${l.name}${l.walked ? " · walked" : " · not yet"}`, { sticky: true }).addTo(streetLayer);
        streetBounds.extend(pl.getBounds());
      }
    }
    const baseRedraw = redraw;
    const redrawAll = () => {
      if (heat || streets) { layer.removeLayer(markers); layer.removeLayer(routes); }
      else baseRedraw();
      for (const g of [heatLayer, streetLayer, wishLayer]) if (!layer.hasLayer(g)) layer.addLayer(g);
      if (heat && map.getZoom() < ROUTE_ZOOM) { if (!layer.hasLayer(heatDots)) layer.addLayer(heatDots); } else layer.removeLayer(heatDots);
    };
    onZoom.current = redrawAll;
    map.on("zoomend", redrawAll);
    setTimeout(redrawAll, 90);
    if (streets && streetBounds.isValid()) return streetBounds;
    return focus && shown.isValid() ? shown : all;
  }, [walks, focus, heat, streets, wishes]);
  return (
    <Glass as="section" className="widget" style={{ padding: 0, overflow: "hidden" }} aria-label="Map of walks">
      <div ref={el} className="trail-map" role="application" aria-label="Map" />
      <div className="row muted" style={{ gap: 14, fontSize: 12, padding: "8px 14px", flexWrap: "wrap" }}>
        <span><span className="trail-dot" style={{ background: HIKE }} /> Hikes</span><span><span className="trail-dot" style={{ background: WALK }} /> Walks of an hour or more</span>
        {wishes.length > 0 && <span><span className="trail-dot" style={{ background: WISH }} /> Wishlist</span>}
        <span>{streets ? "Green: streets you've walked. Red dashes: not yet." : heat ? "Brighter where you walk most." : "Zoom in to see each route; tap one for its details."}</span>
        <span className="trail-map__modes" style={{ marginLeft: "auto" }}>
          <button type="button" className={`chip chip--button ${!heat ? "chip--active" : ""}`} aria-pressed={!heat} onClick={() => onHeat(false)}><RouteIcon size={12} aria-hidden="true" /> Routes</button>
          <button type="button" className={`chip chip--button ${heat ? "chip--active" : ""}`} aria-pressed={heat} onClick={() => onHeat(true)}><Flame size={12} aria-hidden="true" /> Heatmap</button>
        </span>
        {streets && <span style={{ whiteSpace: "nowrap" }}>Streets of {streets.locality} · <button type="button" className="icon-link" onClick={onClearStreets}>Hide</button></span>}
        {focus && !streets && <span>Showing {focus.label}</span>}
      </div>
    </Glass>
  );
}

/** 12.2: countries and their states, each tap zooming the map there. */
function WhereCard({ d, walks, onFocus }: { d: Trails; walks: Walk[]; onFocus: (f: { label: string; walks: Walk[] } | null) => void }) {
  const [open, setOpen] = useState<string | null>(d.where.length === 1 ? d.where[0].country : null);
  return (
    <Glass as="section" className="widget" aria-label="Where you've walked">
      <header className="widget__head"><MapPin aria-hidden="true" /><span>Where you've walked</span>
        <button type="button" className="widget__source icon-link" onClick={() => { setOpen(null); onFocus(null); }}>Whole map</button></header>
      <ul className="trail-where">
        {d.where.map((c) => (
          <li key={c.country}>
            <button type="button" className="trail-where__country" aria-expanded={open === c.country}
              onClick={() => { setOpen(open === c.country ? null : c.country); onFocus({ label: c.country, walks: walks.filter((w) => w.country === c.country) }); }}>
              <span className="trail-where__flag" aria-hidden="true">{c.flag || "🌏"}</span>
              <span className="trail-where__name">{c.country}</span>
              <span className="trail-where__nums">{c.walks} · {n(c.km, "km")} · {n(c.hours, "h")}</span>
            </button>
            {open === c.country && (
              <ul className="trail-where__regions">
                {c.regions.map((r) => (
                  <li key={r.region}>
                    <button type="button" onClick={() => onFocus({ label: `${r.region}, ${c.country}`, walks: walks.filter((w) => w.country === c.country && (w.region || "Elsewhere") === r.region) })}>
                      <span>{r.region}</span>
                      <span className="muted">{r.walks} walk{r.walks === 1 ? "" : "s"} · {n(r.km, "km", 1)}{r.places ? ` · ${r.places} place${r.places === 1 ? "" : "s"}` : ""}</span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </li>
        ))}
      </ul>
    </Glass>
  );
}

function RecordsCard({ d, onPick }: { d: Trails; onPick: (id: string) => void }) {
  const rows: [string, TrailRecord | null, (v: number) => string][] = [
    ["Longest walk", d.records.longest, (v) => n(v, "km", 1)],
    ["Longest time", d.records.longest_time, (v) => hm(v)],
    ["Most climbing", d.records.most_climbing, (v) => n(v, "m")],
    ["Highest walk", d.records.highest, (v) => n(v, "m")],
    // 12.4: the weather you've walked in
    ["Hottest", d.weather_records?.hottest ?? null, (v) => `${Math.round(v)}°C`],
    ["Coldest", d.weather_records?.coldest ?? null, (v) => `${Math.round(v)}°C`],
    ["Wettest", d.weather_records?.wettest ?? null, (v) => n(v, "mm rain", 1)],
    ["Windiest", d.weather_records?.windiest ?? null, (v) => `gusts of ${Math.round(v)} km/h`],
  ];
  if (!rows.some(([, r]) => r)) return null;
  return (
    <Glass as="section" className="widget" aria-label="Records">
      <header className="widget__head"><Trophy aria-hidden="true" /><span>Records</span></header>
      <ul className="items">
        {rows.filter(([, r]) => r).map(([label, r, fmt]) => (
          <li key={label}>
            <button type="button" className="item item--button" onClick={() => onPick(r!.id)}>
              <span className="item__text"><span className="item__title">{label}: {fmt(r!.value)}</span><span className="item__subtitle">{r!.name} · {day(r!.start, r!.tz)}</span></span>
            </button>
          </li>
        ))}
      </ul>
    </Glass>
  );
}

function YearsCard({ d, onPick }: { d: Trails; onPick: (y: number) => void }) {
  const max = Math.max(...d.by_year.map((y) => y.km), 1);
  return (
    <Glass as="section" className="widget" aria-label="By year">
      <header className="widget__head"><Footprints aria-hidden="true" /><span>By year</span></header>
      <ul className="trail-years-chart">
        {[...d.by_year].reverse().map((y) => (
          <li key={y.year}>
            <button type="button" onClick={() => onPick(y.year)} aria-label={`${y.year}: ${y.walks} walks, ${y.km} km`}>
              <span className="trail-years-chart__year">{y.year}</span>
              <span className="trail-years-chart__bar"><span style={{ width: `${(y.km / max) * 100}%` }} /></span>
              <span className="trail-years-chart__nums">{n(y.km, "km")} · {y.walks}</span>
            </button>
          </li>
        ))}
      </ul>
    </Glass>
  );
}

type Focus = (f: { label: string; walks: Walk[] } | null) => void;
const pick = (walks: Walk[], ids: string[]) => { const set = new Set(ids); return walks.filter((w) => set.has(w.id)); };
const shortDay = (iso: string) => new Date(`${iso.slice(0, 10)}T12:00:00Z`).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });

/** 12.4: the routes you walk again and again, with your best and latest times. */
function RepeatsCard({ d, walks, onPick, onFocus }: { d: Trails; walks: Walk[]; onPick: (id: string) => void; onFocus: Focus }) {
  const [open, setOpen] = useState<string | null>(null);
  return (
    <Glass as="section" className="widget" aria-label="Routes you repeat">
      <header className="widget__head"><Repeat aria-hidden="true" /><span>Routes you repeat</span></header>
      <ul className="trail-where">
        {d.repeats.slice(0, 8).map((g) => {
          const latest = g.times[g.times.length - 1];
          const diff = g.fastest && latest.minutes != null ? latest.minutes - g.fastest.minutes : null;
          return (
            <li key={g.id}>
              <button type="button" className="trail-where__country" aria-expanded={open === g.id}
                onClick={() => { setOpen(open === g.id ? null : g.id); onFocus({ label: g.name, walks: pick(walks, g.times.map((t) => t.id)) }); }}>
                <span className="trail-repeat__count" aria-hidden="true">{g.count}×</span>
                <span className="trail-where__name">{g.name}<span className="muted" style={{ display: "block", fontSize: 12 }}>
                  {n(g.km, "km", 1)}{g.fastest ? ` · best ${hm(g.fastest.minutes)}` : ""}{diff != null && g.fastest?.id !== latest.id ? ` · last ${diff > 0 ? "+" : ""}${Math.round(diff)} min` : g.fastest?.id === latest.id ? " · last was your best" : ""}</span></span>
                <span className="trail-where__nums">{shortDay(latest.start)}</span>
              </button>
              {open === g.id && <RepeatTimes g={g} onPick={onPick} />}
            </li>
          );
        })}
      </ul>
    </Glass>
  );
}

/** Each time along a route: a bar for how long it took, the fastest marked. */
function RepeatTimes({ g, onPick, current }: { g: RepeatRoute; onPick: (id: string) => void; current?: string }) {
  const [all, setAll] = useState(false);
  const max = Math.max(...g.times.map((t) => t.minutes ?? 0), 1);
  const newest = [...g.times].reverse();
  // the latest 8, and the best and this one when they're further back
  const shown = all ? newest : newest.filter((t, i) => i < 8 || t.id === g.fastest?.id || t.id === current);
  return (
    <ul className="trail-where__regions trail-times">
      {shown.map((t) => (
        <li key={t.id}>
          <button type="button" onClick={() => onPick(t.id)} aria-current={t.id === current ? "true" : undefined}>
            <span>{shortDay(t.start)}{t.id === current ? " · this one" : ""}</span>
            <span className="trail-times__bar" aria-hidden="true"><span style={{ width: `${((t.minutes ?? 0) / max) * 100}%` }} className={t.id === g.fastest?.id ? "is-best" : undefined} /></span>
            <span className={t.id === g.fastest?.id ? "trail-splits__best" : "muted"}>{hm(t.minutes)}{t.id === g.fastest?.id ? " · best" : ""}</span>
          </button>
        </li>
      ))}
      {shown.length < newest.length && <li><button type="button" className="muted" onClick={() => setAll(true)}>All {newest.length} times</button></li>}
    </ul>
  );
}

/** 12.4: walks away from home, grouped into trips. */
function TripsCard({ d, walks, onFocus }: { d: Trails; walks: Walk[]; onFocus: Focus }) {
  const [all, setAll] = useState(false);
  const shown = all ? d.trips : d.trips.slice(0, 5);
  return (
    <Glass as="section" className="widget" aria-label="Trips">
      <header className="widget__head"><Luggage aria-hidden="true" /><span>Trips</span><span className="widget__source">{d.trips.length} away from home</span></header>
      <ul className="trail-where">
        {shown.map((t) => (
          <li key={t.id}>
            <button type="button" className="trail-where__country" onClick={() => onFocus({ label: t.name, walks: pick(walks, t.walks) })}>
              <span className="trail-where__flag" aria-hidden="true">{flag(t.country_code) || "🧳"}</span>
              <span className="trail-where__name">{t.name}<span className="muted" style={{ display: "block", fontSize: 12 }}>
                {t.from === t.to ? shortDay(t.from) : `${shortDay(t.from)} – ${shortDay(t.to)}`}</span></span>
              <span className="trail-where__nums">{t.count} · {n(t.km, "km", 1)}{t.ascent_m ? ` · ↑${t.ascent_m} m` : ""}</span>
            </button>
            {t.travel && <Link className="trail-trip__link" to="/travel">In Travel: {t.travel.destination || "this trip"} →</Link>}
          </li>
        ))}
      </ul>
      {d.trips.length > 5 && <button type="button" className="button button--small" style={{ alignSelf: "flex-start" }} onClick={() => setAll(!all)}>{all ? "Fewer" : `All ${d.trips.length} trips`}</button>}
    </Glass>
  );
}

const flag = (code: string | null | undefined) => (code && /^[A-Za-z]{2}$/.test(code) ? String.fromCodePoint(...[...code.toUpperCase()].map((c) => 0x1f1e6 + c.charCodeAt(0) - 65)) : "");

/** 12.4: the peaks you've stood on, the parks and the tracks you've walked. */
function LandmarksCard({ d, walks, onFocus }: { d: Trails; walks: Walk[]; onFocus: Focus }) {
  const tabs = ([["peaks", "Peaks"], ["parks", "Parks"], ["trails", "Tracks"]] as const).filter(([k]) => d.landmarks[k].length);
  const [tab, setTab] = useState<"peaks" | "parks" | "trails">(tabs[0]?.[0] ?? "peaks");
  const [all, setAll] = useState(false);
  if (!tabs.length) return null;
  const items: Landmark[] = d.landmarks[tab] ?? [];
  return (
    <Glass as="section" className="widget" aria-label="Peaks and parks">
      <header className="widget__head"><Mountain aria-hidden="true" /><span>Peaks and parks</span></header>
      <div className="trail-years" role="tablist" aria-label="Kind">
        {tabs.map(([k, label]) => (
          <button key={k} type="button" role="tab" aria-selected={tab === k} className={`chip chip--button ${tab === k ? "chip--active" : ""}`}
            onClick={() => { setTab(k); setAll(false); }}>{label} · {d.landmarks[k].length}</button>
        ))}
      </div>
      <ul className="trail-where">
        {(all ? items : items.slice(0, 6)).map((m) => (
          <li key={m.name}>
            <button type="button" className="trail-where__country" onClick={() => onFocus({ label: m.name, walks: pick(walks, m.walks) })}>
              <span className="trail-where__flag" aria-hidden="true">{tab === "peaks" ? "⛰️" : tab === "parks" ? "🌳" : "🥾"}</span>
              <span className="trail-where__name">{m.name}<span className="muted" style={{ display: "block", fontSize: 12 }}>
                {m.place ? m.place.split(",").slice(-2).join(",").trim() : ""}{m.highest_m ? ` · ${m.highest_m} m` : ""}</span></span>
              <span className="trail-where__nums">{m.count > 1 ? `${m.count}× · ` : ""}{shortDay(m.last)}</span>
            </button>
          </li>
        ))}
      </ul>
      {items.length > 6 && <button type="button" className="button button--small" style={{ alignSelf: "flex-start" }} onClick={() => setAll(!all)}>{all ? "Fewer" : `All ${items.length}`}</button>}
    </Glass>
  );
}

/** 12.8: the weekend's good windows outside, each with a walk: a wishlist track when there's time to get there. */
function PlanWalkCard() {
  const res = useResource("routines:weekend", () => routines.weekend(), { staleMs: 30 * 60_000, persist: true });
  const w = res.data;
  if (!w || !Array.isArray(w.windows)) return null;
  const day = (iso: string) => new Date(`${iso}T12:00:00`).toLocaleDateString(undefined, { weekday: "long" });
  const t = (hhmm: string) => { const [h, m] = hhmm.split(":").map(Number); return `${h % 12 || 12}${m ? `:${String(m).padStart(2, "0")}` : ""}${h < 12 ? "am" : "pm"}`; };
  return (
    <Glass as="section" className="widget" aria-label="Plan a walk">
      <header className="widget__head"><CloudSun aria-hidden="true" /><span>Plan a walk</span><span className="widget__source">this weekend</span></header>
      {w.windows.length === 0 ? <p className="muted" style={{ margin: 0, fontSize: 14 }}>{w.note ?? "No dry, free daylight this weekend."}</p> : (
        <ul className="items">
          {w.windows.map((x) => (
            <li key={`${x.date}${x.start}`} className="item">
              <span className="item__text">
                <span className="item__title">{day(x.date)} {t(x.start)}{x.span_hours && x.span_hours > x.hours ? ` (good for ${x.span_hours} h)` : `–${t(x.end)}`} · {x.conditions}, {Math.round(x.low_c)}–{Math.round(x.high_c)}°</span>
                <span className="item__subtitle">{x.walk ? walkLine(x.walk) : "Nothing on your wishlist fits: add walks you'd like to do below."}</span>
              </span>
            </li>
          ))}
        </ul>
      )}
      {w.recover && <p className="muted" style={{ margin: 0, fontSize: 12 }}>Readiness says recover, so these are the easy ones.</p>}
    </Glass>
  );
}

/** 12.6: the suburbs you walk in most, and how many of their streets you've walked. */
function StreetsCard({ onShow, showing }: { onShow: (s: StreetsDetail | null) => void; showing: string | null }) {
  const res = useResource("trails:streets", () => trails.streets(), { staleMs: 10 * 60_000 });
  const [busy, setBusy] = useState<string | null>(null);
  const list = Array.isArray(res.data) ? res.data : [];
  if (!list.length) return null;
  return (
    <Glass as="section" className="widget" aria-label="Streets explored">
      <header className="widget__head"><MapIcon aria-hidden="true" /><span>Streets explored</span></header>
      <ul className="trail-where">
        {list.map((s) => (
          <li key={s.slug}>
            <button type="button" className="trail-where__country" disabled={!s.ready || busy === s.slug} aria-pressed={showing === s.locality}
              onClick={async () => { if (showing === s.locality) { onShow(null); return; } setBusy(s.slug); try { onShow(await trails.street(s.slug)); } finally { setBusy(null); } }}>
              <span className="trail-repeat__count" aria-hidden="true">{s.ready ? `${Math.round((s.share ?? 0) * 100)}%` : "…"}</span>
              <span className="trail-where__name">{s.locality}
                <span className="muted" style={{ display: "block", fontSize: 12 }}>
                  {s.ready ? `${s.walked} of ${s.streets} streets · ${s.km_walked} of ${s.km} km` : "Looking up its streets (one suburb every ten minutes)"}</span>
                {s.ready && <span className="trail-times__bar" style={{ display: "block", marginTop: 4 }} aria-hidden="true"><span className="is-best" style={{ width: `${(s.share ?? 0) * 100}%` }} /></span>}
              </span>
              <span className="trail-where__nums">{busy === s.slug ? "…" : showing === s.locality ? "Hide" : s.ready ? "Map" : ""}</span>
            </button>
          </li>
        ))}
      </ul>
    </Glass>
  );
}

/** 12.10.1: "11.2 km · ↑640 m · 380–923 m · 1h 40m drive" */
export function wishNumbers(p: WishPreview | "busy" | "failed" | undefined): string {
  if (!p || p === "busy") return "Measuring…";
  if (p === "failed") return "Couldn't measure it just now";
  const drive = p.drive_min == null ? null : p.drive_min === 0 ? "near home" : p.drive_min >= 60 ? `${Math.floor(p.drive_min / 60)}h ${String(p.drive_min % 60).padStart(2, "0")}m drive` : `${p.drive_min} min drive`;
  return [p.km != null ? `${p.km} km${p.whole ? "" : " (this section)"}` : null, p.area_km2 ? `${p.area_km2.toLocaleString()} km² area` : null, p.ascent_m != null && p.km != null ? `↑${p.ascent_m.toLocaleString()} m` : null,
    p.highest_m != null ? (p.lowest_m != null && p.lowest_m !== p.highest_m ? `${p.lowest_m.toLocaleString()}–${p.highest_m.toLocaleString()} m` : `${p.highest_m.toLocaleString()} m high`) : null,
    drive, p.from_home_km != null && p.from_home_km > 300 ? `${p.from_home_km.toLocaleString()} km away` : null].filter(Boolean).join(" · ") || "No line or height on OpenStreetMap";
}

/** Its outline, north up: tells a loop from a there-and-back, and one Cathedral Range from another. */
function WishShape({ p, icon }: { p: WishPreview | "busy" | "failed" | undefined; icon: string }) {
  if (!p || typeof p === "string" || !p.shape.length || p.shape.every((l) => l.length < 2)) return <span className="wish-hit__shape wish-hit__shape--icon" aria-hidden="true">{icon}</span>;
  const pts = p.shape.flat();
  const lat0 = pts.reduce((a, x) => a + x[0], 0) / pts.length, k = Math.cos((lat0 * Math.PI) / 180);
  const xs = pts.map((x) => x[1] * k), ys = pts.map((x) => x[0]);
  const minX = Math.min(...xs), maxX = Math.max(...xs), minY = Math.min(...ys), maxY = Math.max(...ys);
  const s = 40 / Math.max(maxX - minX, maxY - minY, 1e-9), ox = (48 - (maxX - minX) * s) / 2, oy = (48 - (maxY - minY) * s) / 2;
  const path = p.shape.map((l) => l.map((x, i) => `${i ? "L" : "M"}${(ox + (x[1] * k - minX) * s).toFixed(1)},${(oy + (maxY - x[0]) * s).toFixed(1)}`).join("") + (p.closed ? "Z" : "")).join("");
  return (
    <svg className="wish-hit__shape" viewBox="0 0 48 48" width="48" height="48" aria-hidden="true">
      <path d={path} fill={p.closed ? "color-mix(in srgb, #a855f7 20%, transparent)" : "none"} stroke="#a855f7" strokeWidth="2.2" strokeLinejoin="round" strokeLinecap="round" />
    </svg>
  );
}

const KIND_ICON: Record<WishHit["kind"], string> = { track: "🥾", peak: "⛰️", park: "🌳", place: "📍" };

/** 12.6: walks you want to do: found on OpenStreetMap, ticked off by themselves when you walk them. */
function WishlistCard({ wishes, onChanged, onPick }: { wishes: Wish[]; onChanged: () => void; onPick: (id: string) => void }) {
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<WishHit[] | null>(null);
  const [previews, setPreviews] = useState<Record<string, WishPreview | "busy" | "failed">>({});
  useEffect(() => {  // 12.10.1: measure each result in turn (OpenStreetMap asks for one request at a time)
    if (!hits?.length) return;
    let live = true;
    void (async () => {
      for (const h of hits) {
        if (!live) return;
        setPreviews((m) => ({ ...m, [h.osm]: m[h.osm] && m[h.osm] !== "failed" ? m[h.osm] : "busy" }));
        try { const pv = await trails.previewWish(h.osm); if (live) setPreviews((m) => ({ ...m, [h.osm]: pv })); }
        catch { if (live) setPreviews((m) => ({ ...m, [h.osm]: "failed" })); }
      }
    })();
    return () => { live = false; };
  }, [hits]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function find(e: React.FormEvent) {
    e.preventDefault();
    if (q.trim().length < 2) return;
    setBusy(true); setError(null);
    try { setHits(await trails.searchWishes(q.trim())); } catch (x) { setError(x instanceof Error ? x.message : "Search failed."); } finally { setBusy(false); }
  }
  async function add(h: WishHit) {
    setBusy(true); setError(null);
    try { await trails.addWish(h.osm); setHits(null); setQ(""); onChanged(); } catch (x) { setError(x instanceof Error ? x.message : "Couldn't add it."); } finally { setBusy(false); }
  }
  const open = wishes.filter((x) => !x.done), done = wishes.filter((x) => x.done);
  return (
    <Glass as="section" className="widget" aria-label="Wishlist">
      <header className="widget__head"><Star aria-hidden="true" /><span>Wishlist</span>{wishes.length > 0 && <span className="widget__source">{done.length} of {wishes.length} done</span>}</header>
      <form className="row" style={{ gap: 8 }} onSubmit={find}>
        <input className="field" style={{ flex: 1 }} value={q} onChange={(e) => setQ(e.target.value)} placeholder="A track, peak or park" aria-label="Find a walk to add" />
        <button type="submit" className="button button--small" disabled={busy || q.trim().length < 2}>{busy ? "…" : "Find"}</button>
      </form>
      {error && <p role="alert" style={{ margin: 0, fontSize: 13 }}>{error}</p>}
      {hits && (
        <ul className="items" aria-label="Search results">
          {hits.length === 0 && <li className="muted" style={{ fontSize: 13 }}>Nothing by that name on OpenStreetMap.</li>}
          {hits.map((h) => (
            <li key={h.osm}>
              <button type="button" className="item item--button wish-hit" disabled={busy} onClick={() => void add(h)} aria-label={`Add ${h.name} to the wishlist`}>
                <WishShape p={previews[h.osm]} icon={KIND_ICON[h.kind]} />
                <span className="item__text">
                  <span className="item__title">{h.name}</span>
                  <span className="item__subtitle">{[h.near ? `near ${h.near}` : null, h.where || h.kind].filter(Boolean).join(", ")}</span>
                  <span className="item__subtitle wish-hit__numbers">{wishNumbers(previews[h.osm])}</span>
                </span>
                <span className="wish-hit__add" aria-hidden="true">Add</span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {open.length > 0 && (
        <ul className="items">
          {open.map((x) => (
            <li key={x.id} className="item">
              <span aria-hidden="true">{KIND_ICON[x.kind]}</span>
              <span className="item__text"><span className="item__title">{x.name}</span>
                <span className="item__subtitle">{[x.where, x.km ? `${x.km} km` : null, x.ascent_m ? `↑${x.ascent_m} m` : null, x.highest_m ? `top ${x.highest_m} m` : null].filter(Boolean).join(" · ")}</span></span>
              <button type="button" className="icon-link" aria-label={`Remove ${x.name}`} onClick={async () => { await trails.removeWish(x.id); onChanged(); }}><X size={14} aria-hidden="true" /></button>
            </li>
          ))}
        </ul>
      )}
      {done.length > 0 && (
        <ul className="items" aria-label="Done">
          {done.map((x) => (
            <li key={x.id}>
              <button type="button" className="item item--button" onClick={() => onPick(x.done!.walk)}>
                <span aria-hidden="true">✅</span>
                <span className="item__text"><span className="item__title">{x.name}</span><span className="item__subtitle">Done on {shortDay(x.done!.start)} · {x.done!.name}</span></span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {!wishes.length && !hits && <p className="muted" style={{ margin: 0, fontSize: 13 }}>Add walks you'd like to do. They show dashed on the map, and tick themselves off when you walk them.</p>}
    </Glass>
  );
}

/** 12.4: the weather on the walk, in a line. */
export function weatherLine(x: TrailWeather): string {
  const temp = x.temp_min_c !== x.temp_max_c && Math.round(x.temp_min_c) !== Math.round(x.temp_max_c)
    ? `${Math.round(x.temp_min_c)}–${Math.round(x.temp_max_c)}°C` : `${Math.round(x.temp_c)}°C`;
  return [`${x.icon} ${x.sky}`.trim(), temp, x.feels_c != null && Math.abs(x.feels_c - x.temp_c) >= 2 ? `feels ${Math.round(x.feels_c)}°` : null,
    x.rain_mm ? `${x.rain_mm} mm rain` : null, x.wind_kmh != null ? `wind ${Math.round(x.wind_kmh)} km/h${x.gust_kmh ? `, gusts ${x.gust_kmh}` : ""}` : null,
    x.humidity != null ? `${x.humidity}% humidity` : null].filter(Boolean).join(" · ");
}

type Point = [number, number, number, number]; // km, metres, lat, lon

/** The elevation profile (12.1): smoothed heights, labelled axes, and a finger or pointer on it shows that spot. */
function Profile({ profile, onHover }: { profile: Point[]; onHover: (p: Point | null) => void }) {
  const [at, setAt] = useState<number | null>(null);
  if (profile.length < 2) return null;
  const W = 600, H = 220, maxX = profile[profile.length - 1][0] || 1;
  const eles = profile.map((p) => p[1]);
  const lo = Math.min(...eles), hi = Math.max(...eles);
  const span = Math.max(hi - lo, 40);                  // a flat walk stays flat on the chart
  const base = lo - (span - (hi - lo)) / 2;
  const x = (km: number) => (km / maxX) * W;
  const y = (m: number) => H - ((m - base) / span) * (H - 16) - 8;
  const pts = profile.map((p) => `${x(p[0]).toFixed(1)},${y(p[1]).toFixed(1)}`).join(" ");
  const pick = (clientX: number, rect: DOMRect) => {
    const km = ((clientX - rect.left) / rect.width) * maxX;
    let best = 0;
    for (let i = 1; i < profile.length; i++) if (Math.abs(profile[i][0] - km) < Math.abs(profile[best][0] - km)) best = i;
    setAt(best); onHover(profile[best]);
  };
  const p = at != null ? profile[at] : null;
  return (
    <figure className="trail-profile" style={{ margin: 0 }} aria-label="Elevation profile">
      <figcaption className="trail-profile__head">
        <span className="trail-section-title" style={{ margin: 0 }}>Elevation</span>
        <span className="muted">{Math.round(lo)} m to {Math.round(hi)} m</span>
      </figcaption>
      <div className="trail-profile__chart">
        <span className="trail-profile__y trail-profile__y--top">{Math.round(hi)} m</span>
        <span className="trail-profile__y trail-profile__y--bottom">{Math.round(lo)} m</span>
        <div className="trail-profile__plot">
        <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" width="100%" height="140" role="img"
          aria-label={`Elevation from ${Math.round(lo)} m to ${Math.round(hi)} m over ${maxX.toFixed(1)} km`}
          onPointerMove={(e) => pick(e.clientX, e.currentTarget.getBoundingClientRect())}
          onPointerDown={(e) => pick(e.clientX, e.currentTarget.getBoundingClientRect())}
          onPointerLeave={() => { setAt(null); onHover(null); }} style={{ touchAction: "pan-y" }}>
          <line x1={0} x2={W} y1={y(hi)} y2={y(hi)} stroke="currentColor" strokeOpacity="0.18" strokeDasharray="4 5" vectorEffect="non-scaling-stroke" />
          <line x1={0} x2={W} y1={y(lo)} y2={y(lo)} stroke="currentColor" strokeOpacity="0.18" strokeDasharray="4 5" vectorEffect="non-scaling-stroke" />
          <polygon points={`0,${H} ${pts} ${W},${H}`} fill="color-mix(in srgb, #f97316 22%, transparent)" />
          <polyline points={pts} fill="none" stroke="#f97316" strokeWidth="2.5" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
          {p && <line x1={x(p[0])} x2={x(p[0])} y1={0} y2={H} stroke="currentColor" strokeOpacity="0.6" vectorEffect="non-scaling-stroke" />}
        </svg>
        {p && <span className="trail-profile__dot" style={{ left: `${(p[0] / maxX) * 100}%`, top: `${(y(p[1]) / H) * 100}%` }} />}
        </div>
      </div>
      <div className="trail-profile__x muted"><span>0 km</span><span>{(maxX / 2).toFixed(1)} km</span><span>{maxX.toFixed(1)} km</span></div>
      <div className="muted trail-profile__readout" aria-live="polite">{p ? `${p[0].toFixed(2)} km · ${Math.round(p[1])} m` : "Touch the chart to see where that is on the map"}</div>
    </figure>
  );
}

function Stat({ value, label }: { value: string; label: string }) {
  return <div className="trail-stat"><div className="trail-stat__value">{value}</div><div className="trail-stat__label">{label}</div></div>;
}

/** 12.2.3: a split's time as m:ss (h:mm:ss over an hour) */
const mss = (minutes: number) => {
  const s = Math.round(minutes * 60), h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
  return h ? `${h}:${String(m).padStart(2, "0")}:${String(sec).padStart(2, "0")}` : `${m}:${String(sec).padStart(2, "0")}`;
};
const pace = (v: number | null) => (v ? `${Math.floor(v)}:${String(Math.round((v % 1) * 60)).padStart(2, "0")} /km` : "–");
const time = (iso: string, tz?: string | null) => (tz ? new Date(iso) : wallClock(iso)).toLocaleTimeString(undefined,
  { hour: "numeric", minute: "2-digit", timeZone: tz || "UTC" });

function WalkSheet({ id, walks, onClose, onChanged, onDelete, onOpen }: { id: string; walks: Walk[]; onClose: () => void; onChanged: () => void; onDelete: (w: Walk) => void; onOpen: (id: string) => void }) {
  const [w, setW] = useState<WalkDetail | null>(null);
  const [name, setName] = useState("");
  const [note, setNote] = useState("");
  const [editing, setEditing] = useState(false);
  const [hover, setHover] = useState<Point | null>(null);
  const marker = useRef<L.CircleMarker | null>(null);
  const [viewing, setViewing] = useState<TrailPhoto | null>(null);
  const load = () => trails.get(id).then((x) => { setW(x); setName(x.name); setNote(x.note); });
  useEffect(() => { void load(); }, [id]);  // eslint-disable-line react-hooks/exhaustive-deps
  const el = useMap((_, layer) => {
    marker.current = null;
    if (!w || w.route.length < 2) return null;
    const colour = w.kind === "hike" ? HIKE : WALK;
    L.polyline(w.route, { color: "#0f172a", weight: 9, opacity: 0.6 }).addTo(layer);   // a dark edge: readable on water and satellite
    const line = L.polyline(w.route, { color: colour, weight: 5 }).addTo(layer);
    for (const [km, lat, lon] of w.km_marks ?? []) {
      L.marker([lat, lon], { icon: L.divIcon({ className: "trail-km", html: `<span>${km}</span>`, iconSize: [22, 22], iconAnchor: [11, 11] }), interactive: false }).addTo(layer);
    }
    const first = w.route[0], last = w.route[w.route.length - 1];
    if (w.loop) {
      L.circleMarker(first, { radius: 8, color: "#fff", weight: 2, fillColor: "#22c55e", fillOpacity: 1 }).bindTooltip("Start and finish").addTo(layer);
    } else {
      L.circleMarker(first, { radius: 7, color: "#fff", weight: 2, fillColor: "#22c55e", fillOpacity: 1 }).bindTooltip("Start").addTo(layer);
      L.circleMarker(last, { radius: 7, color: "#fff", weight: 2, fillColor: "#ef4444", fillOpacity: 1 }).bindTooltip("Finish").addTo(layer);
    }
    for (const p of w.photos ?? []) {  // 12.5: where each photo was taken
      if (!p.at) continue;
      L.marker(p.at, { icon: L.divIcon({ className: "trail-photo-pin", html: "<span>📷</span>", iconSize: [26, 26], iconAnchor: [13, 13] }) })
        .bindTooltip(p.km != null ? `Photo at ${p.km.toFixed(1)} km` : "Photo").on("click", () => setViewing(p)).addTo(layer);
    }
    marker.current = L.circleMarker(first, { radius: 7, color: "#fff", weight: 3, fillColor: "#f97316", fillOpacity: 0, opacity: 0 }).addTo(layer);
    return line.getBounds();
  }, [w]);
  useEffect(() => {
    if (!marker.current) return;
    if (hover) marker.current.setLatLng([hover[2], hover[3]]).setStyle({ opacity: 1, fillOpacity: 1 });
    else marker.current.setStyle({ opacity: 0, fillOpacity: 0 });
  }, [hover]);
  async function save() {
    if (!w) return;
    if (name.trim() !== w.name || note !== w.note) { await trails.change(w.id, { name, note }); onChanged(); }
  }
  const close = () => { void save(); onClose(); };
  return (
    <Sheet label={w?.name ?? "Walk"} onClose={close}>
      <div className="stack trail-sheet">
        <header className="trail-head">
          {editing ? (
            <input className="field" value={name} autoFocus onChange={(e) => setName(e.target.value)} onBlur={() => { setEditing(false); void save(); }}
              onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); }} aria-label="Name" />
          ) : (
            <h2 className="trail-head__name">{name || "Walk"}
              <button type="button" className="icon-link" onClick={() => setEditing(true)} aria-label="Rename"><Pencil size={16} aria-hidden="true" /></button>
            </h2>
          )}
          {w && (
            <div className="trail-head__meta">
              <span className="chip" style={{ background: `color-mix(in srgb, ${w.kind === "hike" ? HIKE : WALK} 25%, transparent)` }}>{w.kind === "hike" ? "Hike" : "Walk"}{w.loop ? " · loop" : ""}</span>
              {w.place && <span><MapPin size={13} aria-hidden="true" /> {w.place}</span>}
              <span>{day(w.start, w.tz)}, {time(w.start, w.tz)}{w.end ? `–${time(w.end, w.tz)}` : ""}</span>
              {w.weather && <span className="trail-weather"><CloudSun size={13} aria-hidden="true" /> {weatherLine(w.weather)}</span>}
            </div>
          )}
        </header>
        <div ref={el} className="trail-map trail-map--small" role="application" aria-label="Route" />
        {w && (
          <>
            <div className="trail-stats">
              <Stat value={n(w.km, "km", 2)} label="Distance" />
              <Stat value={hm(w.minutes)} label={w.moving_minutes ? `Time · ${hm(w.moving_minutes)} moving` : "Time"} />
              <Stat value={pace(w.pace_min_per_km)} label="Average pace" />
              <Stat value={n(w.ascent_m, "m")} label={`Ascent · ${n(w.descent_m, "m")} descent`} />
              <Stat value={n(w.highest_m, "m")} label={w.lowest_m != null ? `Highest · lowest ${w.lowest_m} m` : "Highest"} />
              {w.avg_hr ? <Stat value={`${w.avg_hr} bpm`} label={w.max_hr ? `Heart rate · max ${w.max_hr}` : "Heart rate"} /> : null}
              {w.kcal ? <Stat value={n(w.kcal, "kcal")} label="Active energy" /> : null}
            </div>
            <Profile profile={w.profile as Point[]} onHover={setHover} />
            {w.repeat && (
              <section aria-label="Every time on this route">
                <div className="trail-section-title">Walked {w.repeat.count} times{w.repeat.fastest?.id === w.id ? " · this was your fastest" : w.repeat.fastest && w.minutes ? ` · ${Math.round(w.minutes - w.repeat.fastest.minutes)} min off your best` : ""}</div>
                <RepeatTimes g={w.repeat} current={w.id} onPick={(other) => { if (other !== w.id) onOpen(other); }} />
              </section>
            )}
            {w.splits?.length > 1 && (
              <section aria-label="Splits">
                <div className="trail-section-title">Splits</div>
                <table className="trail-splits">
                  <thead><tr><th>km</th><th>Pace</th><th>Climb</th></tr></thead>
                  <tbody>
                    {w.splits.map((s) => {
                      // whole kilometres only: a short last bit isn't a fair "fastest"
                      const fastest = Math.min(...w.splits.filter((x) => x.pace_min_per_km && x.length_km >= 1).map((x) => x.pace_min_per_km!));
                      return (
                        <tr key={s.km}>
                          <td>{s.length_km < 1 ? `${s.length_km.toFixed(2)} (${s.minutes != null ? mss(s.minutes) : "–"})` : s.km}</td>
                          <td className={s.length_km >= 1 && s.pace_min_per_km === fastest ? "trail-splits__best" : undefined}>{pace(s.pace_min_per_km)}</td>
                          <td>{s.up_m || s.down_m ? `↑${s.up_m} ↓${s.down_m}` : "–"}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </section>
            )}
            <Photos w={w} onChanged={() => void load()} onView={setViewing} />
            <WalkTools w={w} walks={walks} onChanged={() => { void load(); onChanged(); }} />
            <textarea className="field" rows={3} placeholder="Notes: the track, the weather, who came" value={note} onChange={(e) => setNote(e.target.value)} aria-label="Notes" />
            <div className="row">
              <button type="button" className="button button--small button--primary" onClick={close}>Done</button>
              <span className="spacer" />
              <button type="button" className="button button--small" onClick={() => onDelete(w)}><Trash2 size={14} aria-hidden="true" /> Delete</button>
            </div>
            {viewing && <PhotoViewer walk={w.id} photo={viewing} onClose={() => setViewing(null)}
              onRemove={async () => { await trails.removePhoto(w.id, viewing.id); setViewing(null); void load(); }} />}
            <p className="muted" style={{ margin: 0, fontSize: 12 }}>From {w.source === "apple_health_export" ? "the Apple Health export" : "Health Auto Export"}.{w.name_auto !== false && w.place ? " Named from OpenStreetMap; rename it any time." : ""}</p>
          </>
        )}
      </div>
    </Sheet>
  );
}

/** 12.5: a photo's thumbnail (or the photo), fetched with the sign-in header. */
function useBlobUrl(walk: string, photo: string, thumb: boolean) {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    let made: string | null = null, live = true;
    void trails.photoUrl(walk, photo, thumb).then((u) => { made = u; if (live) setUrl(u); else URL.revokeObjectURL(u); }).catch(() => undefined);
    return () => { live = false; if (made) URL.revokeObjectURL(made); };
  }, [walk, photo, thumb]);
  return url;
}

function Thumb({ walk, p, onView }: { walk: string; p: TrailPhoto; onView: (p: TrailPhoto) => void }) {
  const url = useBlobUrl(walk, p.id, true);
  return (
    <button type="button" className="trail-photos__item" onClick={() => onView(p)} aria-label={p.km != null ? `Photo at ${p.km.toFixed(1)} km` : "Photo"}>
      {url ? <img src={url} alt="" /> : <span className="trail-photos__blank" />}
      {p.km != null && <span className="trail-photos__km">{p.km.toFixed(1)} km</span>}
    </button>
  );
}

/** 12.5: photos from the walk, in order along the route. */
function Photos({ w, onChanged, onView }: { w: WalkDetail; onChanged: () => void; onView: (p: TrailPhoto) => void }) {
  const picker = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  async function add(files: File[]) {
    setError(null);
    let placed = 0, done = 0;
    for (const f of files) {
      setBusy(`Adding ${done + 1} of ${files.length}…`);
      try { const p = await trails.addPhoto(w.id, await preparePhoto(f)); done += 1; if (p.at) placed += 1; }
      catch (e) { setError(e instanceof Error ? e.message : "That photo couldn't be added."); }
    }
    setBusy(null);
    if (done && placed < done) setError(`${done - placed} of ${done} had no time or place from the walk, so ${done - placed === 1 ? "it isn't" : "they aren't"} on the map.`);
    onChanged();
  }
  const photos = w.photos ?? [];
  return (
    <section aria-label="Photos">
      <div className="trail-section-title">Photos{photos.length ? ` · ${photos.length}` : ""}</div>
      {photos.length > 0 && <div className="trail-photos">{photos.map((p) => <Thumb key={p.id} walk={w.id} p={p} onView={onView} />)}</div>}
      <input ref={picker} type="file" accept="image/*" multiple hidden aria-label="Photos to add"
        onChange={(e) => { const fs = [...(e.target.files ?? [])]; e.target.value = ""; if (fs.length) void add(fs); }} />
      <button type="button" className="button button--small" disabled={!!busy} onClick={() => picker.current?.click()}>
        <Camera size={14} aria-hidden="true" /> {busy ?? "Add photos"}
      </button>
      {error && <p className="muted" role="status" style={{ margin: "6px 0 0", fontSize: 13 }}>{error}</p>}
    </section>
  );
}

function PhotoViewer({ walk, photo, onClose, onRemove }: { walk: string; photo: TrailPhoto; onClose: () => void; onRemove: () => void }) {
  const url = useBlobUrl(walk, photo.id, false);
  return (
    <div className="trail-viewer" role="dialog" aria-label="Photo" onClick={onClose}>
      {url && <img src={url} alt="" onClick={(e) => e.stopPropagation()} />}
      <div className="trail-viewer__bar" onClick={(e) => e.stopPropagation()}>
        <span>{photo.taken ? new Date(photo.taken).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : ""}{photo.km != null ? ` · ${photo.km.toFixed(1)} km` : ""}</span>
        <span className="spacer" />
        <button type="button" className="button button--small" onClick={onRemove}><Trash2 size={14} aria-hidden="true" /> Remove</button>
        <button type="button" className="button button--small" onClick={onClose} aria-label="Close"><X size={14} aria-hidden="true" /></button>
      </div>
    </div>
  );
}

/** 12.5: GPX, a picture to share, and tidying up: trim the ends, or join two recordings of one walk. */
function WalkTools({ w, walks, onChanged }: { w: WalkDetail; walks: Walk[]; onChanged: () => void }) {
  const total = w.profile.length ? w.profile[w.profile.length - 1][0] : w.km ?? 0;
  const [mode, setMode] = useState<"trim" | "join" | null>(null);
  const [from, setFrom] = useState(0);
  const [to, setTo] = useState(total);
  const [msg, setMsg] = useState<string | null>(null);
  const sameDay = walks.filter((o) => o.id !== w.id && Math.abs(Date.parse(o.start) - Date.parse(w.start)) < 24 * 3600_000);
  const run = async (fn: () => Promise<unknown>, done: string) => {
    setMsg(null);
    try { await fn(); setMode(null); setMsg(done); onChanged(); } catch (e) { setMsg(e instanceof Error ? e.message : "That didn't work."); }
  };
  const download = async (hideHome: boolean) => {
    const text = await trails.gpx(w.id, hideHome);
    const url = URL.createObjectURL(new Blob([text], { type: "application/gpx+xml" }));
    Object.assign(document.createElement("a"), { href: url, download: `${w.name.replace(/[^\w -]+/g, "").trim() || "walk"}.gpx` }).click();
    window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
  };
  const share = async () => {
    setMsg(null);
    try {
      const route = gpxPoints(await trails.gpx(w.id, true));
      const card = await drawCard({ name: w.name, kind: w.kind, place: w.place?.split(",").slice(-2).join(",").trim() ?? "", when: day(w.start, w.tz),
        stats: [[n(w.km, "km", 1), "distance"], [hm(w.minutes), "time"], [n(w.ascent_m, "m"), "climbed"], [pace(w.pace_min_per_km), "pace"]],
        heights: w.profile.map((p) => p[1]) }, route);
      await shareOrSave(card, `${w.name.replace(/[^\w -]+/g, "").trim() || "walk"}.png`, w.name);
    } catch (e) { setMsg(e instanceof Error ? e.message : "Couldn't make the picture."); }
  };
  return (
    <section aria-label="Share and tidy up">
      <div className="trail-section-title">Share and tidy up</div>
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <button type="button" className="button button--small" onClick={() => void share()}><Share2 size={14} aria-hidden="true" /> Share a picture</button>
        <button type="button" className="button button--small" onClick={() => void download(false)}><Download size={14} aria-hidden="true" /> GPX</button>
        <button type="button" className="button button--small" onClick={() => void download(true)} title="Leaves off the start and end near home"><Download size={14} aria-hidden="true" /> GPX without home</button>
        {w.trimmed
          ? <button type="button" className="button button--small" onClick={() => void run(() => trails.untrim(w.id), "Back to the whole recording.")}><Scissors size={14} aria-hidden="true" /> Undo trim</button>
          : <button type="button" className="button button--small" aria-expanded={mode === "trim"} onClick={() => setMode(mode === "trim" ? null : "trim")}><Scissors size={14} aria-hidden="true" /> Trim</button>}
        {w.joined?.length
          ? <button type="button" className="button button--small" onClick={() => void run(() => trails.split(w.id), "Split back into two walks.")}><Merge size={14} aria-hidden="true" /> Split again</button>
          : sameDay.length > 0 && <button type="button" className="button button--small" aria-expanded={mode === "join"} onClick={() => setMode(mode === "join" ? null : "join")}><Merge size={14} aria-hidden="true" /> Join</button>}
      </div>
      {mode === "trim" && (
        <div className="trail-trim">
          <label>Start at <b>{from.toFixed(2)} km</b>
            <input type="range" min={0} max={total} step={0.01} value={from} onChange={(e) => setFrom(Math.min(Number(e.target.value), to - 0.05))} /></label>
          <label>Finish at <b>{to.toFixed(2)} km</b>
            <input type="range" min={0} max={total} step={0.01} value={to} onChange={(e) => setTo(Math.max(Number(e.target.value), from + 0.05))} /></label>
          <p className="muted" style={{ margin: 0, fontSize: 13 }}>Keeps {(to - from).toFixed(2)} of {total.toFixed(2)} km. The whole recording is kept, so you can undo it.</p>
          <button type="button" className="button button--small button--primary" style={{ alignSelf: "flex-start" }}
            disabled={from <= 0.001 && to >= total - 0.001} onClick={() => void run(() => trails.trim(w.id, from, to), "Trimmed.")}>Trim</button>
        </div>
      )}
      {mode === "join" && (
        <ul className="items">
          {sameDay.map((o) => (
            <li key={o.id}>
              <button type="button" className="item item--button" onClick={() => void run(() => trails.join(w.id, o.id), `Joined with ${o.name}.`)}>
                <span className="item__text"><span className="item__title">Join with {o.name}</span>
                  <span className="item__subtitle">{time(o.start, o.tz)} · {n(o.km, "km", 1)} · {hm(o.minutes)}. It can be split out again.</span></span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {msg && <p className="muted" role="status" style={{ margin: "6px 0 0", fontSize: 13 }}>{msg}</p>}
    </section>
  );
}

function GettingStarted() {
  return (
    <Glass as="section" className="widget" aria-label="Getting started">
      <header className="widget__head"><Mountain aria-hidden="true" /><span>Bring in your walks</span></header>
      <ol style={{ margin: 0, paddingLeft: 18, fontSize: 14, display: "grid", gap: 6 }}>
        <li><b>Every walk so far:</b> on your iPhone, Health → your picture → <i>Export All Health Data</i>, then upload the export.zip below.</li>
        <li><b>New ones as they happen:</b> in Health Auto Export, add a REST API automation for <i>Workouts</i> with <i>Include Route Data</i> on, posting to the same address and key as your health data (Fitness → Apple Health).</li>
      </ol>
      <p className="muted" style={{ margin: 0, fontSize: 13 }}>Kept: every hike, and every outdoor walk of an hour or more, with its GPS route.</p>
    </Glass>
  );
}

function ImportCard({ onDone }: { onDone: () => void }) {
  const [s, setS] = useState<TrailsImport | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const picker = useRef<HTMLInputElement>(null);
  useEffect(() => { void trails.importStatus().then(setS).catch(() => undefined); }, []);
  useEffect(() => {
    if (!s?.running) return;
    const t = window.setInterval(async () => {
      const next = await trails.importStatus().catch(() => null);
      if (next) { setS(next); if (!next.running) onDone(); }
    }, 3000);
    return () => window.clearInterval(t);
  }, [s?.running, onDone]);
  async function upload(file: File) {
    setBusy(true); setError(null);
    try { await trails.uploadExport(file); setS({ running: true }); } catch (e) { setError(e instanceof Error ? e.message : "Upload failed."); } finally { setBusy(false); }
  }
  return (
    <Glass as="section" className="widget" aria-label="Import from Apple Health">
      <header className="widget__head"><MapPinned aria-hidden="true" /><span>From the Apple Health export</span></header>
      <p className="muted" style={{ margin: 0, fontSize: 14 }}>Upload export.zip (Health → your picture → Export All Health Data) to bring in every walk and hike with a route. Ones already here aren't doubled, and ones you've deleted stay deleted.</p>
      <input ref={picker} type="file" accept=".zip,application/zip" hidden aria-label="Apple Health export.zip" onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) void upload(f); }} />
      <button type="button" className="button button--small" style={{ alignSelf: "flex-start" }} disabled={busy || !!s?.running} onClick={() => picker.current?.click()}>
        <Upload size={14} aria-hidden="true" /> {busy ? "Uploading…" : s?.running ? "Reading your walks…" : "Upload export.zip"}
      </button>
      {error && <p role="alert" style={{ margin: 0, fontSize: 14 }}>{error}</p>}
      {s?.error && <p role="alert" style={{ margin: 0, fontSize: 14 }}>{s.error}</p>}
      {!s?.running && s?.at && (
        <p className="muted" role="status" style={{ margin: 0, fontSize: 13 }}>
          Last export ({new Date(s.at).toLocaleDateString()}): {s.added} added, {s.already_here} already here{s.no_route ? `, ${s.no_route} with no route recorded` : ""}.
        </p>
      )}
    </Glass>
  );
}
